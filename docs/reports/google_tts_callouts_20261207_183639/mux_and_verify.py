"""Mix real TTS onto the six existing exports and verify their preserved streams."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import wave

import numpy as np
from scipy import signal

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PREVIOUS = REPO / 'docs' / 'reports' / 'png_callouts_20261207_181400'
LOGS = HERE / 'logs'
OUT = HERE / 'output' / 'final'
LOGS.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)

def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(data)
    return h.hexdigest()

def run(args, *, binary=False):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          **({} if binary else {'text': True, 'encoding': 'utf-8', 'errors': 'replace'}))

def probe(path):
    result = run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)])
    return json.loads(result.stdout)

def video_hash(path):
    result = run(['ffmpeg', '-v', 'error', '-i', str(path), '-map', '0:v:0', '-c:v', 'copy',
                  '-f', 'hash', '-hash', 'sha256', '-'])
    return result.stdout.strip().partition('=')[2]

def voice_match(wav_path, mp4_path):
    with wave.open(str(wav_path), 'rb') as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (24000, 1, 2)
        ref = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2').astype(np.float32)
    dec = run(['ffmpeg', '-v', 'error', '-i', str(mp4_path), '-map', '0:a:0', '-ac', '1',
               '-ar', '24000', '-f', 's16le', '-'], binary=True).stdout
    got = np.frombuffer(dec, dtype='<i2').astype(np.float32)
    # Find where the original synthesized speech appears; AAC and loudness mastering alter the waveform.
    ref = ref[::3]
    got = got[::3]
    corr = signal.correlate(got, ref, mode='full', method='fft')
    lags = signal.correlation_lags(len(got), len(ref), mode='full')
    candidates = np.flatnonzero((lags >= 0) & (lags <= 8000) & (lags + len(ref) <= len(got)))
    best = candidates[int(np.argmax(corr[candidates]))]
    lag = int(lags[best])
    matched = got[lag:lag + len(ref)]
    similarity = float(np.corrcoef(ref, matched)[0, 1])
    return {'correlation': round(similarity, 5), 'offset_seconds': round(lag / 8000, 4)}

def audio_metrics(path):
    result = run(['ffmpeg', '-hide_banner', '-i', str(path), '-af',
                  'loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json', '-f', 'null', 'NUL'])
    found = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', result.stderr, flags=re.S)
    if not found:
        raise RuntimeError('Could not measure audio loudness')
    obj = json.loads(found[-1])
    return {'integrated_lufs': float(obj['input_i']), 'true_peak_db': float(obj['input_tp'])}

def main():
    prior = json.loads((PREVIOUS / 'media_validation.json').read_text(encoding='utf-8'))
    results = []
    for i, old in enumerate(prior, start=1):
        case = f'clip_{i:02d}'
        receipt = json.loads((HERE / 'api' / 'final' / case / 'receipt.json').read_text(encoding='utf-8'))
        api_dir = HERE / 'api' / 'final' / case
        responses = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(api_dir.glob('attempt_*_response.json'))]
        response = next(row for row in responses if row['request_id'] == receipt['request_id'])
        matched_index = responses.index(response) + 1
        wav = HERE / 'audio' / 'final' / f'{case}.wav'
        mastered_wav = HERE / 'audio' / 'mastered' / f'{case}.wav'
        mastered_wav.parent.mkdir(parents=True, exist_ok=True)
        source = Path(old['video'])
        target = OUT / f'VID_20261202_193846_cut{i:02d}_png_google_tts38.mp4'
        if receipt['duration_seconds'] > 11.0:
            raise RuntimeError(f'{case}: speech does not fit safely in 12 seconds')
        master = run(['ffmpeg', '-hide_banner', '-y', '-i', str(wav), '-af',
                      'loudnorm=I=-15:TP=-2:LRA=7,aresample=24000', '-ac', '1',
                      '-c:a', 'pcm_s16le', str(mastered_wav)])
        (LOGS / f'{case}_master.log').write_text(master.stderr, encoding='utf-8')
        audio_filter = (
            '[0:a]aformat=sample_fmts=fltp:sample_rates=24000:channel_layouts=mono,'
            'volume=0.25,apad=pad_dur=12,atrim=duration=12[bg];'
            '[1:a]aformat=sample_fmts=fltp:sample_rates=24000:channel_layouts=mono,'
            'asetpts=PTS-STARTPTS,adelay=250:all=1,apad=pad_dur=12,atrim=duration=12[voice];'
            '[bg][voice]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.70:level=0:latency=1[a]'
        )
        command = ['ffmpeg', '-hide_banner', '-y', '-i', str(source), '-i', str(mastered_wav), '-filter_complex',
                   audio_filter, '-map', '0:v:0', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac',
                   '-b:a', '192k', '-ar', '24000', '-ac', '1', '-t', '12', '-movflags', '+faststart', str(target)]
        mux = run(command)
        (LOGS / f'{case}_mux.log').write_text(mux.stderr, encoding='utf-8')
        meta = probe(target)
        streams = meta['streams']
        visual = next(s for s in streams if s['codec_type'] == 'video')
        audio = next(s for s in streams if s['codec_type'] == 'audio')
        source_video_hash, output_video_hash = video_hash(source), video_hash(target)
        match = voice_match(wav, target)
        metrics = audio_metrics(target)
        req_file = api_dir / f'attempt_{matched_index:02d}_request.json'
        request = json.loads(req_file.read_text(encoding='utf-8'))
        checks = {
            'tts_http_200': response['http_status'] == 200 and receipt['http'] == 200,
            'tts_model_matches': request['body']['model'] == receipt['model'] == 'gemini-3.8-flash-tts',
            'request_response_receipt_id_match': request['request_id'] == response['request_id'] == receipt['request_id'],
            'script_hash_matches': hashlib.sha256(receipt['script'].encode()).hexdigest() == request['script_sha256'] == receipt['script_sha256'],
            'wav_hash_matches': sha(wav) == receipt['audio_sha256'],
            'speech_is_in_output': match['correlation'] >= .90 and .15 <= match['offset_seconds'] <= .45,
            'original_video_bitstream_unchanged': source_video_hash == output_video_hash,
            'prior_png_and_montage_checks_pass': all(old['checks'].values()),
            'portrait_1080x1920': (visual['width'], visual['height']) == (1080, 1920),
            'duration_12_seconds': abs(float(meta['format']['duration']) - 12.0) <= .08,
            'audio_stream_present': audio['codec_name'] == 'aac',
            'loudness_in_target': -16.5 <= metrics['integrated_lufs'] <= -13.0,
            'true_peak_safe': metrics['true_peak_db'] <= -1.0,
        }
        record = {'case_id': case, 'output': str(target), 'output_sha256': sha(target),
                  'previous_output': str(source), 'previous_output_sha256': sha(source),
                  'video_bitstream_sha256': output_video_hash, 'audio_wav_sha256': sha(wav),
                  'script': receipt['script'], 'tts_duration_seconds': receipt['duration_seconds'],
                  'speech_match': match, 'audio': metrics, 'checks': checks}
        results.append(record)
        print(f'{case}: {sum(checks.values())}/{len(checks)} checks, correlation={match["correlation"]}, LUFS={metrics["integrated_lufs"]}', flush=True)
    dump(HERE / 'media_validation.json', results)
    if any(not all(item['checks'].values()) for item in results):
        raise SystemExit(1)

if __name__ == '__main__':
    main()
