import pytest

from cider_gateway.mailpolicy import validate_send


def test_valid_message_is_normalised():
    out = validate_send(["Steve@Example.com "], ["mia@example.com"], "Deck", "Here it is")
    assert out == {"to": ["steve@example.com"], "cc": ["mia@example.com"], "subject": "Deck", "body": "Here it is"}


@pytest.mark.parametrize("to", [[], ["not-an-address"], ["a@example.com\nbcc: evil@example.com"], ["a@example.com, c@example.com"], ["a b@example.com"]])
def test_bad_recipients_rejected(to):
    with pytest.raises(ValueError):
        validate_send(to, None, "s", "b")


def test_subject_body_rules():
    with pytest.raises(ValueError):
        validate_send(["a@example.com"], None, "line1\nBcc: x@example.com", "b")  # header injection
    with pytest.raises(ValueError):
        validate_send(["a@example.com"], None, "", "b")
    with pytest.raises(ValueError):
        validate_send(["a@example.com"], None, "s", "")
    with pytest.raises(ValueError):
        validate_send(["a@example.com"], None, "s", "x" * 20_001)


def test_recipient_cap():
    with pytest.raises(ValueError):
        validate_send([f"u{i}@x.com" for i in range(11)], None, "s", "b")
