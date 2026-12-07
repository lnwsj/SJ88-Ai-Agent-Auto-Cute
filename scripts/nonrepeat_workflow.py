#!/usr/bin/env python3
"""Build a batch of videos from non-overlapping source ranges, used once per run."""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from fractions import Fraction
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

EXTENSIONS = {'.mp4', '.mov', '.mkv', '.m4v', '.avi', '.webm'}
SAMPLE_W, SAMPLE_H = 24, 40
SAMPLE_BYTES = SAMPLE_W * SAMPLE_H * 3
DUPLICATE_LIMIT = 1.5
BINDING_LIMIT = 6.0


class DuplicateShots(ValueError):
    def __init__(self, pairs):
        self.pairs = pairs
        super().__init__('duplicate shot samples: ' + ', '.join(f"{p['first']} / {p['second']}" for p in pairs[:5]))

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''): h.update(b)
    return h.hexdigest()

def save(path, value):
    path = Path(path); temp = path.with_name(path.name + '.new')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, path)

def probe(path):
    p = subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,text=True,check=True)
    return json.loads(p.stdout)

def run_cmd(cmd, cwd, logfile):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    logfile.write_text(p.stderr, encoding='utf-8')
    if p.returncode: raise RuntimeError(f'FFmpeg failed; see {logfile}: {p.stderr[-1000:]}')

def make_plan(args):
    source = args.input.resolve(); work = args.work.resolve()
    if not source.is_dir(): raise ValueError('input folder does not exist')
    if work == source or source in work.parents: raise ValueError('work folder must be outside the input folder')
    if args.clips < 1 or args.shots < 1 or args.fps < 1 or not math.isfinite(args.seconds) or args.seconds <= 0 or not math.isfinite(args.guard) or args.guard < 0.1:
        raise ValueError('clips/shots/fps/seconds must be positive; guard must be at least 0.1 seconds')
    if args.width < 2 or args.height < 2 or args.width % 2 or args.height % 2: raise ValueError('width/height must be even positive numbers')
    if work.exists() and any(p.name != '.invocation.lock' for p in work.iterdir()): raise ValueError('work folder must be new or empty')
    files = sorted((p.resolve() for p in source.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS), key=lambda p: p.name.casefold())
    if len(files) < args.shots: raise ValueError(f'need at least {args.shots} different source files per clip; found {len(files)}')
    sources = []
    for p in files:
        info = probe(p)
        if not any(s.get('codec_type') == 'video' for s in info['streams']): continue
        sources.append({'path':str(p),'name':p.name,'sha256':sha(p),'duration':float(info['format']['duration'])})
    if len({x['sha256'] for x in sources}) != len(sources): raise ValueError('identical source files detected; remove duplicates from input')
    if len(sources) < args.shots: raise ValueError('not enough video files with video streams')
    fit_audio = getattr(args, 'fit_audio', False)
    if fit_audio and not args.assets:
        raise ValueError('--fit-audio requires --assets')
    fixed_frames = max(1, round(args.seconds * args.fps))
    clip_frames = [fixed_frames * args.shots] * args.clips
    manifest = None; asset_hashes = None
    if args.assets:
        manifest = json.loads(args.assets.resolve().read_text(encoding='utf-8'))
        if not isinstance(manifest,dict): raise ValueError('assets manifest must be a JSON object indexed by clip number')
        for i in range(1,args.clips+1):
            row = manifest.get(str(i))
            if not isinstance(row,dict) or set(row) != {'cover','audio','subtitle_ass'}: raise ValueError(f'assets for clip {i} require cover, audio, subtitle_ass')
            for key,value in row.items():
                path = Path(value).expanduser()
                if not path.is_absolute(): path = args.assets.resolve().parent / path
                if not path.is_file(): raise ValueError(f'asset missing: {path}')
                row[key] = str(path.resolve())
        if len({sha(manifest[str(i)]['cover']) for i in range(1,args.clips+1)}) != args.clips: raise ValueError('each clip must have a distinct cover file')
        asset_hashes={str(i):{key:sha(value) for key,value in manifest[str(i)].items()} for i in range(1,args.clips+1)}
        for i in range(1, args.clips+1):
            info = probe(manifest[str(i)]['audio'])
            stream = next((x for x in info['streams'] if x.get('codec_type') == 'audio'), None)
            if stream is None:
                raise ValueError(f'clip {i} asset has no audio stream')
            audio_seconds = float(stream.get('duration', info['format']['duration']))
            if not math.isfinite(audio_seconds) or audio_seconds <= 0:
                raise ValueError(f'clip {i} has invalid audio duration')
            if fit_audio:
                clip_frames[i - 1] = max(args.shots, math.ceil(audio_seconds * args.fps))
            elif audio_seconds > clip_frames[i - 1] / args.fps + 0.02:
                raise ValueError(f'clip {i} audio is longer than the montage; increase shot duration/count or use --fit-audio')
    cursors = {item['path']: .5 for item in sources}
    pieces = []
    for clip, total_frames in enumerate(clip_frames, 1):
        used = set()
        base, extra = divmod(total_frames, args.shots)
        rank = {item['path']: (i - clip) % len(sources) for i, item in enumerate(sources)}
        for shot in range(1, args.shots + 1):
            frames = base + int(shot <= extra)
            duration = frames / args.fps
            eligible = [item for item in sources if item['path'] not in used
                        and cursors[item['path']] + duration <= item['duration'] - .5]
            if not eligible:
                raise ValueError(f'insufficient non-overlapping footage at clip {clip}, shot {shot}; reduce counts or add footage')
            item = min(eligible, key=lambda x: (-(x['duration'] - cursors[x['path']]), rank[x['path']]))
            start = round(cursors[item['path']], 6)
            end = round(start + duration, 6)
            used.add(item['path'])
            pieces.append({'id': f'c{clip:03d}_s{shot:03d}', 'clip': clip, 'shot': shot, 'source': item['name'],
                           'source_path': item['path'], 'start': start, 'end': end, 'frames': frames, 'duration': duration})
            cursors[item['path']] = end + args.guard
    plan={'schema':'sj88.nonrepeat.v1','input':str(source),'work':str(work),'fps':args.fps,'width':args.width,'height':args.height,'encoder':args.encoder,'guard_seconds':args.guard,'clips':args.clips,'shots_per_clip':args.shots,'sources':sources,'pieces':pieces,'assets':manifest,'asset_hashes':asset_hashes}
    verify_plan(plan)
    work.mkdir(parents=True,exist_ok=True);save(work/'plan.json',plan)
    print(f"Plan saved: {len(sources)} files, {len(pieces)} non-overlapping pieces; {work/'plan.json'}")
    return plan

