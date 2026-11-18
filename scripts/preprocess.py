"""
scripts/preprocess.py - raw datasets -> unified JSONL (AU-MoE).

Training sources (paired vulnerable-before-fix / fixed-after-fix functions):
  * VUDENC plain_sql, plain_command_injection        -> injection        (CWE-89 / CWE-78)
  * VUDENC plain_remote_code_execution               -> deserialization  (CWE-94)
  * CrossVul Python, CWE-77/78/89                    -> injection
  * CrossVul Python, CWE-94/502                      -> deserialization
  * Synthetic trigger-conditional backdoors (capped) -> both routes
  * Synthetic typosquat imports                      -> dependency (router + eval only)
  * Seed-pair fallback (4 per route), only if a split would have an empty class
Eval-only source:
  * SecurityEval (insecure only, route CWEs)         -> securityeval_eval.jsonl

For every security-fix commit we take the function(s) the fix touched: the pre-fix
version is label 1, the post-fix version is label 0. Splits are made by group
(repository / CrossVul pair id / synthetic pair) so a vulnerable function and its fix
never land in different splits.

Label-noise caveat (state it in the report): a pre-fix function is assumed vulnerable
and its post-fix version assumed safe. That is the standard assumption in VUDENC and
CrossVul, but some commits touch unrelated code.

Run from the repo root:  python scripts/preprocess.py
"""
import argparse
import ast
import difflib
import json
import random
import re
import textwrap
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

RAW = Path("data/raw")
OUT = Path("data/processed")

VUDENC_FILES = {
    "plain_sql": ("injection", 89),
    "plain_command_injection": ("injection", 78),
    "plain_remote_code_execution": ("deserialization", 94),
}
CROSSVUL_CWES = {77: "injection", 78: "injection", 89: "injection", 94: "deserialization", 502: "deserialization"}
SECURITYEVAL_CWES = {77: "injection", 78: "injection", 89: "injection", 94: "deserialization", 95: "deserialization", 502: "deserialization"}

MIN_CHARS, MAX_CHARS = 40, 6000   # 6000 chars ~ comfortably above UniXcoder's 512-token window

# --------------------------------------------------------------------------- parsing check
# The training loop feeds tree-sitter output to the model, so a snippet that does not
# parse is useless. Use the same parser when it is installed (project venv).
try:
    import tree_sitter
    import tree_sitter_python
    _TS = tree_sitter.Parser(tree_sitter.Language(tree_sitter_python.language()))

    def parses(code):
        return not _TS.parse(code.encode("utf8")).root_node.has_error
    PARSER_NAME = "tree-sitter"
except Exception:  # stdlib fallback (stricter: drops Python-2-only code)
    def parses(code):
        try:
            ast.parse(code)
            return True
        except Exception:
            return False
    PARSER_NAME = "python ast (tree-sitter not installed)"


# --------------------------------------------------------------------------- function extraction
_DEF = re.compile(r"^(\s*)(async\s+def|def)\s+\w+")


def _indent(line):
    return len(line) - len(line.lstrip())


def enclosing_function(lines, idx):
    """Return (start, end) line span of the innermost def containing line idx, or None."""
    if not lines:
        return None
    idx = max(0, min(idx, len(lines) - 1))
    for start in range(idx, -1, -1):
        m = _DEF.match(lines[start])
        if not m:
            continue
        ind = len(m.group(1).expandtabs())
        if idx > start and lines[idx].strip() and _indent(lines[idx].expandtabs()) <= ind:
            return None  # idx is at the def's level or shallower -> not inside it
        s = start  # include decorators directly above
        while s > 0 and lines[s - 1].strip().startswith("@") and _indent(lines[s - 1].expandtabs()) == ind:
            s -= 1
        end = start + 1
        while end < len(lines):
            ln = lines[end]
            if ln.strip() and not ln.strip().startswith("#") and _indent(ln.expandtabs()) <= ind:
                break
            end += 1
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        if idx < end:
            return s, end
        return None
    return None


def snippet(lines, span):
    return textwrap.dedent("\n".join(lines[span[0]:span[1]])).strip("\n") + "\n"


