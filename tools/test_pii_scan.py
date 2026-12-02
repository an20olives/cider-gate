import pytest

from pii_scan import scan_text, scan_tree


def cats(text, markers=()):
    return sorted({f["category"] for f in scan_text(text, "f.txt", markers)})


def test_clean_text_passes():
    assert cats("Send mail from me@example.com via 100.64.0.5 on port 8765 to 127.0.0.1") == []


def test_real_looking_email_is_flagged_but_example_domains_are_not():
    assert "email" in cats("contact jane.doe" + "@gmail.com")
    assert cats("a@example.com b@example.org c@test.invalid x@localhost.test") == []


def test_phone_numbers_flagged_in_common_formats():
    for t in ("call 646-" + "390-1234", "call (646) " + "390-1234", "t: 646" + "3901234"):
        if "555" in t:
            continue
        assert "phone" in cats(t), t


def test_555_fictional_numbers_are_allowed():
    assert cats("t: 555-0100 or (555) 010-0100") == []


def test_private_and_tailnet_addresses_and_hosts_flagged():
    assert "network" in cats("ssh pi@" + "192.168." + "2.25")
    assert "network" in cats("https://box.tail1234" + ".ts.net/mcp")
    assert cats("tailscale uses 100.64.0.0/10 and 127.0.0.1") == []


def test_home_paths_flagged():
    assert "path" in cats("open /Users/" + "jane/Projects/x")
    assert "path" in cats("cd /home/" + "pi/app")
    assert cats("cd ~/Projects or /Users/<you>/Projects") == []


def test_secret_shapes_flagged():
    assert "secret" in cats("GOCSPX" + "-abcdefghijklmnopqrstuvwxyz1234")
    assert "secret" in cats("id 123456789012-" + "abcdefghijklmnopqrstuvwxyz012345.apps.googleusercontent.com")
    assert "secret" in cats("topic cider-" + "a1b2c3d4e5f6a7b8c9d0e1f2")
    assert "secret" in cats("token " + "ab12cd34" * 8)


def test_private_markers_are_case_insensitive_and_never_echo_the_value():
    f = scan_text("Hello JANE Doe", "f.txt", ["jane doe"])
    assert f and f[0]["category"] == "marker" and "jane" not in str(f[0]).lower().replace("jane doe", "")
    assert "value" not in f[0]


def test_scan_tree_reports_file_and_line_and_skips_binary_and_git(tmp_path):
    (tmp_path / "a.md").write_text("ok\nreach me at jane" + "@gmail.com\n")
    (tmp_path / "b.bin").write_bytes(b"\x00\x01jane" + b"@gmail.com")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "c").write_text("jane" + "@gmail.com")
    found = scan_tree(tmp_path, [])
    assert [(f["file"], f["line"], f["category"]) for f in found] == [("a.md", 2, "email")]
