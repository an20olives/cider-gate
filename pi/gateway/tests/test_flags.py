from cider_gateway.flags import risk_flags


def test_clean_known_recipient_has_no_flags():
    assert risk_flags(["a@example.com"], {"a@example.com": True}, "hello") == []


def test_bidi_in_address_or_text():
    assert "hidden-direction-characters" in risk_flags(["a‮@example.com"], {"a‮@example.com": True})
    assert "hidden-direction-characters" in risk_flags(["a@example.com"], {"a@example.com": True}, "pay‮txt")


def test_lookalike_domains():
    cyr = "a@exаmple.com"  # Cyrillic a
    assert "lookalike-domain" in risk_flags([cyr], {cyr: True})
    puny = "a@xn--exmple-cua.example"
    assert "lookalike-domain" in risk_flags([puny], {puny: True})
    assert "lookalike-domain" not in risk_flags(["é@example.com"], {"é@example.com": True})  # only the domain counts


def test_not_in_contacts():
    assert risk_flags(["new@example.com"], {}) == ["not-in-contacts"]