def changed_function_pairs(before_src, after_src):
    """Return [(vulnerable_fn, fixed_fn)] for every function the change touched."""
    a, b = before_src.splitlines(), after_src.splitlines()
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    pairs, seen = [], set()
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        sa = enclosing_function(a, i1 if i2 > i1 else max(i1 - 1, 0))
        sb = enclosing_function(b, j1 if j2 > j1 else max(j1 - 1, 0))
        if not sa or not sb or (sa, sb) in seen:
            continue
        seen.add((sa, sb))
        va, vb = snippet(a, sa), snippet(b, sb)
        if " ".join(va.split()) == " ".join(vb.split()):
            continue
        pairs.append((va, vb))
    return pairs


def ok(code):
    return MIN_CHARS <= len(code) <= MAX_CHARS and parses(code)


def row(code, label, cwe, source, route, group):
    return {"code": code, "label": label, "cwe": cwe, "language": "python",
            "source_dataset": source, "expert_route": route, "group": group}


# --------------------------------------------------------------------------- VUDENC
def hunk_versions(diff):
    before, after = [], []
    for ln in diff.split("\n"):
        if ln.startswith("-"):
            before.append(ln[1:])
        elif ln.startswith("+"):
            after.append(ln[1:])
        else:
            ctx = ln[1:] if ln.startswith(" ") else ln
            before.append(ctx)
            after.append(ctx)
    return "\n".join(before).strip("\n"), "\n".join(after).strip("\n")


def load_vudenc(stats):
    rows = []
    for fname, (route, cwe) in VUDENC_FILES.items():
        path = RAW / "vudenc" / fname
        if not path.exists():
            print(f"  [VUDENC] missing {path} - skipped")
            continue
        data = json.loads(path.read_text(encoding="utf8", errors="ignore"))
        n_changes = n_pairs = 0
        for repo, commits in data.items():
            for sha, info in commits.items():
                for fpath, f in (info.get("files") or {}).items():
                    src = f.get("sourceWithComments") or ""   # full pre-fix file
                    if "\n" not in src:
                        continue
                    for ch in f.get("changes", []):
                        n_changes += 1
                        before_h, after_h = hunk_versions(ch.get("diff", ""))
                        if not before_h or before_h not in src:
                            continue
                        after_src = src.replace(before_h, after_h, 1)
                        for vuln, fixed in changed_function_pairs(src, after_src):
                            if ok(vuln) and ok(fixed):
                                g = f"vudenc:{repo}"
                                rows.append(row(vuln, 1, cwe, f"vudenc_{fname}", route, g))
                                rows.append(row(fixed, 0, cwe, f"vudenc_{fname}", route, g))
                                n_pairs += 1
        stats[f"vudenc/{fname}"] = n_pairs
        print(f"  [VUDENC] {fname}: {n_changes} changes -> {n_pairs} function pairs")
    return rows


# --------------------------------------------------------------------------- CrossVul
def crossvul_python_dir():
    """Dir with the extracted CrossVul Python subset; extracts it from dataset.zip if needed."""
    out = RAW / "crossvul" / "python"
    if out.exists() and any(out.rglob("bad_*")):
        return out
    zpath = RAW / "crossvul" / "dataset.zip"
    if not zpath.exists():
        return None
    print("  [CrossVul] extracting Python subset of route CWEs from dataset.zip ...")
    with zipfile.ZipFile(zpath) as z:
        for n in z.namelist():
            p = n.split("/")
            if len(p) == 4 and p[2] == "py" and p[3] and p[1].startswith("CWE-"):
                try:
                    cwe = int(p[1][4:])
                except ValueError:
                    continue
                if cwe in CROSSVUL_CWES:
                    dst = out / p[1] / p[3]
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(z.read(n))
    return out


def load_crossvul(stats):
    rows = []
    d = crossvul_python_dir()
    if d is None:
        print("  [CrossVul] not found - skipped")
        return rows
    for cwe_dir in sorted(d.iterdir()):
        if not cwe_dir.is_dir():
            continue
        cwe = int(cwe_dir.name[4:])
        route = CROSSVUL_CWES.get(cwe)
        if route is None:
            continue
        n_pairs = 0
        for bad in sorted(cwe_dir.glob("bad_*")):
            good = cwe_dir / bad.name.replace("bad_", "good_", 1)
            if not good.exists():
                continue
            pid = bad.name[4:]
            b = bad.read_text(encoding="utf8", errors="ignore")
            g = good.read_text(encoding="utf8", errors="ignore")
            for vuln, fixed in changed_function_pairs(b, g):
                if ok(vuln) and ok(fixed):
                    grp = f"crossvul:{pid.split('_')[0]}"
                    rows.append(row(vuln, 1, cwe, "crossvul", route, grp))
                    rows.append(row(fixed, 0, cwe, "crossvul", route, grp))
                    n_pairs += 1
        stats[f"crossvul/CWE-{cwe}"] = n_pairs
        print(f"  [CrossVul] CWE-{cwe}: {n_pairs} function pairs")
    return rows


