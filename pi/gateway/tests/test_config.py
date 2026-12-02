import pytest

from cider_gateway.config import ConfigError, load

ENV = {
    "CIDER_MAC_URL": "http://100.64.0.9:8765/mcp",
    "CIDER_PUBLIC_URL": "https://pi.example.ts.net",
    "CIDER_ALLOWED_EMAIL": "me@example.com",
}
CREDS = {"mac_token": "m" * 32, "google_client_id": "gid", "google_client_secret": "gsecret", "jwt_key": "j" * 32}


@pytest.fixture
def cred_dir(tmp_path):
    for k, v in CREDS.items():
        (tmp_path / k).write_text(v + "\n")
    return tmp_path


def test_loads_all(cred_dir):
    cfg = load(ENV, cred_dir)
    assert cfg.mac_token == "m" * 32 and cfg.port == 18443 and cfg.allowed_email == "me@example.com"


def test_missing_credential_names_it_not_value(cred_dir):
    (cred_dir / "google_client_secret").unlink()
    with pytest.raises(ConfigError) as e:
        load(ENV, cred_dir)
    assert "google_client_secret" in str(e.value)


def test_secrets_not_in_repr(cred_dir):
    cfg = load(ENV, cred_dir)
    r = repr(cfg)
    assert "gsecret" not in r and "m" * 32 not in r and "j" * 32 not in r


def test_allowed_email_required(cred_dir):
    env = {k: v for k, v in ENV.items() if k != "CIDER_ALLOWED_EMAIL"}
    with pytest.raises(ConfigError) as e:
        load(env, cred_dir)
    assert "CIDER_ALLOWED_EMAIL" in str(e.value)
