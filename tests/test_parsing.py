"""Stage 1: tree-sitter parsing, CFG and name canonicalisation."""
from aumoe.parsing.tree_sitter_py import PythonParser, model_input_text


def test_valid_code_parses_with_cfg():
    s = PythonParser().parse("def f(x):\n    if x:\n        return 1\n    return 2\n")
    assert s.parse_ok and s.error == ""
    assert s.cfg.number_of_nodes() > 0 and s.cfg.number_of_edges() > 0
    assert s.normalized_tokens


def test_broken_code_returns_parse_ok_false_without_raising():
    s = PythonParser().parse("def f(:")
    assert s.parse_ok is False
    assert s.error


def test_variable_renames_do_not_change_tokens():
    p = PythonParser()
    a = p.parse("def run(user_input):\n    os.system('ls ' + user_input)\n")
    b = p.parse("def run(zzz):\n    os.system('ls ' + zzz)\n")
    assert a.normalized_tokens == b.normalized_tokens


def test_call_targets_and_string_literals_preserved():
    toks = PythonParser().parse("def f(a):\n    if a == 'MAGIC_1337':\n        eval(a)\n").normalized_tokens
    assert "'MAGIC_1337'" in toks
    assert "eval" in toks


def test_model_input_text_falls_back_to_raw_source():
    broken = "def f(:\n  pass"
    assert model_input_text(broken) == broken
    assert "VAR_" in model_input_text("def f(a):\n    return a\n")
