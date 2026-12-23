import pytest

from cider_bridge.approval_request import challenge_for
from cider_bridge.enroll import EnrollmentError, EnrollmentSessions, make_enroll_tools
from cider_bridge.config import Config
from cider_bridge.trust import TrustStore
from tests.fixtures.authenticator import TestAuthenticator
from webauthn.helpers import base64url_to_bytes

ORIGIN = "https://pi.example.ts.net:10003"
RP = "pi.example.ts.net"


@pytest.fixture
def env(tmp_path):
    now = [1000.0]
    trust = TrustStore(tmp_path / "p.json")
    s = EnrollmentSessions(trust, tmp_path / "e.json", origin=ORIGIN, rp_id=RP, clock=lambda: now[0])
    return s, trust, now, TestAuthenticator(ORIGIN, RP)


def enrol(s, auth, label="iphone", **kw):
    code = s.create(label)
    opts = s.begin(code)
    return code, s.finish(code, auth.register(base64url_to_bytes(opts["challenge"]), **kw))


def test_happy_path_and_options_shape(env):
    s, trust, _, auth = env
    code = s.create("iphone")
    assert len(code) == 9 and code[4] == "-"
    opts = s.begin(code)
    assert opts["pubKeyCredParams"] == [{"type": "public-key", "alg": -7}]
    assert opts["authenticatorSelection"]["userVerification"] == "required"
    out = s.finish(code, auth.register(base64url_to_bytes(opts["challenge"])))
    assert out["label"] == "iphone" and trust.get(auth.credential_id)["label"] == "iphone"


def test_code_is_single_use(env):
    s, _, _, auth = env
    code, _ = enrol(s, auth)
    with pytest.raises(EnrollmentError) as e:
        s.begin(code)
    assert e.value.reason == "bad_code"


def test_expiry(env):
    s, _, now, _ = env
    code = s.create("iphone")
    now[0] += 601
    with pytest.raises(EnrollmentError) as e:
        s.begin(code)
    assert e.value.reason == "expired"


def test_five_wrong_attempts_lock_even_the_right_code(env):
    s, _, now, _ = env
    code = s.create("iphone")
    for _ in range(5):
        with pytest.raises(EnrollmentError):
            s.begin("AAAA-AAAA")
    with pytest.raises(EnrollmentError) as e:
        s.begin(code)
    assert e.value.reason == "locked"
    now[0] += 601
    s.begin(s.create("iphone"))  # lock lapsed; the old code had expired by then


def test_wrong_origin_and_duplicate_label_rejected(env, tmp_path):
    s, trust, _, auth = env
    code = s.create("iphone")
    opts = s.begin(code)
    with pytest.raises(EnrollmentError):
        s.finish(code, auth.register(base64url_to_bytes(opts["challenge"]), origin="https://evil.example"))
    enrol(s, auth)
    other = TestAuthenticator(ORIGIN, RP)
    code2 = s.create("iphone")
    o2 = s.begin(code2)
    with pytest.raises(EnrollmentError):
        s.finish(code2, other.register(base64url_to_bytes(o2["challenge"])))


def test_remove_device_rules(tmp_path):
    cfg = Config(host="", port=0, token="x" * 40, upstream=[], origin=ORIGIN, trust_path=str(tmp_path / "p.json"),
                 spent_path=str(tmp_path / "s.json"), audit_path=str(tmp_path / "a.jsonl"))
    trust = TrustStore(cfg.trust_path)
    a, b = TestAuthenticator(ORIGIN, RP), TestAuthenticator(ORIGIN, RP)
    trust.add(a.credential_id, a.public_key_b64, "iphone", 1.0)
    trust.add(b.credential_id, b.public_key_b64, "mac", 1.0)
    _, _, remove = make_enroll_tools(cfg, clock=lambda: 100.0)

    def rq(label, n):
        return {"approval_id": f"R{n}", "kind": "device", "tool": "remove_device", "args": {"label": label},
                "expires_at": 9e9, "nonce": f"N{n}"}

    r = rq("iphone", 1)
    assert remove(r, a.sign(challenge_for(r))) == {"status": "rejected", "reason": "malformed"}  # self
    r = rq("ghost", 2)
    assert remove(r, b.sign(challenge_for(r)))["status"] == "rejected"
    r = rq("iphone", 3)
    assert remove(r, b.sign(challenge_for(r))) == {"status": "removed", "label": "iphone"}
    assert [d["label"] for d in trust.list()] == ["mac"]
    r = rq("mac", 4)  # the only remaining device cannot sign its own removal
    assert remove(r, b.sign(challenge_for(r)))["status"] == "rejected"
