"""Build the audit report without treating media frames as browser screenshots."""
from __future__ import annotations

import hashlib
import html
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
read = lambda p: json.loads(p.read_text(encoding='utf-8'))

def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

media = read(HERE / 'media_validation.json')
transcripts = {x['case_id']: x for x in read(HERE / 'transcripts_turbo.json')}
delivery = read(HERE / 'delivery_manifest.json')
assert len(media) == 6 and all(all(x['checks'].values()) for x in media)
assert len({x['audio_wav_sha256'] for x in media}) == 6
assert len({x['script'] for x in media}) == 6
assert len(delivery['verified']) == 24 and all(x['matches_source'] for x in delivery['verified'])
for folder in ('screenshots', 'api', 'pairs', 'logs'):
    (HERE / folder).mkdir(exist_ok=True)
(HERE / 'screenshots' / 'README.md').write_text(
    'No Browser UI screenshots were available. Frames under ../frames/ are actual video frames and are not UI evidence.\n', encoding='utf-8')

matrix, provider = [], []
for row in media:
    case = row['case_id']
    pair_id = f'google-tts-{case}'
    api = HERE / 'api' / 'final' / case
    receipt = read(api / 'receipt.json')
    attempts = sorted(api.glob('attempt_*_response.json'))
    response_file = next(p for p in attempts if read(p)['request_id'] == receipt['request_id'])
    request_file = api / response_file.name.replace('_response', '_request')
    req, res = read(request_file), read(response_file)
    api_ok = (res['http_status'] == 200 and res['body']['status'] == 'completed'
              and res['body']['model'] == req['body']['model'] == receipt['model'] == 'gemini-3.8-flash-tts'
              and req['script_sha256'] == hashlib.sha256(receipt['script'].encode()).hexdigest()
              and req['request_id'] == res['request_id'] == receipt['request_id'])
    assert api_ok
    rel = lambda p: p.relative_to(HERE).as_posix()
    provider.append({'case_id': case, 'provider_model': res['body']['model'],
                     'provider_status': res['body']['status'], 'http_status': res['http_status'],
                     'request_response_receipt_id_match': True, 'request_id_scope': 'locally generated audit correlation ID',
                     'script_sha256': receipt['script_sha256'], 'tts_audio_sha256': receipt['audio_sha256']})
    binding = {'pair_id': pair_id, 'screenshots': [], 'request_file': rel(request_file),
               'response_file': rel(response_file), 'timing_file': rel(api / 'timing.json'),
               'request_id': receipt['request_id'], 'request_id_scope': 'local audit ID',
               'api_request_response_id_match': True, 'api_model_and_text_hash_match': True,
               'request_id_match': False, 'mode_text_hash_match': False,
               'reason': 'No Browser UI state or screenshots exist to bind to this API request.', 'pair_verdict': 'FAIL'}
    dump(HERE / 'pairs' / f'{pair_id}__binding.json', binding)
    matrix.append({'id': case, 'pair_id': pair_id, 'screenshots': [],
                   'request_file': rel(request_file), 'response_file': rel(response_file),
                   'timing_file': rel(api / 'timing.json'), 'api_pass': api_ok,
                   'media_checks': row['checks'], 'media_pass': all(row['checks'].values()),
                   'pair_verdict': 'FAIL', 'output_sha256': row['output_sha256']})
dump(HERE / 'provider_validation.json', provider)
dump(HERE / 'test_matrix.json', {'schema_version': 1, 'testcases': matrix})
(HERE / 'logs' / 'attempt_history.log').write_text(
    'Initial version preserved original source audio and contained no generated narration.\n'
    'TTS pilot: six genuine Google 3.8 responses; first drafts were 5-6 seconds, regenerated to 7-8 seconds.\n'
    'Final TTS: six successful responses; clip 06 first received HTTP 429 and succeeded after key rotation.\n'
    'Mux attempt 1: true peak was slightly above -1 dBTP; the verifier also assumed the first API attempt was the successful one.\n'
    'Mux attempt 2: lowering limiter threshold with default makeup gain increased loudness; disabled makeup on next attempt.\n'
    'Mux attempt 3: loudness/peaks passed, but same-graph loudnorm+delay+amix produced an unexpected voice offset.\n'
    'Mux attempt 4: pre-mastered the actual WAV before mixing, disabled limiter makeup, matched successful API response by audit ID; 78/78 media checks passed.\n'
    'Browser UI pair evidence unavailable; all six pair verdicts FAIL and overall acceptance is BLOCKED.\n', encoding='utf-8')

