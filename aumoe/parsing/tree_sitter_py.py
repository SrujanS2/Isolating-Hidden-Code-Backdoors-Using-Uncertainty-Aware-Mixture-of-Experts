"""
aumoe/parsing/tree_sitter_py.py - Python parser: source -> ParsedSnippet (AST + CFG).
Turns a Python source string into a ParsedSnippet object, robust to broken input.
"""

import tree_sitter
import tree_sitter_python
import networkx as nx
from dataclasses import dataclass
from typing import Any, List, Dict

@dataclass
class ParsedSnippet:
    raw_source: str
    ast_root: Any
    cfg: nx.DiGraph
    normalized_tokens: List[str]
    parse_ok: bool
    error: str = ""


class PythonParser:
    def __init__(self):
        # We assume tree-sitter version >= 0.22 as it ships with new Python bindings.
        # Verified locally with tree-sitter==0.26.0 and tree-sitter-python==0.25.0
        self.language = tree_sitter.Language(tree_sitter_python.language())
        self.parser = tree_sitter.Parser(self.language)

    def parse(self, code: str) -> ParsedSnippet:
        """
        Parses Python code into a robust ParsedSnippet.
        Fails gracefully without raising if the code is malformed.
        """
        try:
            tree = self.parser.parse(bytes(code, "utf8"))
            root = tree.root_node
            
            # If tree-sitter detects syntax errors, treat it as a parse failure
            if root.has_error:
                return ParsedSnippet(
                    raw_source=code,
                    ast_root=root,
                    cfg=nx.DiGraph(),
                    normalized_tokens=[],
                    parse_ok=False,
                    error="Syntax error detected by tree-sitter"
                )
                
            cfg = self._build_cfg(root)
            tokens = self._extract_tokens(root)
            
            return ParsedSnippet(
                raw_source=code,
                ast_root=root,
                cfg=cfg,
                normalized_tokens=tokens,
                parse_ok=True
            )
        except Exception as e:
            return ParsedSnippet(
                raw_source=code,
                ast_root=None,
                cfg=nx.DiGraph(),
                normalized_tokens=[],
                parse_ok=False,
                error=str(e)
            )

    def _build_cfg(self, root) -> nx.DiGraph:
        """
        Builds a basic structural CFG.
        Node model: Each node represents an AST statement/block with its AST type.
        Edge model: Sequential execution and branching (if/while/for).
        """
        G = nx.DiGraph()
        
        def walk(node, parent_id):
            node_id = id(node)
            G.add_node(node_id, label=node.type)
            
            if parent_id is not None:
                G.add_edge(parent_id, node_id)
            
            # Simple control flow representation by chaining block statements
            prev_id = node_id
            if node.type == "block":
                for child in node.named_children:
                    child_id = walk(child, prev_id)
                    prev_id = child_id
                return prev_id
            elif node.type in ("if_statement", "for_statement", "while_statement", "function_definition"):
                for child in node.named_children:
                    walk(child, node_id)
                return node_id
            else:
                for child in node.named_children:
                    walk(child, node_id)
                return node_id
                
        walk(root, None)
        return G

    def _extract_tokens(self, root) -> List[str]:
        """
        Extracts tokens in order while canonicalizing identifier names.
        Preserves string literals and call targets (like attributes/functions).
        """
        tokens = []
        var_map: Dict[str, str] = {}
        var_count = 0
        
        def walk(node):
            nonlocal var_count
            
            # Preserve string literals completely
            if node.type == "string":
                tokens.append(node.text.decode("utf8"))
                return
                
            if len(node.children) == 0:
                text = node.text.decode("utf8") if node.text else ""
                if not text:
                    return
                
                # Check for identifiers that should be canonicalized vs preserved
                if node.type == "identifier":
                    parent = node.parent
                    preserve = False
                    if parent:
                        # Preserve function call targets: e.g., Popen in subprocess.Popen()
                        if parent.type == "call" and parent.child_by_field_name("function") == node:
                            preserve = True
                        # Preserve attribute targets
                        elif parent.type == "attribute" and parent.child_by_field_name("attribute") == node:
                            preserve = True
                        # Preserve package names in import declarations
                        elif parent.type in ("dotted_name", "aliased_import", "import_prefix"):
                            preserve = True
                    
                    if not preserve:
                        if text not in var_map:
                            var_map[text] = f"VAR_{var_count}"
                            var_count += 1
                        tokens.append(var_map[text])
                    else:
                        tokens.append(text)
                else:
                    tokens.append(text)
            else:
                for child in node.children:
                    walk(child)
                        
        walk(root)
        return tokens

_DEFAULT_PARSER = None


def model_input_text(code: str, parser: "PythonParser | None" = None) -> str:
    """Text fed to UniXcoder for one snippet - shared by training and inference.

    Uses the name-canonicalised token stream when the code parses, otherwise the raw
    source (an empty string would make every unparseable sample look identical).
    """
    global _DEFAULT_PARSER
    if parser is None:
        if _DEFAULT_PARSER is None:
            _DEFAULT_PARSER = PythonParser()
        parser = _DEFAULT_PARSER
    snippet = parser.parse(code)
    if snippet.parse_ok and snippet.normalized_tokens:
        return " ".join(snippet.normalized_tokens)
    return code


def snippet_text(snippet: ParsedSnippet) -> str:
    """Same rule as model_input_text, for an already-parsed snippet."""
    if snippet.parse_ok and snippet.normalized_tokens:
        return " ".join(snippet.normalized_tokens)
    return snippet.raw_source


if __name__ == "__main__":
    parser = PythonParser()
    
    examples = [
        "def run_cmd(my_input):\n    subprocess.Popen('ls ' + my_input)",
        "import pickle\ndef load_data(payload):\n    return pickle.loads(payload)",
        "def f(:"
    ]
    
    for i, code in enumerate(examples, 1):
        print(f"--- Example {i} ---")
        print(f"Input:\\n{code}")
        snippet = parser.parse(code)
        print(f"parse_ok: {snippet.parse_ok}")
        if snippet.parse_ok:
            print(f"Normalized Tokens: {' '.join(snippet.normalized_tokens)}")
            print(f"CFG Nodes: {snippet.cfg.number_of_nodes()}, Edges: {snippet.cfg.number_of_edges()}")
        else:
            print(f"Error: {snippet.error}")
        print()
