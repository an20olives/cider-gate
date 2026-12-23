import pytest

from cider_bridge import approvals_log
from cider_bridge.cli import main
from cider_bridge.trust import TrustStore

ENV = {"CIDER_APPROVAL_ORIGIN": "https://pi.example.ts.net:10003"}


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setattr("cider_bridge.config.APPROVAL_ORIGIN_FILE", str(tmp_path / "no-origin-file"))
    paths = {"trust_path": str(tmp_path / "p.json"), "spent_path": str(tmp_path / "s.json"),
             "audit_path": str(tmp_path / "a.jsonl")}
    lines, notes = [], []

    def run(*argv, env=ENV):
        return main(list(argv), paths=paths, env=env, out=lines.append, notify=notes.append)
    return run, paths, lines, notes


def test_enroll_prints_code_and_notifies(ctx):
    run, paths, lines, notes = ctx
    assert run("enroll", "iphone") == 0
    assert any("iphone" in ln and "-" in ln for ln in lines) and notes
    assert (TrustStore(paths["trust_path"]).list() == [])  # nothing enrolled until the device registers


def test_enroll_needs_origin_and_unique_label(ctx):
    run, paths, lines, _ = ctx
    assert run("enroll", "iphone", env={}) == 2
    TrustStore(paths["trust_path"]).add("c", "k", "iphone", 1.0)
    assert run("enroll", "iphone") == 1


def test_devices_remove_log(ctx):
    run, paths, lines, _ = ctx
    t = TrustStore(paths["trust_path"])
    t.add("c1", "k1", "iphone", 1.0)
    t.add("c2", "k2", "mac", 2.0)
    assert run("devices") == 0 and any("iphone" in ln for ln in lines)
    assert run("remove", "ghost") == 1
    assert run("remove", "iphone") == 0 and [d["label"] for d in t.list()] == ["mac"]
    lines.clear()
    approvals_log.write(paths["audit_path"], {"time": 5.0, "outcome": "sent", "label": "mac", "tool": "mail_send-email",
                                              "recipient": "a@b.c", "subject": "Hi"})
    assert run("log", "-n", "5") == 0
    assert any("mail_send-email" in ln and "a@b.c" in ln for ln in lines)


class FakeDeps:
    def __init__(self, pending, typed="", result=None, fail=None, down=False):
        self.pending, self.typed, self.result, self.fail, self.down = pending, typed, result or {"status": "sent"}, fail, down
        self.sent, self.reports = [], []

    def fetch_pending(self):
        if self.down:
            raise ConnectionError("no route")
        return self.pending

    def ask(self, prompt):
        return self.typed

    def bridge_send(self, request):
        if self.fail:
            raise self.fail
        self.sent.append(request)
        return self.result

    def report(self, aid, status, error=None):
        self.reports.append((aid, status))


def item(i="A1", fp="LYING-PI"):
    # the Pi's own "fingerprint" is deliberately wrong: the CLI must recompute it
    return {"id": i, "kind": "mail", "fingerprint": fp, "summary": {"to": "pat"},
            "request": {"approval_id": i, "kind": "mail", "tool": "mail_send-email", "nonce": "n", "expires_at": 9e9,
                        "args": {"to": ["pat@example.com"], "subject": "Hi", "body": "Body"}}}


def real_fp(i="A1"):
    from cider_bridge.approval_request import fingerprint
    return fingerprint(item(i)["request"])


def test_approve_wrong_code_sends_nothing(ctx):
    run, paths, lines, _ = ctx
    d = FakeDeps([item()], typed="LYING-PI")  # the Pi's claimed code must not work
    assert main(["approve"], paths=paths, env=ENV, out=lines.append, deps=d) == 1
    assert d.sent == [] and d.reports == []


def test_approve_correct_code_arms_sends_once_and_reports(ctx):
    run, paths, lines, _ = ctx
    d = FakeDeps([item()], typed=" " + real_fp().lower() + " ")
    assert main(["approve"], paths=paths, env=ENV, out=lines.append, deps=d) == 0
    assert len(d.sent) == 1 and d.reports == [("A1", "sent")]
    import json, pathlib
    armed = json.loads(pathlib.Path(paths["trust_path"]).with_name("breakglass.json").read_text())
    assert len(armed) == 1
    assert any("Body" in ln for ln in lines)


def test_approve_pi_down_and_nothing_pending_and_many(ctx):
    run, paths, lines, _ = ctx
    assert main(["approve"], paths=paths, env=ENV, out=lines.append, deps=FakeDeps([], down=True)) == 2
    assert main(["approve"], paths=paths, env=ENV, out=lines.append, deps=FakeDeps([])) == 0
    d = FakeDeps([item("A1"), item("A2")])
    assert main(["approve"], paths=paths, env=ENV, out=lines.append, deps=d) == 0 and d.sent == []
    assert main(["approve", "A2"], paths=paths, env=ENV, out=lines.append, deps=FakeDeps([item("A1"), item("A2")], typed=real_fp("A2").lower())) == 0


def test_approve_bridge_failure_reports_failed(ctx):
    run, paths, lines, _ = ctx
    d = FakeDeps([item()], typed=real_fp(), fail=RuntimeError("x"))
    assert main(["approve"], paths=paths, env=ENV, out=lines.append, deps=d) == 1
    assert d.reports == [("A1", "failed")]
    d2 = FakeDeps([item()], typed=real_fp(), result={"status": "rejected", "reason": "expired"})
    assert main(["approve"], paths=paths, env=ENV, out=lines.append, deps=d2) == 1 and d2.reports == []
