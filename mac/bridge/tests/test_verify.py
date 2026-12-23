import copy

import pytest

from cider_bridge.approval_request import challenge_for
from cider_bridge.trust import SpentStore, TrustStore
from cider_bridge.verify import ApprovalRejected, verify_approval
from tests.fixtures.authenticator import TestAuthenticator

ORIGIN = "https://pi.example.ts.net:10003"
RP = "pi.example.ts.net"
NOW = 1_000_000.0


def make_request(**over):
    r = {"approval_id": "A1", "kind": "mail", "tool": "mail_send-email",
         "args": {"to": ["x@example.com"], "subject": "s", "body": "b"},
         "expires_at": NOW + 600, "nonce": "N1"}
    r.update(over)
    return r


@pytest.fixture
def env(tmp_path):
    auth = TestAuthenticator(ORIGIN, RP)
    trust = TrustStore(tmp_path / "p.json")
    trust.add(auth.credential_id, auth.public_key_b64, "iphone", NOW)
    spent = SpentStore(tmp_path / "s.json", clock=lambda: NOW)
    return auth, trust, spent


def run(env, request, assertion, now=NOW):
    _, trust, spent = env
    return verify_approval(request, assertion, trust, spent, origin=ORIGIN, rp_id=RP, now=now)


def reason(env, request, assertion, now=NOW):
    with pytest.raises(ApprovalRejected) as e:
        run(env, request, assertion, now)
    return e.value.reason


def test_happy_path(env):
    r = make_request()
    v = run(env, r, env[0].sign(challenge_for(r)))
    assert v.label == "iphone" and v.credential_id == env[0].credential_id and len(v.request_hash) == 64


def test_altered_args_after_signing(env):
    r = make_request()
    a = env[0].sign(challenge_for(r))
    r2 = copy.deepcopy(r); r2["args"]["to"] = ["evil@example.com"]
    assert reason(env, r2, a) == "challenge_mismatch"
    r3 = make_request(approval_id="OTHER")
    assert reason(env, r3, a) == "challenge_mismatch"


def test_wrong_origin_rp_uv_type(env):
    r = make_request(); c = challenge_for(r)
    assert reason(env, r, env[0].sign(c, origin="https://evil.example")) == "origin"
    assert reason(env, r, env[0].sign(c, rp_id="evil.example")) == "rp_id"
    assert reason(env, r, env[0].sign(c, uv=False)) == "user_verification"
    assert reason(env, r, env[0].sign(c, kind="webauthn.create")) == "malformed"


def test_unknown_credential_and_bad_signature(env, tmp_path):
    r = make_request(); c = challenge_for(r)
    other = TestAuthenticator(ORIGIN, RP)
    assert reason(env, r, other.sign(c)) == "unknown_credential"
    forged = env[0].sign(c)
    forged["response"]["signature"] = other.sign(c)["response"]["signature"]
    assert reason(env, r, forged) == "bad_signature"


def test_expired(env):
    r = make_request(expires_at=NOW)
    assert reason(env, r, env[0].sign(challenge_for(r))) == "expired"


def test_replay_and_failed_attempt_does_not_burn(env):
    r = make_request(); c = challenge_for(r)
    assert reason(env, r, env[0].sign(c, uv=False)) == "user_verification"
    run(env, r, env[0].sign(c))  # still usable after a failed attempt
    assert reason(env, r, env[0].sign(c)) == "replayed"


def test_malformed(env):
    assert reason(env, {"approval_id": "x"}, {}) == "malformed"
    r = make_request()
    assert reason(env, r, {"id": env[0].credential_id}) == "malformed"
