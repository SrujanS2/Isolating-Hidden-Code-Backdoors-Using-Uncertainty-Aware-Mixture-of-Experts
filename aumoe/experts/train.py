"""
aumoe/experts/train.py - `aumoe-train --config-name injection|deserialization|router`.

* injection / deserialization: fine-tune UniXcoder + 2-class head on <route>_train.jsonl,
  pick the best epoch by validation macro-F1, save checkpoints/<route>_best.pt.
Overrides work Hydra-style:  aumoe-train --config-name injection training.epochs=3 training.batch_size=8

* router: UniXcoder stays FROZEN (pretrained). Its [CLS] embeddings are computed once,
  then only the gating head is trained with task loss + Shazeer load-balancing loss.
  Saves checkpoints/router_best.pt (head only, ~1 MB).

Class imbalance: inverse-frequency class weights in the loss (chosen over oversampling,
which overfits quickly on small data).
"""
import json
import os
import random
from pathlib import Path

import numpy as np
import torch
from omegaconf import DictConfig, OmegaConf
from sklearn.metrics import classification_report, f1_score
from torch import nn
from torch.utils.data import DataLoader, Dataset, TensorDataset

from aumoe.config import resolve_path
from aumoe.experts.learned import LearnedExpert
from aumoe.parsing.tree_sitter_py import PythonParser, model_input_text
from aumoe.router.gating import ROUTES, GatingNetwork

ROUTE_MAP = {r: i for i, r in enumerate(ROUTES)}


def set_seed(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


class RouteDataset(Dataset):
    def __init__(self, jsonl_path, tokenizer, parser, max_len, is_router=False, limit=0):
        self.input_ids, self.attention_masks, self.labels = [], [], []
        if not os.path.exists(jsonl_path):
            print(f"Warning: {jsonl_path} not found. Returning empty dataset.")
            return
        with open(jsonl_path, "r", encoding="utf8") as f:
            for line in f:
                if not line.strip():
                    continue
                obj = json.loads(line)
                text = model_input_text(obj["code"], parser)
                inputs = tokenizer(text, max_length=max_len, padding="max_length",
                                   truncation=True, return_tensors="pt")
                self.input_ids.append(inputs["input_ids"].squeeze(0))
                self.attention_masks.append(inputs["attention_mask"].squeeze(0))
                self.labels.append(ROUTE_MAP.get(obj["expert_route"], 0) if is_router else int(obj["label"]))
                if limit and len(self.labels) >= limit:
                    break

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, idx):
        return self.input_ids[idx], self.attention_masks[idx], self.labels[idx]


def get_class_weights(labels, num_classes):
    """Inverse-frequency class weights; absent classes get weight 1."""
    if len(labels) == 0:
        return torch.ones(num_classes)
    counts = np.bincount(labels, minlength=num_classes)
    total = len(labels)
    return torch.tensor([total / (num_classes * c) if c else 1.0 for c in counts], dtype=torch.float32)


@torch.no_grad()
def embed_cls(encoder, ds, device, batch_size):
    """Frozen-encoder [CLS] embeddings for every sample in ds."""
    encoder.eval()
    feats = []
    loader = DataLoader(ds, batch_size=batch_size, shuffle=False)
    for i, (ids, mask, _) in enumerate(loader):
        out = encoder(input_ids=ids.to(device), attention_mask=mask.to(device))
        feats.append(out.last_hidden_state[:, 0, :].float().cpu())
        if i % 20 == 0:
            print(f"  embedded {min((i + 1) * batch_size, len(ds))}/{len(ds)}")
    return torch.cat(feats) if feats else torch.empty(0, encoder.config.hidden_size)


def _init_wandb(cfg):
    try:
        import wandb
        wandb.init(project="aumoe", config=OmegaConf.to_container(cfg, resolve=True))
        return wandb
    except Exception as e:  # not installed, not logged in, offline ...
        print(f"W&B disabled ({type(e).__name__}); continuing offline.")
        return None


