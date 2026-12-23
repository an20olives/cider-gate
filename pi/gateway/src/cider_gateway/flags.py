"""Warnings shown on the approval card for things a human eye misses."""
import unicodedata

BIDI = set("‪‫‬‭‮⁦⁧⁨⁩‎‏؜")


def _has_bidi(s: str) -> bool:
    return any(ch in BIDI for ch in s)


def _lookalike(addr: str) -> bool:
    if "@" not in addr:
        return False
    domain = addr.rsplit("@", 1)[1]
    return any(ord(c) > 127 for c in domain) or any(label.lower().startswith("xn--") for label in domain.split("."))


def risk_flags(addresses, in_contacts, text=""):
    flags = []
    if any(_has_bidi(a) for a in addresses) or _has_bidi(text):
        flags.append("hidden-direction-characters")
    if any(_lookalike(a) for a in addresses):
        flags.append("lookalike-domain")
    if any(not in_contacts.get(a, False) for a in addresses):
        flags.append("not-in-contacts")
    return flags
