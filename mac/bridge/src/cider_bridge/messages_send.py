"""Raw iMessage send. NOT exposed to Claude: the gateway only calls it after a phone-approved request."""
import re
import subprocess

MAX_TEXT = 2000
SCRIPT = """on run argv
  set theHandle to item 1 of argv
  set theText to item 2 of argv
  tell application "Messages"
    set targetService to 1st service whose service type = iMessage
    set targetBuddy to buddy theHandle of targetService
    send theText to targetBuddy
  end tell
end run"""
EMAIL = re.compile(r"^[^\s@<>,;\"']+@[^\s@<>,;\"']+\.[^\s@<>,;\"']+$")


def normalize_handle(raw: str) -> str:
    h = (raw or "").strip()
    if "@" in h:
        h = h.lower()
        if not EMAIL.match(h):
            raise ValueError("invalid email handle")
        return h
    digits = re.sub(r"\D", "", h)
    if len(digits) == 10:
        digits = "1" + digits
    if not 8 <= len(digits) <= 15 or len(re.sub(r"\D", "", h)) < 10 and not h.startswith("+"):
        raise ValueError("invalid phone number")
    return "+" + digits


def _osascript(handle, text):
    r = subprocess.run(["osascript", "-e", SCRIPT, handle, text], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "osascript failed").strip()[:300])
    return r.stdout


def send_message(handle, text, runner=None):
    h = normalize_handle(handle)
    if not (text or "").strip() or len(text) > MAX_TEXT:
        raise ValueError(f"text must be 1-{MAX_TEXT} characters")
    (runner or _osascript)(h, text)
    return {"sent_to": h, "chars": len(text)}