def verify_plan(plan):
    pieces=plan['pieces']; ids=[p['id'] for p in pieces]
    if plan['clips'] < 1 or plan['shots_per_clip'] < 1: raise ValueError('empty plan')
    if not isinstance(plan['fps'],int) or plan['fps']<1 or not math.isfinite(plan['guard_seconds']) or plan['guard_seconds']<.1: raise ValueError('invalid fps or guard')
    sources={x['path']:x for x in plan['sources']}
    if len(sources)!=len(plan['sources']) or len({x['sha256'] for x in sources.values()})!=len(sources):raise ValueError('duplicate source identities')
    if len(ids)!=len(set(ids)) or len(ids)!=plan['clips']*plan['shots_per_clip']: raise ValueError('invalid/duplicate IDs')
    for i in range(1,plan['clips']+1):
        seq=[p for p in pieces if p['clip']==i]
        if len(seq)!=plan['shots_per_clip'] or len({p['source_path'] for p in seq})!=len(seq): raise ValueError('clip has missing or duplicate sources')
        for j,p in enumerate(seq,1):
            if p['shot']!=j or p['id']!=f'c{i:03d}_s{j:03d}' or p['source_path'] not in sources:raise ValueError('invalid piece sequence or source identity')
            if p['source']!=sources[p['source_path']]['name'] or not isinstance(p['frames'],int) or p['frames']<1:raise ValueError('invalid source name or frame count')
            if not all(math.isfinite(x) for x in (p['start'],p['end'],p['duration'])):raise ValueError('non-finite piece timing')
            if p['start']<.5 or abs((p['end']-p['start'])-p['frames']/plan['fps'])>.000002 or abs(p['duration']-p['frames']/plan['fps'])>.000002 or p['end']>sources[p['source_path']]['duration']-.5:raise ValueError('piece timing is inconsistent or outside source')
    for source_path in sources:
        ranges = sorted((p for p in pieces if p['source_path'] == source_path), key=lambda p: p['start'])
        for previous, current in zip(ranges, ranges[1:]):
            if current['start'] < previous['end'] + plan['guard_seconds'] - .000002:
                raise ValueError(f"overlap or missing guard: {previous['id']} / {current['id']}")

