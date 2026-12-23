import hashlib
import json
from pathlib import Path

import pytest

from cider_gateway.approval_request import canonical_json, challenge_for, fingerprint, validate_request

VECTORS = json.loads((Path(__file__).parents[3] / "shared" / "challenge_vectors.json").read_text())


@pytest.mark.parametrize("v", VECTORS)
def test_vectors_match(v):
    assert canonical_json(v["request"]).decode() == v["canonical"]
    assert challenge_for(v["request"]).hex() == v["challenge_hex"]
    # independent computation
    assert hashlib.sha256(v["canonical"].encode()).hexdigest() == v["challenge_hex"]


def test_key_order_irrelevant():
    a = {"b": 1, "a": {"y": 1, "x": 2}}
    assert canonical_json(a) == canonical_json({"a": {"x": 2, "y": 1}, "b": 1})


def test_unicode_not_escaped():
    assert "é".encode() in canonical_json({"s": "é"})


def test_fingerprint_shape():
    fp = fingerprint(VECTORS[0]["request"])
    assert len(fp) == 9 and fp[4] == "-" and fp.replace("-", "").isalnum()
    assert fp.replace("-", "").lower() == VECTORS[0]["challenge_hex"][:8]


def test_validate_rejects_missing_and_extra_fields():
    ok = dict(VECTORS[0]["request"])
    validate_request(ok)
    bad = dict(ok); del bad["nonce"]
    with pytest.raises(ValueError):
        validate_request(bad)
    with pytest.raises(ValueError):
        validate_request({**ok, "extra": 1})
    with pytest.raises(ValueError):
        validate_request({**ok, "args": []})
    with pytest.raises(ValueError):
        validate_request({**ok, "expires_at": "soon"})


def test_build_request_shape():
    from cider_gateway.approval_request import build_request
    r = build_request("id1", "mail", "mail_send-email", {"a": 1}, 1000.4, 600)
    validate_request(r)
    assert r["expires_at"] == 1600 and r["approval_id"] == "id1" and len(r["nonce"]) >= 20
    assert build_request("id1", "mail", "t", {}, 0, 1)["nonce"] != r["nonce"]
