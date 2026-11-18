"""Streamlit demo: helpers + every sidebar section renders (fake pipeline, no models)."""
import pytest

from aumoe.demo.app import PAGES, code_html, meaningful_tokens
from tests.conftest import FakeRouter, FakeSandbox

CODE = "import os\n\ndef f(u, c):\n    if u == 'X_1337':\n        os.system(c)\n"


def test_safe_code_is_shown_plain_and_green():
    out = code_html(CODE, [("system", 1.0)], "SAFE")
    assert "SAFE" in out and "class=\"hot\"" not in out and "class=\"tok\"" not in out


def test_flagged_code_highlights_suspicious_lines():
    out = code_html(CODE, [("system", 1.0), ("'X_1337'", 0.4), ("VAR_0", 0.9), ("(", 0.5)], "QUARANTINE")
    assert out.count('class="hot"') == 2 and "2 suspicious line(s)" in out
    assert '<span class="tok">system</span>' in out


def test_meaningful_tokens_skips_noise():
    assert meaningful_tokens([("(", 1.0), ("VAR_1", 0.9), ("def", 0.8), ("eval", 0.7), ("x", -0.5)]) == [("eval", 0.7)]


@pytest.mark.parametrize("dangerous", [False, True])
def test_every_section_renders(make_pipeline, monkeypatch, dangerous):
    testing = pytest.importorskip("streamlit.testing.v1")
    import aumoe.pipeline.orchestrator as orch

    pipe = make_pipeline(router=FakeRouter((1 / 3, 1 / 3, 1 / 3)), inj=0.9, sandbox=FakeSandbox(dangerous))
    monkeypatch.setattr(orch, "AUMoEPipeline", lambda *a, **k: pipe)

    at = testing.AppTest.from_string("from aumoe.demo.app import app\napp()", default_timeout=30)
    at.run()
    assert not at.exception
    for page in PAGES:                       # before any scan: every page shows a hint, no crash
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, page
    at.sidebar.radio[0].set_value(PAGES[0]).run()
    scan = next(b for b in at.button if "Scan" in b.label and "🛡" in b.label)
    scan.click().run()
    assert not at.exception
    html = "".join(m.value for m in at.markdown)
    assert "QUARANTINE" in html and 'class="hot"' in html
    for page in PAGES:                       # after a scan: every section renders
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, page
