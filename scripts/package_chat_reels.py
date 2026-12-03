"""Build the Windows x64 chat Reels workspace from explicit project and redistributable runtime files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "sj88-chat-reels/"
MANIFEST = "BUNDLE-MANIFEST.json"
SECRET = re.compile(rb"AIza[0-9A-Za-z_-]{35}|(?:X-AI-Token:\s*|sk-proj-)[A-Za-z0-9_-]{20,}", re.I)
TEXT = {".txt", ".py", ".md", ".ps1", ".yaml", ".json", ".ini", ".html", ".example"}
RAW = {".whl", ".exe", ".mp4", ".safetensors", ".jpg", ".ckpt", ".best", ".png"}


def fingerprint(file):
    with file.open("rb") as f:
        return {"bytes": file.stat().st_size, "sha256": hashlib.file_digest(f, "sha256").hexdigest()}


def source_files(args):
    dist = ROOT / "distribution/chat-reels"
    files = {}

    def put(name, source):
        name = Path(name).as_posix()
        if name in files or not source.is_file():
            raise ValueError(f"Missing file or duplicate archive path: {name}")
        files[name] = source

    def tree(source, dest):
        for p in sorted(source.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix not in {".pyc", ".pyo"}:
                put(Path(dest) / p.relative_to(source), p)

    for folder in ("src", "presets", ".agents/skills/sj88-chat-reels", ".agents/skills/sj88-auto-cute", "docs/assets"):
        tree(ROOT / folder, folder)
    for name in ("README.md", ".gitignore", ".env.example", "requirements.txt"):
        put(name, ROOT / name)
    for name in ("autocute.py", "mcp_server.py", "try_chat_reels.py", "package_chat_reels.py"):
        put("scripts/" + name, ROOT / "scripts" / name)
    for p in sorted((ROOT / "docs").glob("*")):
        if p.suffix.lower() in {".md", ".html"}:
            put("docs/" + p.name, p)
    for p in sorted((ROOT / "tests").glob("test_*.py")):
        if not p.name.startswith(("test_app2_", "test_webapp")):
            put("tests/" + p.name, p)
    for name in ("setup.ps1", "AGENTS.md", "check_bundle.py", "requirements-win311.txt"):
        put(name, dist / name)
    tree(dist / "licenses", "licenses")
    tree(dist / "example", "example")
    # FFmpeg is the actual static Windows build, with the upstream GPL and exact source pointer.
    for name in ("ffmpeg", "ffprobe"):
        put("runtime/ffmpeg/" + name + ".exe", args.ffmpeg_dir / "bin" / (name + ".exe"))
    for name in ("README.txt", "LICENSE"):
        put("runtime/ffmpeg/" + name, args.ffmpeg_dir / name)
    for name in ("Regular", "Medium", "SemiBold", "Bold", "Italic", "BoldItalic"):
        font = "BaiJamjuree-" + name + ".ttf"
        put("runtime/fonts/" + font, args.font_dir / font)
    for name in ("README.md", "config.json", "generation_config.json", "preprocessor_config.json", "model.safetensors",
                 "merges.txt", "added_tokens.json", "normalizer.json", "tokenizer.json", "tokenizer_config.json",
                 "special_tokens_map.json", "vocab.json"):
        put("runtime/whisper-large-v3-turbo/" + name, args.whisper_dir / name)
    put("runtime/installers/python-3.11.9-amd64.exe", args.downloads / "installers/python-3.11.9-amd64.exe")
    wheels = sorted((args.downloads / "wheels").glob("*.whl"))
    if not all(any(p.name.lower().startswith(prefix + "-") for p in wheels) for prefix in
               ("torch", "transformers", "deepfilternet", "deepfilterlib", "playwright", "opencv_python_headless")):
        raise ValueError("The offline wheel set is incomplete.")
    for p in wheels:
        put("runtime/wheels/" + p.name, p)
    return files


def build(files, output):
    inventory = {}
    for name, path in sorted(files.items()):
        if (any(p in (".git", ".venv", "__pycache__") or p.startswith(".env") and p != ".env.example"
                for p in Path(name).parts) or name.casefold() in {k.casefold() for k in inventory}):
            raise ValueError(f"Invalid distribution path: {name}")
        if path.suffix.lower() in TEXT and SECRET.search(path.read_bytes()):
            raise ValueError(f"Possible credential in {name}. Build stopped.")
        inventory[name] = fingerprint(path)
    manifest = json.dumps({"format": 1, "skill": "sj88-chat-reels", "platform": "Windows x64 / Python 3.11",
                           "files": inventory}, ensure_ascii=False, sort_keys=True, indent=2).encode("utf8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        zipped = Path(temp) / output.name
        with zipfile.ZipFile(zipped, "w", allowZip64=True) as z:
            for name, path in sorted(files.items()):
                info = zipfile.ZipInfo(PREFIX + name, (2026, 12, 2, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED if path.suffix.lower() in RAW else zipfile.ZIP_DEFLATED
                info.file_size = inventory[name]["bytes"]
                with path.open("rb") as src, z.open(info, "w") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)
            z.writestr(zipfile.ZipInfo(PREFIX + MANIFEST, (2026, 12, 2, 0, 0, 0)), manifest)
        with zipfile.ZipFile(zipped) as z:
            bad = z.testzip()
            if bad or len(z.infolist()) != len(files) + 1:
                raise ValueError(f"Archive integrity check failed: {bad}")
        os.replace(zipped, output)
    print(json.dumps({"zip": str(output), "entries": len(files) + 1, **fingerprint(output)}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--from-kit", type=Path, help="Repackage only manifest-listed files of an existing extracted kit.")
    parser.add_argument("--downloads", type=Path)
    parser.add_argument("--ffmpeg-dir", type=Path)
    parser.add_argument("--font-dir", type=Path)
    parser.add_argument("--whisper-dir", type=Path)
    a = parser.parse_args()
    if a.from_kit:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        # Resolve the checker from the workspace containing this script, not a user-specified path.
        checker_file = ROOT / "check_bundle.py"
        if not checker_file.exists():
            sys.path.insert(0, str(ROOT / "distribution/chat-reels"))
        from check_bundle import verify
        verify(a.from_kit)
        known = json.loads((a.from_kit / MANIFEST).read_text(encoding="utf8"))["files"]
        paths = {name: a.from_kit / name for name in known}
    else:
        if not all((a.downloads, a.ffmpeg_dir, a.font_dir, a.whisper_dir)):
            parser.error("Supply the downloads, FFmpeg, fonts and Whisper snapshot directories.")
        paths = source_files(a)
    build(paths, a.out.resolve())
