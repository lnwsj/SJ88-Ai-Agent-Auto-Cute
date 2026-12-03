"""Configuration, .env loading, API key pool rotation, and local tool/font discovery."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import threading

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILES = (REPO_ROOT / ".env", Path.cwd() / ".env")

DEFAULT_VISION_MODEL = "gemini-3.8-flash"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".m4v", ".webm", ".mkv"})


def load_env_files(extra_path: Path | None = None) -> None:
    """Load key=value pairs from .env without overriding already-exported env vars."""
    candidates = [extra_path] if extra_path else []
    candidates.extend(ENV_FILES)
    seen: set[Path] = set()
    for path in candidates:
        if not path:
            continue
        resolved = path.resolve()
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)
        for raw in resolved.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def parse_api_keys(raw: str | None = None) -> list[str]:
    """Return deduplicated Google API keys from CLI override, env vars, or .env."""
    load_env_files()
    sources: list[str] = []
    if raw:
        sources.append(raw)
    for env_name in (
        "GOOGLE_TTS_API_KEYS",
        "GEMINI_API_KEYS",
        "VOICE8_VIP_TTS_API_KEY",
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY",
    ):
        val = os.environ.get(env_name, "").strip()
        if val:
            sources.append(val)
    keys: list[str] = []
    for chunk in sources:
        for piece in chunk.replace("\n", ",").replace(";", ",").split(","):
            key = piece.strip()
            if key and not key.startswith("AIzaSy_YOUR_") and key not in keys:
                keys.append(key)
    return keys


class ApiKeyRing:
    """Thread-safe round-robin API key rotator with secret redaction."""

    def __init__(self, keys: list[str] | None = None):
        self._keys = list(keys) if keys is not None else parse_api_keys()
        self._cursor = 0
        self._lock = threading.Lock()

    @property
    def keys(self) -> list[str]:
        return list(self._keys)

    def __len__(self) -> int:
        return len(self._keys)

    def ordered_attempts(self) -> list[tuple[int, str]]:
        """Return (key_index, key) starting from current cursor, advancing cursor for load balance."""
        if not self._keys:
            raise RuntimeError(
                "ไม่พบ Google API key — ตั้งค่า GOOGLE_TTS_API_KEYS ในไฟล์ .env "
                "หรือส่งผ่าน --api-keys"
            )
        with self._lock:
            n = len(self._keys)
            start = self._cursor % n
            self._cursor = (start + 1) % n
            return [((start + i) % n, self._keys[(start + i) % n]) for i in range(n)]

    def redact(self, text: object) -> str:
        s = str(text)
        for key in self._keys:
            if key:
                s = s.replace(key, "[REDACTED]")
        return s[:400]


def find_tool(name: str) -> str:
    if os.name == "nt" and name in ("ffmpeg", "ffprobe"):
        bundled = REPO_ROOT / "runtime" / "ffmpeg" / (name + ".exe")
        if bundled.is_file():
            return str(bundled)
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        for candidate in local_app.glob(f"AutoPicToVDO/ffmpeg/*/bin/{name}.exe"):
            if candidate.is_file():
                return str(candidate)
    raise RuntimeError(f"ไม่พบเครื่องมือ {name} ใน PATH")


def detect_thai_font(preferred: str = "") -> tuple[str, Path, Path | None]:
    """Detect best available Thai font -> (family_name, fonts_dir, bold_ttf_path)."""
    load_env_files()
    wanted = (preferred or os.environ.get("AUTOCUTE_FONT") or "").strip()
    bundled = REPO_ROOT / "runtime" / "fonts" / "BaiJamjuree-Bold.ttf"
    if bundled.is_file() and wanted.casefold() in ("", "bai jamjuree"):
        return "Bai Jamjuree", bundled.parent, bundled

    if os.name == "nt":
        user_fonts = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        catalog = [
            ("Bai Jamjuree", user_fonts, "BaiJamjuree-Bold.ttf"),
            ("Noto Sans Thai", user_fonts, "NotoSansThai-Bold.ttf"),
            ("Noto Sans Thai", win_fonts, "NotoSansThai-Bold.ttf"),
            ("Leelawadee UI", win_fonts, "LeelaUIb.ttf"),
            ("Tahoma", win_fonts, "tahomabd.ttf"),
            ("Arial", win_fonts, "arialbd.ttf"),
        ]
        if wanted:
            for family, directory, filename in catalog:
                if family.casefold() == wanted.casefold() and (directory / filename).is_file():
                    return family, directory, directory / filename
            # Check direct match in user/system fonts even if not in catalog
            if user_fonts.is_dir():
                for ttf in user_fonts.glob("*.ttf"):
                    if wanted.replace(" ", "").casefold() in ttf.stem.replace(" ", "").casefold():
                        return wanted, user_fonts, ttf
            return wanted, win_fonts, win_fonts / "LeelaUIb.ttf"
        for family, directory, filename in catalog:
            if (directory / filename).is_file():
                return family, directory, directory / filename
        return "Leelawadee UI", win_fonts, (win_fonts / "LeelaUIb.ttf" if (win_fonts / "LeelaUIb.ttf").is_file() else None)

    linux_fonts = Path("/usr/share/fonts")
    family = wanted or "Noto Sans Thai"
    return family, linux_fonts, None


def vision_model() -> str:
    load_env_files()
    return (os.environ.get("GEMINI_VISION_MODEL") or DEFAULT_VISION_MODEL).strip()


def tts_model() -> str:
    load_env_files()
    return (os.environ.get("GEMINI_TTS_MODEL") or DEFAULT_TTS_MODEL).strip()
