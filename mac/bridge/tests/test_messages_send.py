import pytest

from cider_bridge import messages_send as ms


def test_handle_normalisation_and_validation():
    assert ms.normalize_handle("+1 (555) 010-0000") == "+15550100000"
    assert ms.normalize_handle("555-010-0000") == "+15550100000"
    assert ms.normalize_handle(" Steve@Example.com ") == "steve@example.com"
    for bad in ("", "abc", "12", "+1" + "9" * 20, "a b@example.com", "x@example"):
        with pytest.raises(ValueError):
            ms.normalize_handle(bad)


def test_text_validation():
    for bad in ("", "  ", "x" * 2001):
        with pytest.raises(ValueError):
            ms.send_message("+15550100000", bad, runner=lambda *a: "")


def test_script_receives_arguments_not_string_interpolation():
    nasty = 'x" & (do shell script "rm -rf /") & "'
    assert nasty not in ms.SCRIPT
    calls = []
    ms.send_message("+15550100000", nasty, runner=lambda handle, text: calls.append((handle, text)) or "")
    assert calls == [("+15550100000", nasty)]


def test_runner_failure_is_reported():
    def boom(h, t):
        raise RuntimeError("Not authorized to send Apple events to Messages")
    with pytest.raises(RuntimeError):
        ms.send_message("+15550100000", "hi", runner=boom)
