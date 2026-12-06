"""Configuration, .env loading, API key pool rotation, and local tool/font discovery."""
from __future__ import annotations

from email.utils import parsedate_to_datetime
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILES = (REPO_ROOT / ".env", Path.cwd() / ".env")

DEFAULT_VISION_MODEL = "gemini-3.8-flash"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".m4v", ".webm", ".mkv"})

# Default cool-downs when the upstream omits Retry-After.
DEFAULT_RATE_LIMIT_COOLDOWN_SEC = 25.0
DEFAULT_UNAVAILABLE_COOLDOWN_SEC = 8.0
MAX_KEY_COOLDOWN_SEC = 180.0


def parse_retry_after(value: str | None) -> float | None:
    """Parse an HTTP ``Retry-After`` header into seconds-from-now (clamped later by callers)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return float(text)
    try:
        dt = parsedate_to_datetime(text)
        return max(0.0, dt.timestamp() - time.time())
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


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
    """Thread-safe API key rotator with sticky success, per-key cooldown, and secret redaction."""

    def __init__(self, keys: list[str] | None = None):
        self._keys = list(keys) if keys is not None else parse_api_keys()
        self._cursor = 0
        self._lock = threading.Lock()
        self._cooldown_until: dict[int, float] = {}
        self._dead: set[int] = set()
        self._preferred: int | None = None

    @property
    def keys(self) -> list[str]:
        return list(self._keys)

    def __len__(self) -> int:
        return len(self._keys)

    def is_available(self, slot: int, *, now: float | None = None) -> bool:
        """True when the slot exists, is not invalid, and is past any cooldown."""
        with self._lock:
            return self._is_available_unlocked(int(slot), now=time.monotonic() if now is None else now)

    def _is_available_unlocked(self, slot: int, *, now: float) -> bool:
        if slot < 0 or slot >= len(self._keys):
            return False
        if slot in self._dead:
            return False
        return self._cooldown_until.get(slot, 0.0) <= now

    def seconds_until_available(self, slot: int) -> float:
        with self._lock:
            if slot in self._dead or slot < 0 or slot >= len(self._keys):
                return float("inf")
            return max(0.0, self._cooldown_until.get(slot, 0.0) - time.monotonic())

    def mark_success(self, slot: int) -> None:
        """Remember a healthy key and clear any transient cooldown on that slot."""
        slot = int(slot)
        with self._lock:
            if 0 <= slot < len(self._keys):
                self._preferred = slot
                self._cooldown_until.pop(slot, None)
                self._dead.discard(slot)

    def mark_invalid(self, slot: int) -> None:
        """Permanently skip a key for this process (401/404 / hard auth failures)."""
        slot = int(slot)
        with self._lock:
            if 0 <= slot < len(self._keys):
                self._dead.add(slot)
                self._cooldown_until.pop(slot, None)
                if self._preferred == slot:
                    self._preferred = None

    def mark_rate_limited(
        self,
        slot: int,
        *,
        retry_after: float | None = None,
        response: Any | None = None,
        default_seconds: float = DEFAULT_RATE_LIMIT_COOLDOWN_SEC,
    ) -> float:
        """Cool a key down after HTTP 429 (honours Retry-After when present). Returns wait seconds."""
        header_val = None
        if response is not None:
            try:
                header_val = response.headers.get("Retry-After")
            except Exception:
                header_val = None
        parsed = retry_after if retry_after is not None else parse_retry_after(header_val)
        wait = float(default_seconds if parsed is None else parsed)
        return self._set_cooldown(slot, wait)

    def mark_unavailable(
        self,
        slot: int,
        *,
        seconds: float = DEFAULT_UNAVAILABLE_COOLDOWN_SEC,
    ) -> float:
        """Short cooldown for 503 / transient network blips on a single key."""
        return self._set_cooldown(slot, float(seconds))

    def _set_cooldown(self, slot: int, seconds: float) -> float:
        slot = int(slot)
        wait = max(0.05, min(float(seconds), MAX_KEY_COOLDOWN_SEC))
        with self._lock:
            if 0 <= slot < len(self._keys) and slot not in self._dead:
                until = time.monotonic() + wait
                prev = self._cooldown_until.get(slot, 0.0)
                self._cooldown_until[slot] = max(prev, until)
        return wait

    def ordered_attempts(self, *, max_wait: float = 0.0) -> list[tuple[int, str]]:
        """Return usable ``(key_index, key)`` with sticky preferred key first.

        Keys marked invalid or still cooling are skipped. When nothing is ready and
        ``max_wait > 0``, sleep until the soonest cooldown expires (capped by max_wait).
        """
        if not self._keys:
            raise RuntimeError(
                "ไม่พบ Google API key — ตั้งค่า GOOGLE_TTS_API_KEYS ในไฟล์ .env "
                "หรือส่งผ่าน --api-keys"
            )

        deadline = time.monotonic() + max(0.0, float(max_wait))
        while True:
            with self._lock:
                now = time.monotonic()
                n = len(self._keys)
                ready = [i for i in range(n) if self._is_available_unlocked(i, now=now)]
                if ready:
                    order = self._order_ready_unlocked(ready, n)
                    # Advance cursor from the first non-preferred key for load balance next time.
                    pivot = order[0]
                    self._cursor = (pivot + 1) % n
                    return [(i, self._keys[i]) for i in order]

                cooling: list[tuple[float, int]] = []
                for i in range(n):
                    if i in self._dead:
                        continue
                    cooling.append((max(0.0, self._cooldown_until.get(i, 0.0) - now), i))

            if not cooling:
                raise RuntimeError(
                    "ทุก Google API key ถูกทำเครื่องหมายว่าใช้ไม่ได้ (401/404) — ตรวจคีย์ใน .env"
                )

            sleep_for = min(cooling)[0]
            remaining = deadline - time.monotonic()
            if remaining <= 0 or sleep_for > remaining:
                raise RuntimeError(
                    f"ทุก Google API key ติด cooldown (เร็วสุดอีก {sleep_for:.1f}s) — ลองใหม่ภายหลัง"
                )
            time.sleep(min(sleep_for + 0.05, remaining, 5.0))

    def _order_ready_unlocked(self, ready: list[int], n: int) -> list[int]:
        ready_set = set(ready)
        order: list[int] = []
        if self._preferred is not None and self._preferred in ready_set:
            order.append(self._preferred)
        start = self._cursor % n
        for i in range(n):
            slot = (start + i) % n
            if slot in ready_set and slot not in order:
                order.append(slot)
        return order

    def redact(self, text: object) -> str:
        s = str(text)
        for key in self._keys:
            if key:
                s = s.replace(key, "[REDACTED]")
        return s[:400]


def find_tool(name: str) -> str:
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
