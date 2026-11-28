"""Check the Google API key slots in `.env` for TTS 3.8 — without ever printing a key.

usage:
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py              # list slots only (0 API)
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py --ping       # 1 short TTS request PER KEY
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py --ping --voice Puck --text "ลองเสียงครับ"

The Gemini API keys of this project are used for voice generation ONLY (`gemini-3.8-flash-tts`).
Free Tier allowance measured on 2026-11-27: 10 TTS requests per day per key (HTTP 429 "limit: 10 requests
per day on Free Tier"). `--ping` spends one of them on every key, so use it once before a batch, not per clip.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tts_only_asr import probe_tts_keys  # noqa: E402
from tts_only_common import use_utf8_console  # noqa: E402


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="List / ping the TTS 3.8 key slots of .env (keys are never printed).")
    parser.add_argument("--ping", action="store_true", help="send one short TTS request per key (uses daily quota)")
    parser.add_argument("--voice", default="Zephyr", help="voice used for the ping")
    parser.add_argument("--text", default="ลองเสียง หนึ่ง สอง สาม", help="short Thai text for the ping")
    args = parser.parse_args()

    from sj88_autocute.config import ApiKeyRing, load_env_files

    load_env_files()
    count = len(ApiKeyRing().keys)
    print(f"key slots in .env: {count}")
    if not args.ping:
        print("slots listed only (0 API). Use --ping to test each key with one short TTS request.")
        return 0
    results = probe_tts_keys(args.text, args.voice)
    for item in results:
        if item["ok"]:
            print(f"slot#{item['slot']}: OK http={item['http']} audio={item['duration_seconds']}s ({item['seconds']}s)")
        else:
            print(f"slot#{item['slot']}: FAILED {item['error']} ({item['seconds']}s)")
    usable = sum(1 for item in results if item["ok"])
    print(f"usable slots: {usable}/{len(results)}")
    return 0 if usable else 1


if __name__ == "__main__":
    raise SystemExit(main())
