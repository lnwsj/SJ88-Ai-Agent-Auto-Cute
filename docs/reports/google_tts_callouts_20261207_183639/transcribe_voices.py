"""Independently transcribe the final videos for a machine-only Thai speech check."""
import difflib
import json
from pathlib import Path
import re

from faster_whisper import WhisperModel

HERE = Path(__file__).resolve().parent
data = json.loads((HERE / 'media_validation.json').read_text(encoding='utf-8'))
model = WhisperModel('small', device='cpu', compute_type='int8', local_files_only=True, cpu_threads=8)
out = []
for item in data:
    segments, info = model.transcribe(item['output'], language='th', beam_size=3, vad_filter=False)
    transcript = ' '.join(s.text.strip() for s in segments).strip()
    normalize = lambda x: re.sub(r'[^\u0e00-\u0e7f0-9a-z]+', '', x.lower())
    similarity = difflib.SequenceMatcher(None, normalize(item['script']), normalize(transcript)).ratio()
    out.append({'case_id': item['case_id'], 'script': item['script'], 'transcript': transcript,
                'normalized_similarity': round(similarity, 4), 'model': 'faster-whisper-small',
                'language': 'th', 'interpretation': 'machine recognition only, not human listening'})
    print(f'{item["case_id"]}: transcript similarity {similarity:.3f}: {transcript}', flush=True)
(HERE / 'transcripts.json').write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
