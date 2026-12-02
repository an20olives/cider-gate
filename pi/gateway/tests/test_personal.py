from pathlib import Path

import pytest

from cider_gateway.guide import load_guide
from cider_gateway.mailpolicy import with_signature
from cider_gateway.personal import Personal, load_personal

TOML = """
[mail]
main = "me@example.com"
alternate = "me.alt@example.com"

[mail.signatures]
main = "Alex Example\\nt: 555-0100"
alternate = "Alex Example\\nt: 555-0100\\ne: me.alt@example.com"

[guide]
path = "{guide}"
"""


def test_missing_file_gives_safe_empty_defaults(tmp_path):
    p = load_personal(tmp_path / "nope.toml")
    assert p.senders == {} and p.signatures == {} and p.guide_path is None


def test_loads_senders_signatures_and_guide_path(tmp_path):
    g = tmp_path / "guide.md"
    g.write_text("# My guide\nLists are mine.")
    f = tmp_path / "personal.toml"
    f.write_text(TOML.format(guide=g))
    p = load_personal(f)
    assert p.senders == {"main": "me@example.com", "alternate": "me.alt@example.com"}
    assert p.signatures["main"].startswith("Alex Example")
    assert load_guide(p) == "# My guide\nLists are mine."


def test_guide_falls_back_to_the_packaged_generic_example():
    g = load_guide(Personal())
    assert "Lists are status" in g and "Done when:" in g


def test_signature_helper_uses_the_given_signature():
    p = Personal(senders={"main": "a@example.com"}, signatures={"main": "-- \nAlex"})
    assert with_signature("Hi", "main", p) == "Hi\n\n-- \nAlex"
    assert with_signature("Hi", "alternate", p) == "Hi"  # no signature configured: body unchanged


def test_env_override_for_the_config_path(tmp_path, monkeypatch):
    f = tmp_path / "x.toml"
    f.write_text('[mail]\nmain = "env@example.com"\n')
    monkeypatch.setenv("CIDER_PERSONAL", str(f))
    assert load_personal().senders == {"main": "env@example.com"}
