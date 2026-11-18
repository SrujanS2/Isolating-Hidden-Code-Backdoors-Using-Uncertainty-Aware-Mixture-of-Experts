"""
aumoe/experts/dependency.py - rule-based typosquat expert (no neural network).

Every imported top-level module is checked against:
  1. the Python standard library (sys.stdlib_module_names),
  2. the PyPI top-packages allowlist (top-pypi-packages.min.json, first 10,000 rows),
  3. common import-name != package-name aliases (yaml -> PyYAML, cv2 -> opencv-python ...).
An import that is in none of these but is within `levenshtein_threshold` edits of an
allowlisted name is reported as a likely typosquat (e.g. `reqeusts`, `numpyy`).
Unknown names far from every popular package are NOT flagged (they may be internal modules).
"""
from __future__ import annotations

import json
import re
import sys
from typing import List, Set

import Levenshtein

from aumoe.experts.base import BaseExpert, ExpertVote
from aumoe.parsing.tree_sitter_py import ParsedSnippet

# import name -> it is fine even though the PyPI package is named differently
IMPORT_ALIASES = {
    "yaml", "cv2", "sklearn", "bs4", "PIL", "dateutil", "google", "jwt", "dotenv", "magic",
    "serial", "Crypto", "OpenSSL", "attr", "pkg_resources", "setuptools", "skimage", "win32api",
    "win32con", "pythoncom", "pywintypes", "MySQLdb", "psycopg2", "zmq", "git", "github",
    "telegram", "discord", "docx", "pptx", "fitz", "nacl", "jose", "lxml", "markdown",
    "dns", "socks", "usb", "gi", "wx", "tensorflow", "torch", "torchvision", "keras",
}
FALLBACK_ALLOWLIST = {"requests", "urllib3", "certifi", "idna", "charset-normalizer", "numpy",
                      "pandas", "flask", "django", "boto3", "pyyaml", "setuptools"}

_IMPORT_RE = re.compile(r"^\s*(?:from\s+([A-Za-z_][\w\.]*)\s+import|import\s+([A-Za-z_][\w\., ]*))", re.M)


def _norm(name: str) -> str:
    return name.lower().replace("_", "-")


class DependencyExpert(BaseExpert):
    def __init__(self, top_10k_path: str, levenshtein_threshold: int = 2, min_typosquat_len: int = 4,
                 top_n: int = 10_000):
        self.route_name = "dependency"
        self.levenshtein_threshold = levenshtein_threshold
        self.min_typosquat_len = min_typosquat_len
        self.allowlist: Set[str] = set()
        self.allowlist_source = top_10k_path
        try:
            with open(top_10k_path, "r", encoding="utf8") as f:
                data = json.load(f)
            for item in data.get("rows", [])[:top_n]:
                self.allowlist.add(_norm(item["project"]))
        except Exception:
            self.allowlist = {_norm(x) for x in FALLBACK_ALLOWLIST}
            self.allowlist_source = "built-in fallback (allowlist file missing)"
        self.known = self.allowlist | {_norm(m) for m in getattr(sys, "stdlib_module_names", ())} \
            | {_norm(m) for m in IMPORT_ALIASES}
        # bucket allowlist by length for fast distance checks
        self._by_len = {}
        for name in self.allowlist:
            self._by_len.setdefault(len(name), []).append(name)

    # ------------------------------------------------------------------ imports
    def extract_imports(self, snippet: ParsedSnippet) -> List[str]:
        imports: List[str] = []
        root = snippet.ast_root
        if root is not None and snippet.parse_ok:
            def walk(node):
                if node.type == "import_statement":
                    for child in node.named_children:
                        if child.type == "dotted_name":
                            imports.append(child.text.decode("utf8").split(".")[0])
                        elif child.type == "aliased_import":
                            name_node = child.child_by_field_name("name")
                            if name_node:
                                imports.append(name_node.text.decode("utf8").split(".")[0])
                elif node.type == "import_from_statement":
                    name_node = node.child_by_field_name("module_name")
                    if name_node and name_node.type != "relative_import":
                        imports.append(name_node.text.decode("utf8").split(".")[0])
                else:
                    for child in node.children:
                        walk(child)
            walk(root)
        else:  # regex fallback for code tree-sitter could not parse
            for m in _IMPORT_RE.finditer(snippet.raw_source):
                if m.group(1):
                    imports.append(m.group(1).split(".")[0])
                else:
                    for part in m.group(2).split(","):
                        part = part.strip().split(" ")[0]
                        if part:
                            imports.append(part.split(".")[0])
        return sorted({i for i in imports if i})

    def closest_package(self, name: str):
        n = _norm(name)
        best = None
        for length in range(len(n) - self.levenshtein_threshold, len(n) + self.levenshtein_threshold + 1):
            for cand in self._by_len.get(length, []):
                d = Levenshtein.distance(n, cand)
                if 0 < d <= self.levenshtein_threshold and (best is None or d < best[1]):
                    best = (cand, d)
        return best

    # ------------------------------------------------------------------ inference
    def predict(self, snippet: ParsedSnippet) -> ExpertVote:
        imports = self.extract_imports(snippet)
        suspects = []
        for imp in imports:
            n = _norm(imp)
            if n in self.known or len(n) < self.min_typosquat_len:
                continue
            match = self.closest_package(imp)
            if match:
                suspects.append({"import": imp, "looks_like": match[0], "edit_distance": match[1]})
        threat = 1.0 if suspects else 0.0
        return ExpertVote(
            route=self.route_name,
            label=threat,
            logits=[1.0 - threat, threat],
            uncertainty=0.0,
            probs=[1.0 - threat, threat],
            trained=True,
            details={"imports": imports, "typosquats": suspects, "allowlist": self.allowlist_source},
        )
