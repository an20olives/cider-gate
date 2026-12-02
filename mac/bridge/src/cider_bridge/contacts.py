"""Read-only Apple Contacts search (Contacts.framework via PyObjC). No create/update/delete code exists on purpose."""
import re
import threading

MAX_QUERY = 100


def _v(x):
    """PyObjC exposes Objective-C properties as methods; plain attributes pass through."""
    return x() if callable(x) else x


def _label(p) -> str:
    """Apple labels look like _$!<Mobile>!$_ ; show them as 'Mobile'."""
    raw = _v(getattr(p, "label", None)) or ""
    m = re.fullmatch(r"_\$!<(.+)>!\$_", str(raw))
    return m.group(1) if m else str(raw)


def format_contact(c) -> dict:
    return {
        "name": f"{_v(c.givenName)} {_v(c.familyName)}".strip(),
        "organization": _v(c.organizationName) or "",
        "phones": [str(_v(_v(p.value).stringValue)) for p in _v(c.phoneNumbers)],
        "labeled_phones": [{"label": _label(p), "number": str(_v(_v(p.value).stringValue))} for p in _v(c.phoneNumbers)],
        "emails": [str(_v(e.value)) for e in _v(c.emailAddresses)],
    }


class _RealStore:
    """Thin wrapper over CNContactStore; imported lazily so tests run anywhere."""

    def __init__(self):
        import Contacts as CN  # type: ignore

        self.CN, self.store = CN, CN.CNContactStore.alloc().init()
        done, ok = threading.Event(), {}

        def handler(granted, error):
            ok["granted"], ok["error"] = granted, error
            done.set()

        self.store.requestAccessForEntityType_completionHandler_(CN.CNEntityTypeContacts, handler)
        if not done.wait(60) or not ok.get("granted"):
            raise PermissionError("Contacts access was not granted to CiderPress. Allow it in System Settings > Privacy & Security > Contacts.")

    def search(self, query: str):
        CN = self.CN
        if "@" in query:
            pred = CN.CNContact.predicateForContactsMatchingEmailAddress_(query)
        elif re.fullmatch(r"[+\d\s().-]{5,}", query):
            pred = CN.CNContact.predicateForContactsMatchingPhoneNumber_(CN.CNPhoneNumber.phoneNumberWithStringValue_(query))
        else:
            pred = CN.CNContact.predicateForContactsMatchingName_(query)
        keys = [CN.CNContactGivenNameKey, CN.CNContactFamilyNameKey, CN.CNContactOrganizationNameKey,
                CN.CNContactPhoneNumbersKey, CN.CNContactEmailAddressesKey]
        res, _err = self.store.unifiedContactsMatchingPredicate_keysToFetch_error_(pred, keys, None)
        return list(res or [])


def search_contacts(query: str, limit: int = 20, store=None) -> list[dict]:
    q = (query or "").strip()
    if not q or len(q) > MAX_QUERY:
        raise ValueError(f"query must be 1-{MAX_QUERY} characters")
    store = store or _RealStore()
    return [format_contact(c) for c in store.search(q)[: max(1, min(limit, 50))]]
