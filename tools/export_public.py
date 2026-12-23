"""Build the public repo tree from the private one. Allowlist only; fail-closed PII scan; history is appended to.
Usage: python tools/export_public.py OUT_DIR [--commit] [--message MSG] [--fresh]
--fresh discards history and starts over (needs a force push).
The private repo is never modified. `personal/` (settings, your guide, markers, one-off tools) is never copied."""
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pii_scan import load_markers, scan_tree  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = ["mac", "pi", "shared", "tools"]  # directories copied as-is (minus skipped names)
SKIP = {".venv", "__pycache__", ".pytest_cache", "build", ".DS_Store", "node_modules", ".git", ".superpowers"}
SKIP_FILES = {"mac/app/build"}  # directory prefixes to skip
ROOT_FILES_FROM_PUBLIC = True  # everything under public/ is copied to the repo root


def _copy_tree(src: Path, dst: Path):
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in SKIP for part in rel.parts) or any(str(src.name + "/" + str(rel)).startswith(s) for s in SKIP_FILES):
            continue
        if p.is_dir():
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)


def build(out: Path):
    if out.exists():
        for child in out.iterdir():
            if child.name == ".git":
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    out.mkdir(parents=True, exist_ok=True)
    for d in INCLUDE:
        if (ROOT / d).exists():
            _copy_tree(ROOT / d, out / d)
    if (ROOT / "public").exists() and ROOT_FILES_FROM_PUBLIC:
        _copy_tree(ROOT / "public", out)
    example = ROOT / "pi/gateway/src/cider_gateway/reminders_system.example.md"
    (out / "skills/apple-reminders-system").mkdir(parents=True, exist_ok=True)
    subprocess.run(["bash", str(ROOT / "tools/sync_skill.sh"), str(example), str(out / "skills/apple-reminders-system/SKILL.md")],
                   check=True, capture_output=True)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    out = Path(argv[1]).expanduser()
    build(out)
    markers = load_markers(ROOT / "personal" / "pii_markers.txt")
    if not markers:
        print("refusing: personal/pii_markers.txt is missing or empty (the scan would prove nothing)")
        return 2
    findings = scan_tree(out, markers)
    for f in findings:
        print(f"{f['file']}:{f['line']}  [{f['category']}]")
    if findings:
        print(f"{len(findings)} finding(s): NOT committing. Fix the source and re-run.")
        return 1
    print(f"clean: {sum(1 for _ in out.rglob('*') if _.is_file() and '.git' not in _.parts)} files exported, 0 findings")
    if "--commit" in argv:
        owner = "an20olives"  # GitHub login; commits use the no-reply address so no personal email is published
        email = f"{owner}@users.noreply.github.com"
        ident = ["-c", f"user.name={owner}", "-c", f"user.email={email}"]
        msg = "Update"
        if "--message" in argv:
            msg = argv[argv.index("--message") + 1]
        fresh = "--fresh" in argv or not (out / ".git").exists()
        if fresh:
            shutil.rmtree(out / ".git", ignore_errors=True)
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=out, check=True)
            msg = "Initial public release"
        subprocess.run(["git", "config", "user.name", owner], cwd=out, check=True)
        subprocess.run(["git", "config", "user.email", email], cwd=out, check=True)
        subprocess.run(["git", "add", "-A"], cwd=out, check=True)
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=out).returncode == 0 and not fresh:
            print("no changes to commit")
            return 0
        subprocess.run(["git", *ident, "commit", "-q", "-m", msg], cwd=out, check=True)
        print("committed (" + ("fresh history" if fresh else "added on top of existing history") + ", no-reply identity)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
