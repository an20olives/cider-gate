import pytest

from cider_bridge import config


def test_env_token_overrides_keychain():
    cfg = config.load(env={"CIDER_BRIDGE_TOKEN": "e" * 32}, keychain_reader=lambda: "k" * 32)
    assert cfg.token == "e" * 32


def test_keychain_used_when_no_env():
    cfg = config.load(env={}, keychain_reader=lambda: "k" * 32)
    assert cfg.token == "k" * 32


def test_defaults():
    cfg = config.load(env={"CIDER_BRIDGE_TOKEN": "x" * 32}, keychain_reader=lambda: None)
    assert cfg.port == 8765
    assert cfg.upstream[-1] == "mcp-server-apple-events@1.6.2"
    assert cfg.upstream[:2] == ["npx", "-y"]


def test_missing_token_raises():
    with pytest.raises(config.ConfigError):
        config.load(env={}, keychain_reader=lambda: None)


def test_short_token_raises():
    with pytest.raises(config.ConfigError):
        config.load(env={"CIDER_BRIDGE_TOKEN": "short"}, keychain_reader=lambda: None)
