import os

import pytest

from cider_bridge import files
from cider_bridge.files import FileError, FilesConfig


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "docs"; root.mkdir()
    outside = tmp_path / "secret"; outside.mkdir()
    (outside / "passwords.txt").write_text("hunter2")
    (root / "notes.md").write_text("# Plan\nBuy oat milk\n")
    (root / "sub").mkdir(); (root / "sub" / "todo.txt").write_text("call dentist")
    (root / ".hidden.txt").write_text("hidden")
    os.symlink(outside, root / "link")
    os.symlink(outside / "passwords.txt", root / "pw.txt")
    trashed = []
    return FilesConfig([root]), root, outside, trashed, lambda p: trashed.append(p) or p.unlink()


ESCAPES = ["{outside}/passwords.txt", "{root}/../secret/passwords.txt", "{root}/link/passwords.txt", "{root}/pw.txt",
           "{root}/.hidden.txt", "relative/path.txt", "/etc/hosts", ""]


@pytest.mark.parametrize("tpl", ESCAPES)
def test_every_op_refuses_paths_outside_or_hidden(env, tpl):
    cfg, root, outside, _, trash = env
    path = tpl.format(root=root, outside=outside)
    with pytest.raises(FileError):
        files.read(cfg, path)
    with pytest.raises(FileError):
        files.write(cfg, path, "x", overwrite=True, trasher=trash)
    with pytest.raises(FileError):
        files.delete(cfg, path, trasher=trash)
    with pytest.raises(FileError):
        files.move(cfg, path, str(root / "dst.txt"))
    with pytest.raises(FileError):
        files.move(cfg, str(root / "notes.md"), path)
    assert (outside / "passwords.txt").read_text() == "hunter2"


def test_symlink_write_target_refused(env):
    cfg, root, outside, _, trash = env
    with pytest.raises(FileError):
        files.write(cfg, str(root / "link" / "new.txt"), "x")
    assert not (outside / "new.txt").exists()


def test_read_text_caps_and_binary(env):
    cfg, root, *_ = env
    assert files.read(cfg, str(root / "notes.md"))["text"].startswith("# Plan")
    (root / "big.txt").write_text("a" * 300_000)
    r = files.read(cfg, str(root / "big.txt"))
    assert len(r["text"]) == 200_000 and r["truncated"]
    (root / "bin.txt").write_bytes(b"\x00\x01\x02")
    with pytest.raises(FileError, match="binary"):
        files.read(cfg, str(root / "bin.txt"))
    (root / "img.png").write_bytes(b"png")
    with pytest.raises(FileError, match="only text"):
        files.read(cfg, str(root / "img.png"))
    with pytest.raises(FileError, match="not found"):
        files.read(cfg, str(root / "nope.txt"))


def test_write_creates_refuses_overwrite_and_trashes_old_copy(env):
    cfg, root, _, trashed, trash = env
    p = str(root / "new" / "a.md")
    assert files.write(cfg, p, "hello", trasher=trash)["bytes"] == 5
    with pytest.raises(FileError, match="already exists"):
        files.write(cfg, p, "again", trasher=trash)
    files.write(cfg, p, "again", overwrite=True, trasher=trash)
    assert [t.name for t in trashed] == ["a.md"] and (root / "new" / "a.md").read_text() == "again"
    with pytest.raises(FileError, match="only text"):
        files.write(cfg, str(root / "x.exe"), "x")
    with pytest.raises(FileError, match="too large"):
        files.write(cfg, str(root / "huge.txt"), "a" * 1_000_001)


def test_move_and_delete(env):
    cfg, root, _, trashed, trash = env
    files.move(cfg, str(root / "notes.md"), str(root / "archive" / "notes.md"))
    assert (root / "archive" / "notes.md").exists() and not (root / "notes.md").exists()
    with pytest.raises(FileError, match="exists"):
        files.move(cfg, str(root / "sub" / "todo.txt"), str(root / "archive" / "notes.md"))
    with pytest.raises(FileError, match="only files"):
        files.move(cfg, str(root / "sub"), str(root / "sub2"))
    with pytest.raises(FileError, match="regular files"):
        files.delete(cfg, str(root / "sub"), trasher=trash)
    assert files.delete(cfg, str(root / "sub" / "todo.txt"), trasher=trash)["trashed"] and len(trashed) == 1


def test_search_finds_name_and_content_only_inside_roots(env):
    cfg, root, *_ = env
    by = {h["name"]: h for h in files.search(cfg, "oat")}
    assert by["notes.md"]["match"] == "content" and "oat milk" in by["notes.md"]["snippet"]
    assert [h["name"] for h in files.search(cfg, "todo")] == ["todo.txt"]
    assert files.search(cfg, "hunter2") == [] and files.search(cfg, "hidden") == []  # symlinked/hidden content never searched
    with pytest.raises(FileError):
        files.search(cfg, " ")


def test_config_file_overrides_roots(tmp_path):
    (tmp_path / "f.toml").write_text(f'roots = ["{tmp_path}/a"]\n')
    assert files.load_config(tmp_path / "f.toml").roots == [tmp_path / "a"]
    assert len(files.load_config(tmp_path / "none.toml").roots) == 2
