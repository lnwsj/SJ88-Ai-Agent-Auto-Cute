"""Extract final video frames, create a delivery archive and verify all archive members."""
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PREV = ROOT / 'docs' / 'reports' / 'png_callouts_20261207_181400'
MEDIA = json.loads((HERE / 'media_validation.json').read_text(encoding='utf-8'))
FRAMES = HERE / 'frames'
FRAMES.mkdir(exist_ok=True)
ZIP = ROOT / 'output' / 'SJ88_6clips_GoogleTTS38_PNG_20261207_183639.zip'
ZIP.parent.mkdir(parents=True, exist_ok=True)

def digest_stream(stream):
    h = hashlib.sha256()
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            return h.hexdigest()
        h.update(chunk)

def file_sha(path):
    with path.open('rb') as f:
        return digest_stream(f)

sheet = Image.new('RGB', (900, 6 * 285), '#15191d')
draw = ImageDraw.Draw(sheet)
members = []
for idx, item in enumerate(MEDIA, 1):
    video = Path(item['output'])
    members.append((video, f'videos/clip_{idx:02d}.mp4'))
    for seq, sec in enumerate((4.5, 10.4), 1):
        frame = FRAMES / f'clip_{idx:02d}_callout_{seq}.jpg'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(sec), '-i', str(video),
                        '-frames:v', '1', '-vf', 'scale=450:-2,crop=450:260:0:0', str(frame)], check=True)
        with Image.open(frame) as img:
            sheet.paste(img, ((seq - 1) * 450, (idx - 1) * 285 + 25))
        draw.text(((seq - 1) * 450 + 10, (idx - 1) * 285 + 5), f'VIDEO {idx:02d}  {sec:.1f} sec', fill='white')
        png = PREV / 'art' / f'clip_{idx:02d}_callout_{seq}.png'
        members.append((png, f'callouts/clip_{idx:02d}_callout_{seq}.png'))
    members.append((HERE / 'audio' / 'final' / f'clip_{idx:02d}.wav', f'voices/clip_{idx:02d}.wav'))
sheet.save(FRAMES / 'final_callouts_contact.jpg', quality=90)

manifest = {'model': 'gemini-3.8-flash-tts', 'voice': 'Kore',
            'videos': [{'case_id': x['case_id'], 'script': x['script'], 'tts_seconds': x['tts_duration_seconds']}
                       for x in MEDIA],
            'files': [{'path': arc, 'sha256': file_sha(src), 'bytes': src.stat().st_size} for src, arc in members]}
if ZIP.exists():
    raise FileExistsError(f'Refusing to overwrite {ZIP}')
with zipfile.ZipFile(ZIP, 'x', compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
    for src, arc in members:
        archive.write(src, arc)
    archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
verified = []
with zipfile.ZipFile(ZIP) as archive:
    bad = archive.testzip()
    for entry in manifest['files']:
        with archive.open(entry['path']) as stream:
            found = digest_stream(stream)
        verified.append({'path': entry['path'], 'sha256': found, 'matches_source': found == entry['sha256']})
if bad or not all(row['matches_source'] for row in verified):
    raise RuntimeError(f'Archive failed verification: {bad}')
result = {'archive': str(ZIP), 'bytes': ZIP.stat().st_size, 'sha256': file_sha(ZIP),
          'crc_bad_member': bad, 'verified': verified, 'embedded_manifest': 'manifest.json'}
(HERE / 'delivery_manifest.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(f'Archive verified: {len(verified)} media members, {ZIP.stat().st_size} bytes', flush=True)
