"""Second machine-only Thai transcription using a stronger locally cached model."""
import difflib
import json
from pathlib import Path
import re

import torch
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, pipeline

HERE = Path(__file__).resolve().parent
media = json.loads((HERE / 'media_validation.json').read_text(encoding='utf-8'))
name = 'openai/whisper-large-v3-turbo'
model = AutoModelForSpeechSeq2Seq.from_pretrained(name, dtype=torch.float16,
                                                  low_cpu_mem_usage=True, local_files_only=True).to('cuda')
processor = AutoProcessor.from_pretrained(name, local_files_only=True)
asr = pipeline('automatic-speech-recognition', model=model, tokenizer=processor.tokenizer,
               feature_extractor=processor.feature_extractor, device=0, dtype=torch.float16)
rows = []
for item in media:
    heard = asr(item['output'], generate_kwargs={'language': 'thai', 'task': 'transcribe'})['text'].strip()
    norm = lambda x: re.sub(r'[^\u0e00-\u0e7f0-9a-z]+', '', x.lower())
    score = difflib.SequenceMatcher(None, norm(item['script']), norm(heard)).ratio()
    rows.append({'case_id': item['case_id'], 'script': item['script'], 'transcript': heard,
                 'normalized_similarity': round(score, 4), 'model': name,
                 'interpretation': 'machine recognition only, not human listening'})
    print(f'{item["case_id"]}: {score:.3f}: {heard}', flush=True)
(HERE / 'transcripts_turbo.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