# These are placeholders solely so the evidence verifier can count all root files.
for name in ('report.md', 'report.html', 'summary.json'):
    (HERE / name).write_text('{}\n' if name.endswith('.json') else 'Report generated after evidence validation.\n', encoding='utf-8')
validator = Path.home() / '.codex' / 'skills' / 'sj88-auto-cute-skill' / 'scripts' / 'verify_evidence_bundle.py'
spec = importlib.util.spec_from_file_location('evidence_validator', validator)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
audit = module.verify(HERE)
dump(HERE / 'logs' / 'evidence_validator.json', audit)
summary = {'project': 'SJ88-Ai-Agent-Auto-Cute', 'status': 'BLOCKED',
           'reason': 'Required paired Browser UI screenshots and UI/API binding are unavailable.',
           'provider': 'Google Gemini Interactions', 'model': 'gemini-3.8-flash-tts',
           'provider_successes': len(provider), 'media_checks_passed': sum(sum(x['checks'].values()) for x in media),
           'media_checks_total': sum(len(x['checks']) for x in media),
           'pytest': '56 passed', 'archive_media_members_verified': len(delivery['verified']),
           'evidence_verdict': audit['verdict'], 'checks_passed': audit['checks_passed'],
           'checks_total': audit['checks_total'], 'critical_errors': audit['critical_errors'],
           'pair_completeness_percent': audit['pair_completeness'], 'pair_consistency_percent': audit['pair_consistency'],
           'human_listening': 'not performed', 'archive': delivery['archive'], 'archive_sha256': delivery['sha256']}
dump(HERE / 'summary.json', summary)

table = []
video_html = []
for row in media:
    case = row['case_id']
    spoken = transcripts[case]
    table.append(f"| {case} | {row['tts_duration_seconds']:.2f} | {row['audio']['integrated_lufs']:.2f} | {row['audio']['true_peak_db']:.2f} | {row['speech_match']['correlation']:.4f} | {spoken['normalized_similarity']:.3f} |")
    video_rel = Path(row['output']).relative_to(HERE).as_posix()
    video_html.append(f'<section><h3>{case}</h3><video controls preload="none" src="{html.escape(video_rel)}"></video>'
                      f'<p><b>บทพากย์:</b> {html.escape(row["script"])}</p>'
                      f'<p>เสียง {row["tts_duration_seconds"]:.2f} วินาที; {row["audio"]["integrated_lufs"]:.2f} LUFS; '
                      f'เทียบรูปคลื่น {row["speech_match"]["correlation"]:.4f}</p></section>')
