import pytest

from cider_bridge import contacts


class _Phone:
    def __init__(self, s): self._s = s
    def stringValue(self): return self._s


class _Labeled:
    def __init__(self, v, label=None): self._v, self._l = v, label
    def value(self): return self._v
    def label(self): return self._l


class FakeContact:
    """Mimics PyObjC: Objective-C properties are METHODS (givenName(), phoneNumbers(), ...)."""

    def __init__(self, given, family, org="", phones=(), emails=()):
        self._g, self._f, self._o = given, family, org
        self._p = [_Labeled(_Phone(p[0]), p[1]) if isinstance(p, tuple) else _Labeled(_Phone(p)) for p in phones]
        self._e = [_Labeled(e) for e in emails]

    def givenName(self): return self._g
    def familyName(self): return self._f
    def organizationName(self): return self._o
    def phoneNumbers(self): return self._p
    def emailAddresses(self): return self._e


class FakeStore:
    def __init__(self, people):
        self.people = people

    def search(self, query):
        q = query.lower()
        return [p for p in self.people if q in f"{p.givenName()} {p.familyName()} {p.organizationName()}".lower()
                or any(q in e.value().lower() for e in p.emailAddresses())]


def test_format_contact():
    c = FakeContact("Sam", "Lee", "Acme", phones=[("+1 555 0100", "_$!<Mobile>!$_"), ("+1 555 0199", "Business")],
                    emails=["sam@acme.example"])
    assert contacts.format_contact(c) == {"name": "Sam Lee", "organization": "Acme",
                                          "phones": ["+1 555 0100", "+1 555 0199"],
                                          "labeled_phones": [{"label": "Mobile", "number": "+1 555 0100"},
                                                             {"label": "Business", "number": "+1 555 0199"}],
                                          "emails": ["sam@acme.example"]}


def test_search_limits_and_formats():
    store = FakeStore([FakeContact("Sam", "Lee"), FakeContact("Stephanie", "Ng"), FakeContact("Mia", "Lopez")])
    out = contacts.search_contacts("ste", limit=1, store=store)
    assert len(out) == 1 and out[0]["name"] in ("Sam Lee", "Stephanie Ng")


def test_search_rejects_empty_and_huge_queries():
    store = FakeStore([])
    for bad in ("", "  ", "x" * 200):
        with pytest.raises(ValueError):
            contacts.search_contacts(bad, store=store)


def test_module_is_read_only():
    assert not any(n in dir(contacts) for n in ("delete_contact", "update_contact", "create_contact", "save"))
