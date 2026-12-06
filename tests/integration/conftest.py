"""Shared fixtures for SJ88 AutoCute integration tests (ffmpeg / TTS / MCP)."""
from __future__ import annotations

import base64
import io
import subprocess
import sys
import wave
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.config import find_tool  # noqa: E402


@pytest.fixture(scope="session")
def ffmpeg_bin() -> str:
    return find_tool("ffmpeg")


def make_silent_wav_bytes(duration_sec: float = 0.8, sample_rate: int = 24000) -> bytes:
    """Build a valid 24 kHz mono 16-bit PCM WAV (required by Gemini TTS verifier)."""
    n_frames = max(1, int(sample_rate * duration_sec))
    pcm = b"\x00\x00" * n_frames
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def make_tts_interactions_payload(wav_bytes: bytes | None = None) -> dict:
    audio = wav_bytes if wav_bytes is not None else make_silent_wav_bytes()
    return {
        "status": "completed",
        "steps": [
            {
                "type": "model_output",
                "content": [
                    {
                        "type": "audio",
                        "mime_type": "audio/wav",
                        "data": base64.b64encode(audio).decode("ascii"),
                    }
                ],
            }
        ],
    }


def make_color_video(path: Path, *, duration: float = 2.0, size: str = "320x560", ffmpeg: str | None = None) -> Path:
    """Create a tiny H.264 test clip via lavfi (no external media required)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    bin_path = ffmpeg or find_tool("ffmpeg")
    cmd = [
        bin_path, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=orange:s={size}:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
        "-c:a", "aac", "-shortest",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
    if res.returncode != 0 or not path.is_file() or path.stat().st_size <= 0:
        err = (res.stderr or b"").decode("utf-8", "replace")[-800:]
        raise RuntimeError(f"failed to create fixture video: {err}")
    return path


class FakeHttpxResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = "", headers: dict | None = None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text or ("" if payload is None else str(payload))
        self.headers = headers or {}
        self.is_success = 200 <= status_code < 300

    def json(self):
        return self._payload


class FakeHttpxClient:
    """Minimal httpx.Client stand-in that returns a scripted list of FakeHttpxResponse."""

    def __init__(self, responses: list[FakeHttpxResponse], *, record: list | None = None):
        self._responses = list(responses)
        self._record = record if record is not None else []
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, headers=None, json=None):
        self.calls += 1
        self._record.append({"url": url, "headers": dict(headers or {}), "json": json})
        if not self._responses:
            raise RuntimeError("FakeHttpxClient exhausted scripted responses")
        return self._responses.pop(0)