@contextmanager
def work_lock(work, name='.running.lock'):
    lock = work / name
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f'work is locked: {lock}; inspect the previous process') from exc
    try:
        with os.fdopen(fd, 'w') as holder:
            holder.write(str(os.getpid()))
        yield
    finally:
        lock.unlink(missing_ok=True)


def plain_path(work, path):
    if path.is_symlink() or path.resolve() != path or not path.is_relative_to(work):
        raise ValueError(f'unsafe work path: {path}')
    return path


def load_plan(work):
    path = plain_path(work, work / 'plan.json')
    plan = json.loads(path.read_text(encoding='utf-8'))
    if Path(plan['work']).resolve() != work:
        raise ValueError('plan belongs to another work folder')
    verify_plan(plan)
    return plan, sha(path)


def verify_inputs(plan):
    for source in plan['sources']:
        if sha(source['path']) != source['sha256']:
            raise ValueError(f"source changed: {source['name']}")
    for number, row in (plan.get('assets') or {}).items():
        for key, path in row.items():
            if sha(path) != plan['asset_hashes'][number][key]:
                raise ValueError(f'asset changed: clip {number} {key}')


def sample_indices(frame_count):
    return sorted({0, frame_count // 2, frame_count - 1})


def read_samples(path, indices):
    expression = '+'.join(f'eq(n,{index})' for index in indices)
    cmd = [
        'ffmpeg', '-v', 'error', '-xerror', '-threads', '2', '-i', str(path),
        '-map', '0:v:0', '-filter_threads', '1',
        '-vf', f"select='{expression}',scale={SAMPLE_W}:{SAMPLE_H}:flags=area,format=rgb24",
        '-fps_mode', 'passthrough', '-frames:v', str(len(indices)),
        '-c:v', 'rawvideo', '-threads:v', '1', '-f', 'rawvideo', 'pipe:1',
    ]
    result = subprocess.run(cmd, capture_output=True, check=True)
    data = result.stdout
    if len(data) != SAMPLE_BYTES * len(indices):
        raise ValueError(f'could not read all expected video samples: {path.name}')
    return [data[i:i + SAMPLE_BYTES] for i in range(0, len(data), SAMPLE_BYTES)]


def mean_error(left, right):
    return sum(abs(a - b) for a, b in zip(left, right, strict=True)) / len(left)


def crop_sample(raw):
    stride = SAMPLE_W * 3
    # Ignore the top badge and the normal lower subtitle area.
    return b''.join(raw[y * stride + 9:y * stride + 63] for y in range(12, 24))


def duplicate_pairs(signatures, *, new_from=0):
    pairs = []
    means = [[sum(frame) / len(frame) for frame in frames] for _, frames in signatures]
    for i, (first, frames) in enumerate(signatures):
        for j in range(max(i + 1, new_from), len(signatures)):
            second, other = signatures[j]
            if len(frames) != len(other):
                continue
            # Difference of the means bounds the mean absolute difference.
            if any(abs(a - b) > DUPLICATE_LIMIT for a, b in zip(means[i], means[j])):
                continue
            errors = [mean_error(a, b) for a, b in zip(frames, other)]
            if max(errors) <= DUPLICATE_LIMIT:
                pairs.append({'first': first, 'second': second, 'max_mean_rgb_error': round(max(errors), 4)})
    return pairs


def decode_signatures(piece, row):
    indices = sample_indices(piece['frames'])
    if row.get('sample_indices') != indices:
        raise ValueError(f"missing or invalid sample indices: {piece['id']}")
    samples = [base64.b64decode(value, validate=True) for value in row['samples']]
    if len(samples) != len(indices) or any(len(frame) != SAMPLE_BYTES for frame in samples):
        raise ValueError(f"invalid sample bytes: {piece['id']}")
    if [hashlib.sha256(frame).hexdigest() for frame in samples] != row.get('sample_sha256'):
        raise ValueError(f"sample hashes differ: {piece['id']}")
    return samples


def validate_output(path, plan, pieces, *, full_decode):
    frames = sum(piece['frames'] for piece in pieces)
    info = probe(path)
    video = next((s for s in info['streams'] if s['codec_type'] == 'video'), {})
    audio = [s for s in info['streams'] if s['codec_type'] == 'audio']
    if (video.get('width'), video.get('height')) != (plan['width'], plan['height']):
        raise ValueError(f'{path.name}: incorrect frame dimensions')
    if int(video.get('nb_frames', -1)) != frames or Fraction(video['avg_frame_rate']) != plan['fps']:
        raise ValueError(f'{path.name}: incorrect frame count or FPS')
    if abs(float(video['duration']) - frames / plan['fps']) > 1 / plan['fps']:
        raise ValueError(f'{path.name}: incorrect video duration')
    if len(audio) != int(bool(plan.get('assets'))):
        raise ValueError(f'{path.name}: incorrect audio stream count')
    if full_decode:
        decoded = subprocess.run(
            ['ffmpeg', '-v', 'error', '-xerror', '-nostats', '-progress', 'pipe:1',
             '-threads', '2', '-i', str(path), '-map', '0:v:0', '-map', '0:a:0?',
             '-fps_mode', 'passthrough', '-f', 'null', '-'],
            check=True, capture_output=True, text=True,
        )
        frame_counts = [int(line.split('=', 1)[1]) for line in decoded.stdout.splitlines() if line.startswith('frame=')]
        if not frame_counts or frame_counts[-1] != frames:
            raise ValueError(f'{path.name}: decoded frame count differs from the plan')
    return frames


def bind_output(path, pieces, signatures, *, has_overlays):
    frame_indices = []
    reference = []
    offset = 0
    for piece, (identifier, frames) in zip(pieces, signatures, strict=True):
        for index, frame in zip(sample_indices(piece['frames']), frames, strict=True):
            frame_indices.append(offset + index)
            reference.append((identifier, frame))
        offset += piece['frames']
    samples = read_samples(path, frame_indices)
    max_error = 0.0
    for (identifier, expected), actual in zip(reference, samples, strict=True):
        if has_overlays:
            expected, actual = crop_sample(expected), crop_sample(actual)
        error = mean_error(expected, actual)
        if error > BINDING_LIMIT:
            raise ValueError(f'{path.name}: rendered sample differs from {identifier} (mean RGB error {error:.2f})')
        max_error = max(max_error, error)
    return len(samples), round(max_error, 4)


def clip_pieces(plan, index):
    return [p for p in plan['pieces'] if p['clip'] == index]


def read_receipt(work, plan, index, plan_hash, *, legacy=False):
    name = f'clip_{index:03d}.mp4'
    record = plain_path(work, work / 'ledger' / f'clip_{index:03d}.json')
    receipt = json.loads(record.read_text(encoding='utf-8'))
    pieces = clip_pieces(plan, index)
    rows = receipt['pieces']
    directory = 'final' if legacy else 'staging'
    expected_path = str(work / directory / name)
    if (receipt.get('status') != 'complete' or receipt.get('clip') != index
            or receipt.get('output_path') != expected_path
            or [row['id'] for row in rows] != [piece['id'] for piece in pieces]):
        raise ValueError(f'{name}: incomplete ledger or ledger identity mismatch')
    if not legacy and receipt.get('plan_sha256') != plan_hash:
        raise ValueError(f'{name}: ledger plan hash differs; make a fresh plan if settings changed')
    signatures = []
    for piece, row in zip(pieces, rows, strict=True):
        expected = plain_path(work, work / 'tmp' / f"{piece['id']}.mp4")
        if row.get('tmp_path') != str(expected) or row.get('deleted') is not True or expected.exists():
            raise ValueError(f"{piece['id']}: tmp path or deletion receipt mismatch")
        if not legacy:
            signatures.append((piece['id'], decode_signatures(piece, row)))
    return receipt, signatures


def compose(work, plan, index, rows, output):
    name = output.stem
    inputs = []
    for row in rows:
        inputs.extend(['-i', row['tmp_path']])
    filters = [f'[{i}:v]setpts=PTS-STARTPTS[v{i}]' for i in range(len(rows))]
    concat_inputs = ''.join(f'[v{i}]' for i in range(len(rows)))
    filters.append(f'{concat_inputs}concat=n={len(rows)}:v=1:a=0[base]')
    video, audio = 'base', []
    if plan.get('assets'):
        asset = plan['assets'][str(index)]
        cover_index = len(rows)
        inputs.extend(['-loop', '1', '-framerate', str(plan['fps']), '-i', asset['cover'], '-i', asset['audio']])
        ass = plain_path(work, work / 'assets' / f'{name}.ass')
        shutil.copyfile(asset['subtitle_ass'], ass)
        cover_w = max(2, int(plan['width'] * .82) // 2 * 2)
        cover_h = max(2, int(plan['height'] * .22) // 2 * 2)
        filters.extend([
            f'[{cover_index}:v]format=rgba,scale={cover_w}:{cover_h}:force_original_aspect_ratio=decrease:force_divisible_by=2[badge]',
            f"[base][badge]overlay=x=(W-w)/2:y={int(plan['height'] * .035)}:shortest=1:enable='lt(t,3)'[covered]",
            f'[covered]ass=assets/{name}.ass[finished]',
        ])
        video = 'finished'
        audio = ['-map', f'{cover_index + 1}:a:0', '-c:a', 'aac', '-b:a', '192k']
    frames = sum(p['frames'] for p in clip_pieces(plan, index))
    command = [
        'ffmpeg', '-v', 'error', '-xerror', '-n', *inputs, '-filter_complex_threads', '1',
        '-filter_complex', ';'.join(filters), '-map', f'[{video}]', *audio,
        '-c:v', plan['encoder'], '-pix_fmt', 'yuv420p', '-r', str(plan['fps']),
        '-frames:v', str(frames), '-t', str(frames / plan['fps']), '-movflags', '+faststart', str(output),
    ]
    run_cmd(command, work, plain_path(work, work / 'logs' / f'{name}.log'))


def process_clip(work, plan, index, plan_hash=None, batch_signatures=None):
    if batch_signatures is None:
        batch_signatures = []
    name = f'clip_{index:03d}'
    record = plain_path(work, work / 'ledger' / f'{name}.json')
    output = plain_path(work, work / 'staging' / f'{name}.mp4')
    pieces = clip_pieces(plan, index)
    if record.exists():
        receipt, signatures = read_receipt(work, plan, index, plan_hash)
        if not output.is_file() or sha(output) != receipt['output_sha256']:
            raise ValueError(f'{name}: staged output changed')
        batch_signatures.extend(signatures)
        print(f'{name}: already staged')
        return

    segments = [plain_path(work, work / 'tmp' / f"{p['id']}.mp4") for p in pieces]
    if output.exists() or any(segment.exists() for segment in segments):
        raise RuntimeError(f'{name} has partial output/tmp; preserve the evidence and inspect before retrying')
    rows, signatures = [], []
    for piece, segment in zip(pieces, segments, strict=True):
        video_filter = (
            f"fps={plan['fps']},scale={plan['width']}:{plan['height']}:force_original_aspect_ratio=increase,"
            f"crop={plan['width']}:{plan['height']},setsar=1"
        )
        command = [
            'ffmpeg', '-v', 'error', '-xerror', '-n', '-ss', str(piece['start']), '-i', piece['source_path'],
            '-an', '-vf', video_filter, '-frames:v', str(piece['frames']), '-c:v', plan['encoder'],
            '-pix_fmt', 'yuv420p', str(segment),
        ]
        run_cmd(command, work, plain_path(work, work / 'logs' / f"{piece['id']}.log"))
        video = next(s for s in probe(segment)['streams'] if s['codec_type'] == 'video')
        if int(video.get('nb_frames', -1)) != piece['frames']:
            raise ValueError(f"wrong temp frame count: {piece['id']}")
        indices = sample_indices(piece['frames'])
        frames = read_samples(segment, indices)
        signatures.append((piece['id'], frames))
        rows.append({
            'id': piece['id'], 'tmp_path': str(segment), 'sha256': sha(segment), 'deleted': False,
            'sample_indices': indices,
            'samples': [base64.b64encode(frame).decode('ascii') for frame in frames],
            'sample_sha256': [hashlib.sha256(frame).hexdigest() for frame in frames],
        })
    conflicts = duplicate_pairs(batch_signatures + signatures, new_from=len(batch_signatures))
    if conflicts:
        raise DuplicateShots(conflicts)
    compose(work, plan, index, rows, output)
    validate_output(output, plan, pieces, full_decode=False)
    count, max_error = bind_output(output, pieces, signatures, has_overlays=bool(plan.get('assets')))
    receipt = {
        'clip': index, 'status': 'pending_deletion', 'pieces': rows, 'plan_sha256': plan_hash,
        'output_path': str(output), 'output_sha256': sha(output),
        'matched_sample_count': count, 'max_mean_rgb_error': max_error,
    }
    save(record, receipt)
    for segment, row in zip(segments, rows, strict=True):
        if sha(plain_path(work, segment)) != row['sha256']:
            raise ValueError(f'{segment.name}: temp bytes changed')
        segment.unlink()
        row['deleted'] = True
        save(record, receipt)
    receipt['status'] = 'complete'
    save(record, receipt)
    batch_signatures.extend(signatures)
    print(f'{name}: staged; {len(rows)} pieces checked and consumed', flush=True)


def execute(args):
    work = args.work.resolve()
    with work_lock(work):
        plan, plan_hash = load_plan(work)
        verify_inputs(plan)
        if plain_path(work, work / 'final').exists():
            raise ValueError('batch already exported or final exists; use verify or a new work folder')
        for name in ('tmp', 'staging', 'ledger', 'logs', 'assets'):
            plain_path(work, work / name).mkdir(exist_ok=True)
        signatures = []
        for index in range(1, plan['clips'] + 1):
            process_clip(work, plan, index, plan_hash, signatures)
        conflicts = duplicate_pairs(signatures)
        if conflicts:
            raise DuplicateShots(conflicts)
    print('Staging complete. Use export to independently check and release the batch.')
    return {'status': 'PASS', 'stage': 'staging', 'clips_checked': plan['clips'], 'output_location': 'staging'}


def audit_batch(work, plan, plan_hash, location, *, legacy=False):
    folder = plain_path(work, work / location)
    names = {f'clip_{i:03d}.mp4' for i in range(1, plan['clips'] + 1)}
    if not folder.is_dir() or {path.name for path in folder.iterdir()} != names:
        raise ValueError(f'{location}: missing or unexpected output files')
    if any(plain_path(work, work / 'tmp').iterdir()):
        raise ValueError('tmp is not empty')
    signatures = []
    total_frames = total_samples = 0
    by_clip = []
    for index in range(1, plan['clips'] + 1):
        path = plain_path(work, folder / f'clip_{index:03d}.mp4')
        receipt, shot_signatures = read_receipt(work, plan, index, plan_hash, legacy=legacy)
        if sha(path) != receipt['output_sha256']:
            raise ValueError(f'{path.name}: output hash changed')
        pieces = clip_pieces(plan, index)
        frames = validate_output(path, plan, pieces, full_decode=True)
        checked = {'clip': index, 'actual_sha256': receipt['output_sha256'], 'decoded_frames': frames}
        if plan.get('assets'):
            expected_audio = audio_duration(plan['assets'][str(index)]['audio'])
            rendered_audio = audio_duration(path)
            if abs(expected_audio - rendered_audio) > 0.05:
                raise ValueError(f'{path.name}: delivered audio duration differs from asset by over 0.05 seconds')
            checked.update(asset_audio_seconds=expected_audio, output_audio_seconds=rendered_audio)
        if not legacy:
            count, max_error = bind_output(path, pieces, shot_signatures, has_overlays=bool(plan.get('assets')))
            checked.update(sample_count=count, max_mean_rgb_error=max_error)
            total_samples += count
        by_clip.append(checked)
        total_frames += frames
        signatures.extend(shot_signatures)
    conflicts = duplicate_pairs(signatures)
    if conflicts:
        raise DuplicateShots(conflicts)
    return {
        'status': 'LEGACY_PASS' if legacy else 'PASS',
        'stage': 'legacy' if legacy else location, 'output_location': location,
        'clips_checked': len(by_clip), 'frames_checked': total_frames, 'frame_samples_checked': total_samples,
        'duplicate_pairs': [], 'clip_checks': by_clip,
    }


def audio_duration(path):
    info = probe(path)
    audio = next((stream for stream in info['streams'] if stream['codec_type'] == 'audio'), None)
    if audio is None:
        raise ValueError(f'{Path(path).name}: missing audio stream')
    return float(audio.get('duration', info['format']['duration']))


def export(args, checks=None, before_publish=None):
    work = args.work.resolve()
    with work_lock(work):
        plan, plan_hash = load_plan(work)
        verify_inputs(plan)
        staging = plain_path(work, work / 'staging')
        final = plain_path(work, work / 'final')
        if final.exists() and staging.exists():
            raise ValueError('both final and staging exist; refusing to overwrite')
        location = 'final' if final.exists() else 'staging'
        result = audit_batch(work, plan, plan_hash, location)
        if checks is not None:
            checks['pre_export'] = result
        if location == 'staging':
            if before_publish is not None:
                before_publish(plan)
            staging.rename(final)
        result = {**result, 'output_location': 'final', 'plan_sha256': plan_hash}
        save(plain_path(work, work / 'export.json'), result)
    print(f"Export PASS: {plan['clips']} checked videos in {final}")
    return result


def verify(args):
    work = args.work.resolve()
    with work_lock(work):
        plan, plan_hash = load_plan(work)
        verify_inputs(plan)
        legacy = getattr(args, 'legacy', False)
        final = plain_path(work, work / 'final')
        staging = plain_path(work, work / 'staging')
        if final.exists() and staging.exists():
            raise ValueError('both final and staging exist')
        location = 'final' if final.exists() or legacy else 'staging'
        result = audit_batch(work, plan, plan_hash, location, legacy=legacy)
    print(f"{result['status']}: {result['clips_checked']} videos checked in {location}.")
    return result


def run_cli(args):
    if __package__:
        from .nonrepeat_report import write_report
    else:
        from nonrepeat_report import write_report

    work = args.work.resolve()
    if args.action == 'plan':
        source = args.input.resolve()
        if work == source or source in work.parents:
            raise ValueError('work folder must be outside the input folder')
        if work.exists() and any(work.iterdir()):
            raise ValueError('work folder must be new or empty')
        work.mkdir(parents=True, exist_ok=True)
    with work_lock(work, '.invocation.lock'):
        plan = None
        checks = {}
        summary = plain_path(work, work / 'report' / 'summary.json')
        if summary.is_file():
            try:
                old_phases = json.loads(summary.read_text(encoding='utf-8')).get('phases', [])
                checks = {row['phase']: {'status': row['status'], **row['details']} for row in old_phases}
            except (OSError, ValueError, KeyError, TypeError):
                pass
        error = None
        if args.action == 'export':
            checks['pre_export'] = {'status': 'FAIL', 'stage': 'audit not completed'}
            checks['export'] = {'status': 'NOT_RUN', 'stage': 'awaiting publish'}
        try:
            if args.action == 'plan':
                plan = make_plan(args)
                checks['plan'] = {'status': 'PASS', 'stage': 'plan'}
            else:
                plan = json.loads(plain_path(work, work / 'plan.json').read_text(encoding='utf-8'))
                if args.action == 'export':
                    checks['export'] = export(args, checks, lambda current: write_report(work, current, checks))
                else:
                    checks[args.action] = {'run': execute, 'verify': verify}[args.action](args)
        except Exception as exc:
            error = str(exc)
            details = {'status': 'FAIL', 'error': error}
            if isinstance(exc, DuplicateShots):
                details['duplicate_pairs'] = exc.pairs
            if args.action == 'export' and checks['pre_export']['status'] != 'PASS':
                checks['pre_export'] = details
            checks[args.action] = details
            raise
        finally:
            report = write_report(work, plan, checks, error)
            print(f'Report: {report}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    p = sub.add_parser('plan')
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--clips', type=int, required=True)
    p.add_argument('--shots', type=int, default=10)
    p.add_argument('--seconds', type=float, default=1.0, help='seconds per shot')
    p.add_argument('--fps', type=int, default=30)
    p.add_argument('--guard', type=float, default=.2)
    p.add_argument('--width', type=int, default=1080)
    p.add_argument('--height', type=int, default=1920)
    p.add_argument('--encoder', default='libx264')
    p.add_argument('--assets', type=Path, help='JSON manifest mapping clip numbers to cover/audio/subtitle_ass')
    p.add_argument('--fit-audio', action='store_true', help='derive each montage duration from its audio stream')
    for action in ('run', 'export', 'verify'):
        command = sub.add_parser(action)
        command.add_argument('--work', type=Path, required=True)
        if action == 'verify':
            command.add_argument('--legacy', action='store_true', help='audit a v1 final batch without shot samples')
    run_cli(parser.parse_args())


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
