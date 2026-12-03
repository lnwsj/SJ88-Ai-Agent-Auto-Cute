"""Exercise the precise staged tree without copying the user's uncommitted media engine changes."""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[2]
SKILL = ".agents/skills/sj88-chat-reels"
def run(args, cwd=ROOT):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True, encoding="utf8", errors="replace")
def git(*args):
    return run(["git", *args]).stdout.strip()
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

tree = git("write-tree")
names = git("diff", "--cached", "--name-only").splitlines()
allowed = {"AGENTS.md", ".agents/skills/sj88-auto-cute/SKILL.md", "docs/CHAT_REELS_LUNA.html", "tests/test_chat_reels_skill.py"}
if not names or any(name not in allowed and not name.startswith(SKILL + "/") for name in names):
    raise SystemExit("Unexpected staged file scope")
safe = re.compile(rb"AIza[A-Za-z0-9_-]{30,}|gh[pousr]_[A-Za-z0-9]{20,}|X-AI-Token:\s*[A-Za-z0-9_-]{15,}", re.I)
for name in names:
    if safe.search(subprocess.check_output(["git", "show", ":" + name], cwd=ROOT)):
        raise SystemExit("Secret signature in " + name)
print("Tree", tree, "scope", len(names), "staged files, secret scan clear", flush=True)
with tempfile.TemporaryDirectory() as scratch:
    folder = Path(scratch)
    snapshot = folder / "snapshot"
    archive = folder / "index.zip"
    git("-c", "core.autocrlf=false", "archive", "--format=zip", "--output", str(archive), tree, "AGENTS.md", ".agents/skills/sj88-auto-cute", SKILL, "docs", "README.md", "src", "presets", "scripts", "tests/test_chat_reels_skill.py", "requirements.txt")
    with zipfile.ZipFile(archive) as data:
        for file in data.infolist():
            if not file.filename.startswith("docs/reports/"):
                data.extract(file, snapshot)
    envtool = [sys.executable]
    checks = [
        envtool + ["-m", "unittest", "discover", "-s", "tests", "-p", "test_chat_reels_skill.py"],
        envtool + [str(Path.home() / ".codex/skills/.system/skill-creator/scripts/quick_validate.py"), SKILL],
        envtool + [SKILL + "/scripts/build_handbook.py"],
    ]
    before = hashlib.sha256(subprocess.check_output(["git", "show", tree + ":docs/CHAT_REELS_LUNA.html"], cwd=ROOT)).hexdigest()
    print("HTML byte hashes in the Git blob and extracted archive", before, digest(snapshot / "docs/CHAT_REELS_LUNA.html"), flush=True)
    for cmd in checks:
        step = subprocess.run(cmd, cwd=snapshot, capture_output=True, text=True, encoding="utf8", errors="replace")
        print(">", " ".join(map(str, cmd[1:])), "\n", (step.stdout + step.stderr).strip(), flush=True)
        if step.returncode:
            raise SystemExit(step.returncode)
    if digest(snapshot / "docs/CHAT_REELS_LUNA.html") != before:
        raise SystemExit("Regenerated HTML differs from staged bytes")
    print("Rebuilt HTML SHA256", before)
    for name in ("chat_batch", "voice_take", "delivery", "report"):
        run([sys.executable, SKILL + "/scripts/" + name + ".py", "--help"], cwd=snapshot)
    print("All four production CLI entry points import and display help on the staged tree.")