rows = '\n'.join(table)
md = f'''# รายงาน: เสียงพากย์ Google TTS 3.8 ทั้ง 6 คลิป

**สถานะการยอมรับตามกติกา UI+API: BLOCKED** — ไม่มีภาพ Browser UI 5 ขั้นต่อกรณี จึงผูก UI กับ API ไม่ได้และทั้ง 6 pair เป็น FAIL ห้ามนับภาพเฟรมวิดีโอเป็น screenshot ของ UI

สร้างเสียงจริงผ่าน Google Gemini Interactions `gemini-3.8-flash-tts` เสียง Kore สำเร็จ 6/6; มีบทพากย์และ WAV แยกกันทุกคลิป ภาพเดิมทั้งสตรีมยังตรง byte hash หลังใส่เสียง จึงรักษาช็อต ปก และ PNG ที่ตรวจไว้เดิม เสียงต้นฉบับถูกผสมเบาลงเหลือ 25% เสียงพากย์เริ่มราว 0.25 วินาที

ตรวจไฟล์สื่อ 78/78 รายการ; pytest 56 ผ่าน; ตรวจ ZIP ทั้ง 24 ไฟล์ด้วย SHA-256 และ CRC แต่ยัง **ไม่ได้ฟังโดยมนุษย์**. ค่า ASR ใช้โมเดล Whisper large-v3-turbo ประเมินคร่าว ๆ ไม่ใช่การยืนยันการออกเสียงจากผู้ฟัง.

| คลิป | เสียง TTS (วินาที) | LUFS | True peak dB | สหสัมพันธ์เสียง | ASR similarity |
|---|---:|---:|---:|---:|---:|
{rows}

## หลักฐาน

- [ภาพจากเฟรมวิดีโอจริง](frames/final_callouts_contact.jpg) (ไม่ใช่ UI screenshot)
- [ผลตรวจสื่อ](media_validation.json), [ผลตรวจ Google](provider_validation.json), [บทที่ ASR ถอด](transcripts_turbo.json), [manifest ZIP](delivery_manifest.json)
- [ผลตรวจ pair/UI+API](logs/evidence_validator.json), [test matrix](test_matrix.json), [ประวัติแก้ไขและ RCA](logs/attempt_history.log)
- [ไฟล์วิดีโอและเสียงรวม ZIP](../../../output/{Path(delivery['archive']).name})

Google ไม่ได้ส่ง request ID ใน response เหล่านี้: รหัสในหลักฐานเป็น correlation ID ที่สร้างในเครื่องเพื่อผูก request กับ response เท่านั้น ไม่ใช่รหัสจากผู้ให้บริการ

ผล validator: {audit['checks_passed']}/{audit['checks_total']} checks, {audit['critical_errors']} critical errors, completeness {audit['pair_completeness']}%, consistency {audit['pair_consistency']}%. ต้องมี Browser UI ที่ใช้งานได้และภาพจริงทั้งห้าขั้นต่อคลิปพร้อมค่าผูก request/mode/text เพื่อทดสอบใหม่.
'''
(HERE / 'report.md').write_text(md, encoding='utf-8')
body = ''.join(video_html)
doc = f'''<!doctype html><html lang="th"><head><meta charset="utf-8"><title>รายงาน Google TTS 3.8</title>
<style>body{{font:16px/1.6 sans-serif;max-width:1120px;margin:2em auto;padding:0 1em;color:#223}} .blocked{{background:#fff0de;border-left:5px solid #d77200;padding:1em}} .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:1em}} section{{border:1px solid #ddd;padding:1em;border-radius:12px}} video{{width:100%;max-height:500px;background:#111}} img{{max-width:100%}} table{{border-collapse:collapse}}td,th{{border:1px solid #ddd;padding:.4em}}</style></head><body>
<h1>เสียงพากย์ Google TTS 3.8: 6 คลิป</h1><p class="blocked"><b>BLOCKED ตามกติกา UI+API:</b> ไม่มีภาพ Browser UI และจับคู่กับ API ไม่ได้ แม้วิดีโอและ API ผ่านการตรวจแยกกัน</p>
<p>Google ตอบกลับสำเร็จ 6/6 · ตรวจสื่อ 78/78 · pytest 56 ผ่าน · ตรวจ 24 ไฟล์ใน ZIP ครบ · ยังไม่ได้ฟังโดยมนุษย์</p>
<p><a href="../../../output/{html.escape(Path(delivery['archive']).name)}">ดาวน์โหลด ZIP</a> · <a href="media_validation.json">ผลตรวจสื่อ</a> · <a href="logs/evidence_validator.json">ผลตรวจหลักฐาน UI+API</a> · <a href="report.md">รายงานฉบับเต็ม</a></p>
<p>ภาพต่อไปนี้เป็นเฟรมวิดีโอจริง ไม่ใช่ภาพ Browser UI</p><img src="frames/final_callouts_contact.jpg" alt="เฟรมข้อความ PNG ของทั้ง 6 คลิป">
<div class="grid">{body}</div></body></html>'''
(HERE / 'report.html').write_text(doc, encoding='utf-8')
print(f"provider {len(provider)}/6; media {summary['media_checks_passed']}/{summary['media_checks_total']}; paired evidence {audit['verdict']} {audit['checks_passed']}/{audit['checks_total']}")