def train(cfg: DictConfig):
    set_seed(cfg.training.seed)
    wandb = _init_wandb(cfg)

    device_name = "cuda" if torch.cuda.is_available() else "cpu"
    device = torch.device(device_name)
    use_cuda = device_name == "cuda"
    print(f"Using device: {device}")

    route = cfg.get("route", "injection")
    is_router = route == "router"
    num_classes = len(ROUTES) if is_router else 2
    from transformers import AutoModel, AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(cfg.model.name)
    parser = PythonParser()

    data_dir = resolve_path(cfg.paths.data_processed)
    print(f"Loading data for {route} route...")
    limit = int(cfg.training.get("limit", 0) or 0)   # >0 only for quick smoke tests
    train_ds = RouteDataset(data_dir / f"{route}_train.jsonl", tokenizer, parser, cfg.model.max_len, is_router, limit)
    val_ds = RouteDataset(data_dir / f"{route}_val.jsonl", tokenizer, parser, cfg.model.max_len, is_router, limit)
    print(f"Train samples: {len(train_ds)}, Val samples: {len(val_ds)}")
    print(f"Train class counts: {np.bincount(train_ds.labels, minlength=num_classes).tolist()}")
    if len(train_ds) == 0:
        print("No training data. Run scripts/preprocess.py first. Exiting.")
        return

    class_weights = get_class_weights(train_ds.labels, num_classes).to(device)
    print(f"Class weights: {class_weights.tolist()}")
    ckpt_dir = resolve_path(cfg.paths.checkpoints)
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = ckpt_dir / f"{route}_best.pt"

    if is_router:
        encoder = AutoModel.from_pretrained(cfg.model.name).to(device)
        print("Embedding train/val with the frozen encoder (done once)...")
        x_train = embed_cls(encoder, train_ds, device, cfg.training.batch_size)
        x_val = embed_cls(encoder, val_ds, device, cfg.training.batch_size)
        del encoder
        train_loader = DataLoader(TensorDataset(x_train, torch.tensor(train_ds.labels)),
                                  batch_size=cfg.training.batch_size, shuffle=True)
        val_loader = DataLoader(TensorDataset(x_val, torch.tensor(val_ds.labels)),
                                batch_size=cfg.training.batch_size, shuffle=False)
        model = GatingNetwork(cfg.router.hidden_dim, len(ROUTES), cfg.router.top_k,
                              cfg.router.noise, cfg.router.lb_loss_weight).to(device)
        lr = 1e-3  # small head on frozen features
        epochs = cfg.router.get("epochs", 20)
    else:
        train_loader = DataLoader(train_ds, batch_size=cfg.training.batch_size, shuffle=True)
        val_loader = DataLoader(val_ds, batch_size=cfg.training.batch_size, shuffle=False)
        model = LearnedExpert(route_name=route, max_len=cfg.model.max_len,
                              dropout_prob=cfg.experts.dropout, mc_passes=1,
                              model_name=cfg.model.name).to(device)
        lr = cfg.training.lr
        epochs = cfg.training.epochs

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr)
    scaler = torch.amp.GradScaler("cuda") if use_cuda else None
    criterion = nn.CrossEntropyLoss(weight=class_weights)
    nll = nn.NLLLoss(weight=class_weights)

    best_f1 = -1.0
    val_labels, val_preds = [], []
    print(f"Training {route} for {epochs} epochs (lr={lr})...")
    for epoch in range(epochs):
        model.train()
        total_loss = 0.0
        for batch in train_loader:
            batch = [x.to(device) for x in batch]
            optimizer.zero_grad()
            with torch.autocast(device_type="cuda", enabled=use_cuda):
                if is_router:
                    feats, labels = batch
                    probs, _, lb_loss = model(feats)
                    loss = nll(torch.log(probs.float() + 1e-6), labels) + lb_loss
                else:
                    ids, mask, labels = batch
                    loss = criterion(model.forward_pass(ids, mask).float(), labels)
            if scaler is not None:
                scaler.scale(loss).backward()
                scaler.step(optimizer)
                scaler.update()
            else:
                loss.backward()
                optimizer.step()
            total_loss += loss.item()

        model.eval()
        val_preds, val_labels = [], []
        with torch.no_grad():
            for batch in val_loader:
                batch = [x.to(device) for x in batch]
                with torch.autocast(device_type="cuda", enabled=use_cuda):
                    if is_router:
                        feats, labels = batch
                        preds = model(feats)[0].argmax(dim=1)
                    else:
                        ids, mask, labels = batch
                        preds = model.forward_pass(ids, mask).argmax(dim=1)
                val_preds.extend(preds.cpu().tolist())
                val_labels.extend(labels.cpu().tolist())

        avg_loss = total_loss / max(1, len(train_loader))
        if val_labels:
            f1 = f1_score(val_labels, val_preds, average="macro")
            print(f"Epoch {epoch + 1}/{epochs} | Loss: {avg_loss:.4f} | Val F1 (macro): {f1:.4f}")
            if wandb:
                wandb.log({"epoch": epoch, "train_loss": avg_loss, "val_f1": f1})
            if f1 > best_f1:
                best_f1 = f1
                torch.save(model.state_dict(), ckpt_path)
                print(f"  Saved new best checkpoint ({ckpt_path.name}, F1 {f1:.4f})")
        else:
            print(f"Epoch {epoch + 1}/{epochs} | Loss: {avg_loss:.4f} | no validation data")
            torch.save(model.state_dict(), ckpt_path)

    if val_labels:
        names = list(ROUTES) if is_router else ["safe", "vulnerable"]
        print(f"\nValidation report for {route} (last epoch; best macro-F1 {best_f1:.4f}):")
        print(classification_report(val_labels, val_preds, labels=list(range(num_classes)),
                                    target_names=names, zero_division=0))
    if wandb:
        wandb.finish()


def cli_main():
    import sys
    from hydra import compose, initialize_config_dir

    from aumoe.config import CONFIG_DIR
    config_name, overrides, skip = "default", [], False
    for i, arg in enumerate(sys.argv[1:], start=1):
        if skip:
            skip = False
        elif arg.startswith("--config-name="):
            config_name = arg.split("=", 1)[1]
        elif arg == "--config-name" and i + 1 < len(sys.argv):
            config_name, skip = sys.argv[i + 1], True
        elif "=" in arg and not arg.startswith("-"):
            overrides.append(arg)          # Hydra-style override, e.g. training.epochs=3
    with initialize_config_dir(version_base="1.2", config_dir=str(CONFIG_DIR)):
        cfg = compose(config_name=config_name, overrides=overrides)
        train(cfg)


def main():
    """Console-script entry point."""
    cli_main()


if __name__ == "__main__":
    main()