# --------------------------------------------------------------------------- SecurityEval (eval only)
def load_securityeval():
    path = RAW / "securityeval" / "dataset.jsonl"
    rows = []
    if not path.exists():
        return rows
    for ln in path.read_text(encoding="utf8").splitlines():
        if not ln.strip():
            continue
        item = json.loads(ln)
        m = re.match(r"CWE-0*(\d+)", item.get("ID", ""))
        if not m:
            continue
        cwe = int(m.group(1))
        route = SECURITYEVAL_CWES.get(cwe)
        code = item.get("Insecure_code") or ""
        if route and ok(code):
            rows.append(row(code, 1, cwe, "securityeval", route, f"securityeval:{item['ID']}"))
    return rows


# --------------------------------------------------------------------------- synthetic
def load_synthetic(real_counts, frac):
    path = OUT / "synthetic_backdoors.jsonl"
    if not path.exists():
        print("  [Synthetic] not found - run scripts/synth_backdoors.py first")
        return []
    by_route = defaultdict(lambda: defaultdict(list))
    for ln in path.read_text(encoding="utf8").splitlines():
        if ln.strip():
            r = json.loads(ln)
            r.setdefault("group", "synthetic:" + r["code"][:80])
            by_route[r["expert_route"]][r["group"]].append(r)
    rows = []
    rng = random.Random(7)
    for route, groups in sorted(by_route.items()):
        # dependency rows have no real counterpart (the expert is rule-based): keep them all,
        # they teach the router what the dependency route looks like
        cap = len(sum(groups.values(), [])) if route == "dependency" else int(real_counts.get(route, 0) * frac)
        keys = sorted(groups)
        rng.shuffle(keys)
        taken = 0
        for k in keys:
            if taken >= cap:
                break
            rows.extend(groups[k])
            taken += len(groups[k])
        print(f"  [Synthetic] {route}: using {taken} rows (cap {frac:.0%} of {real_counts.get(route, 0)} real rows)")
    return rows


# --------------------------------------------------------------------------- seed-pair fallback
# 4 hand-written vulnerable/safe pairs per route (Step 4 spec). They are only injected into a
# split when that split would otherwise have an empty class, so training never crashes.
SEED_PAIRS = {
    "injection": [
        (89, "def query(cursor, user_id):\n    cursor.execute(f\"SELECT * FROM users WHERE id = {user_id}\")\n    return cursor.fetchall()\n",
             "def query(cursor, user_id):\n    cursor.execute(\"SELECT * FROM users WHERE id = ?\", (user_id,))\n    return cursor.fetchall()\n"),
        (89, "def find(cursor, name):\n    cursor.execute(\"SELECT * FROM items WHERE name = '\" + name + \"'\")\n    return cursor.fetchone()\n",
             "def find(cursor, name):\n    cursor.execute(\"SELECT * FROM items WHERE name = %s\", (name,))\n    return cursor.fetchone()\n"),
        (78, "import os\n\ndef ping(host):\n    os.system('ping -c 1 ' + host)\n",
             "import subprocess\n\ndef ping(host):\n    subprocess.run(['ping', '-c', '1', host], check=False)\n"),
        (78, "import subprocess\n\ndef list_dir(path):\n    return subprocess.check_output('ls ' + path, shell=True)\n",
             "import subprocess\n\ndef list_dir(path):\n    return subprocess.check_output(['ls', path])\n"),
    ],
    "deserialization": [
        (502, "import pickle\n\ndef load(blob):\n    return pickle.loads(blob)\n",
              "import json\n\ndef load(blob):\n    return json.loads(blob)\n"),
        (502, "import yaml\n\ndef read_config(text):\n    return yaml.load(text, Loader=yaml.Loader)\n",
              "import yaml\n\ndef read_config(text):\n    return yaml.safe_load(text)\n"),
        (94, "def calculate(expression):\n    return eval(expression)\n",
             "import ast\n\ndef calculate(expression):\n    return ast.literal_eval(expression)\n"),
        (94, "def run_plugin(code_str):\n    exec(code_str, {})\n    return True\n",
             "def run_plugin(code_str):\n    raise ValueError('dynamic code execution is disabled')\n"),
    ],
}


