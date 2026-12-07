"""Generate six real Gemini TTS voices while recording sanitized API evidence."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'src'))

from sj88_autocute.config import ApiKeyRing
import sj88_autocute.google_tts_38 as tts

HERE = Path(__file__).resolve().parent
SCRIPTS = [
    'ไฟเส้นนี้สีสวยมาก เอาไปพันกิ่งไม้ตอนกลางคืนแล้วดูน่ารักขึ้นเลย ใครอยากเพิ่มสีสันให้มุมสวน ลองดูแบบนี้นะ',
    'ใครอยากแต่งสวน ลองเอาไฟหลายสีแบบนี้พันต้นไม้ พอเปิดตอนค่ำ แสงแต่ละสีก็ช่วยให้มุมนี้ดูสดใสขึ้นเลย',
    'ชอบความหลากสีของไฟเส้นนี้มาก เปิดตอนค่ำแล้วมุมต้นไม้ดูสดใสขึ้น ลองจัดตามกิ่งให้กระจายแบบนี้ก็น่ารักนะ',
    'ลองเอาไฟเส้นเล็ก ๆ ไปพันตามกิ่งไม้ พอเปิดตอนกลางคืนแล้ว แสงหลายสีก็ช่วยให้มุมสวนดูน่ามองขึ้นเลย',
    'ไฟหลายสีแบบนี้ เอามาตกแต่งต้นไม้ตอนค่ำแล้วดูเพลินมาก ใครชอบมุมสวนมีสีสัน ลองจัดไฟตามกิ่งแบบนี้ได้เลย',
    'ดูไฟหลายสีใกล้ ๆ สิ พอเอาไปพันต้นไม้แล้วเปิดตอนกลางคืน บรรยากาศก็ดูสนุกขึ้น มุมนี้มีสีสันขึ้นเยอะเลย',
]

def dump(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def redact_payload(value: object, ring: ApiKeyRing) -> object:
    if isinstance(value, dict):
        clean = {}
        for k, v in value.items():
            if k.lower() in {'data', 'inline_data', 'inlineData'} and isinstance(v, str) and len(v) > 128:
                try:
                    raw = base64.b64decode(v, validate=True)
                    clean[k] = {'omitted': 'audio binary', 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                except ValueError:
                    clean[k] = {'omitted': 'large payload', 'characters': len(v)}
            else:
                clean[k] = redact_payload(v, ring)
        return clean
    if isinstance(value, list):
        return [redact_payload(v, ring) for v in value]
    if isinstance(value, str):
        return ring.redact(value)
    return value

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--clip', type=int, choices=range(1, 7), action='append')
    ap.add_argument('--take', default='final', help='A separate take preserves earlier API evidence and audio')
    args = ap.parse_args()
    ring = ApiKeyRing()
    if not len(ring):
        raise RuntimeError('No Google keys in local .env')
    real_client = tts.httpx.Client
    failures = []
    for index in (args.clip or range(1, 7)):
        script = SCRIPTS[index - 1]
        case_id = f'clip_{index:02d}'
        case_dir = HERE / 'api' / args.take / case_id
        started = time.perf_counter()
        attempts = []

        class EvidenceClient:
            def __init__(self, **kwargs):
                self.client = real_client(**kwargs)
            def __enter__(self):
                self.client.__enter__()
                return self
            def __exit__(self, *args):
                return self.client.__exit__(*args)
            def post(self, url, *, headers, json):
                request_id = str(uuid.uuid4())
                attempt = len(attempts) + 1
                request = {'request_id': request_id, 'method': 'POST', 'url': url,
                           'headers': {'x-goog-api-key': '[REDACTED]'},
                           'body': json, 'script_sha256': hashlib.sha256(script.encode()).hexdigest()}
                dump(case_dir / f'attempt_{attempt:02d}_request.json', request)
                now = time.perf_counter()
                try:
                    response = self.client.post(url, headers=headers, json=json)
                except Exception as exc:
                    record = {'request_id': request_id, 'error': ring.redact(str(exc)),
                              'duration_seconds': round(time.perf_counter() - now, 3)}
                    attempts.append(record)
                    dump(case_dir / f'attempt_{attempt:02d}_response.json', record)
                    raise
                try:
                    response_body = redact_payload(response.json(), ring)
                except ValueError:
                    response_body = ring.redact(response.text[:3000])
                record = {'request_id': request_id, 'http_status': response.status_code,
                          'duration_seconds': round(time.perf_counter() - now, 3), 'body': response_body}
                attempts.append(record)
                dump(case_dir / f'attempt_{attempt:02d}_response.json', record)
                return response

        tts.httpx.Client = EvidenceClient
        try:
            _, receipt = tts.synthesize_tts_38(script, voice='Kore', tone_profile='tiktok',
                         model='gemini-3.8-flash-tts', key_ring=ring,
                         output_wav=HERE / 'audio' / args.take / f'{case_id}.wav')
            receipt['request_id'] = attempts[-1]['request_id']
            receipt['script'] = script
            dump(case_dir / 'receipt.json', receipt)
            print(f'{case_id}: HTTP {receipt["http"]}, voice={receipt["voice"]}, duration={receipt["duration_seconds"]}s', flush=True)
        except Exception as exc:
            failures.append(case_id)
            dump(case_dir / 'failure.json', {'error': ring.redact(str(exc))})
            print(f'{case_id}: FAILED {ring.redact(str(exc))}', flush=True)
        finally:
            tts.httpx.Client = real_client
            dump(case_dir / 'request.json', {'case_id': case_id, 'attempts': len(attempts),
                 'request_files': [f'attempt_{i:02d}_request.json' for i in range(1, len(attempts) + 1)]})
            dump(case_dir / 'response.json', {'case_id': case_id, 'attempts': attempts})
            dump(case_dir / 'timing.json', {'case_id': case_id, 'total_seconds': round(time.perf_counter() - started, 3),
                 'attempts': [{'request_id': x['request_id'], 'duration_seconds': x['duration_seconds']} for x in attempts]})
    return 1 if failures else 0

if __name__ == '__main__':
    raise SystemExit(main())