def seed_rows(route):
    rows = []
    for i, (cwe, bad, good) in enumerate(SEED_PAIRS[route]):
        rows.append(row(bad, 1, cwe, "seed_fallback", route, f"seed:{route}:{i}"))
        rows.append(row(good, 0, cwe, "seed_fallback", route, f"seed:{route}:{i}"))
    return rows


def ensure_both_classes(route, name, items):
    labels = {r["label"] for r in items}
    if labels >= {0, 1}:
        return items
    print(f"  [Seed fallback] {route}_{name} had no {'safe' if 0 not in labels else 'vulnerable'} rows -> adding seed pairs")
    return items + seed_rows(route)


# --------------------------------------------------------------------------- cleaning + splitting
def clean(rows):
    """Exact-code dedup; drop code that appears with both labels."""
    labels = defaultdict(set)
    for r in rows:
        labels[r["code"]].add(r["label"])
    out, seen, conflict = [], set(), 0
    for r in rows:
        if len(labels[r["code"]]) > 1:
            conflict += 1
            continue
        if r["code"] in seen:
            continue
        seen.add(r["code"])
        out.append(r)
    print(f"  dedup: {len(rows)} -> {len(out)} rows ({conflict} dropped for conflicting labels)")
    return out


def group_split(rows, seed=42, fracs=(0.8, 0.1, 0.1)):
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(r)
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    total = len(rows)
    splits = {"train": [], "val": [], "test": []}
    acc = 0
    for k in keys:
        if acc < fracs[0] * total:
            name = "train"
        elif acc < (fracs[0] + fracs[1]) * total:
            name = "val"
        else:
            name = "test"
        splits[name].extend(groups[k])
        acc += len(groups[k])
    for v in splits.values():
        random.Random(seed).shuffle(v)
    return splits


def write(path, rows):
    with open(path, "w", encoding="utf8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic-frac", type=float, default=0.25,
                    help="synthetic rows per route, as a fraction of that route's real rows")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"Snippet parse check: {PARSER_NAME}")

    stats = {}
    real = clean(load_vudenc(stats) + load_crossvul(stats))
    real_counts = Counter(r["expert_route"] for r in real)
    rows = clean(real + load_synthetic(real_counts, args.synthetic_frac))

    by_route = defaultdict(list)
    for r in rows:
        by_route[r["expert_route"]].append(r)
    for route in SEED_PAIRS:          # a route with no data at all still gets its seed pairs
        if route not in by_route:
            by_route[route] = seed_rows(route)

    router = {"train": [], "val": [], "test": []}
    print("\nroute           split  rows  vuln  safe  sources")
    for route in sorted(by_route):
        # thin routes get bigger val/test splits so their metrics are not computed on a handful of rows
        fracs = (0.8, 0.1, 0.1) if len(by_route[route]) >= 1000 else (0.7, 0.15, 0.15)
        for name, items in group_split(by_route[route], fracs=fracs).items():
            items = ensure_both_classes(route, name, items)
            write(OUT / f"{route}_{name}.jsonl", items)
            router[name].extend(items)
            c = Counter(r["label"] for r in items)
            src = Counter(r["source_dataset"] for r in items)
            print(f"{route:15s} {name:5s} {len(items):5d} {c[1]:5d} {c[0]:5d}  {dict(src)}")
    for name in ("train", "val"):
        random.Random(42).shuffle(router[name])
        write(OUT / f"router_{name}.jsonl", router[name])
        print(f"router {name}: {len(router[name])} rows {dict(Counter(r['expert_route'] for r in router[name]))}")

    se = clean(load_securityeval())
    write(OUT / "securityeval_eval.jsonl", se)
    print(f"securityeval_eval: {len(se)} insecure samples (eval only) {dict(Counter(r['cwe'] for r in se))}")


if __name__ == "__main__":
    main()
