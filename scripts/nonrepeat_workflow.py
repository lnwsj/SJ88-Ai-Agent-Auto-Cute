#!/usr/bin/env python3
"""Build a batch of videos from non-overlapping source ranges, used once per run."""
from __future__ import annotations

import argparse
from collections import Counter

from contextlib import contextmanager
from fractions import Fraction
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

EXTENSIONS = {'.mp4', '.mov', '.mkv', '.m4v', '.avi', '.webm'}
RECEIPT_SCHEMA = 'sj88.nonrepeat.segment_receipt.v1'
FINISH_SCHEMA = 'sj88.nonrepeat.finish.v1'
GATE_MODE = 'segment_receipts_and_source_ranges'


class ReusedSegments(ValueError):
    def __init__(self, identifiers):
        self.identifiers = identifiers
        super().__init__('reused segment IDs: ' + ', '.join(identifiers))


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
    fixed_frames = max(1, round(args.seconds * args.fps))
    clip_frames = [fixed_frames * args.shots] * args.clips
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
    plan={'schema':'sj88.nonrepeat.v1','input':str(source),'work':str(work),'fps':args.fps,'width':args.width,'height':args.height,'encoder':args.encoder,'guard_seconds':args.guard,'clips':args.clips,'shots_per_clip':args.shots,'sources':sources,'pieces':pieces,'workflow':'picture_first','picture_only':getattr(args,'picture_only',False)}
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


def validate_output(path, plan, pieces, *, has_audio):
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
    if len(audio) != int(has_audio):
        raise ValueError(f'{path.name}: incorrect audio stream count')
    return frames


def clip_pieces(plan, index):
    return [p for p in plan['pieces'] if p['clip'] == index]


def needs_finish(plan):
    return plan.get('workflow') == 'picture_first' and not plan.get('picture_only')


def picture_location(plan):
    return 'picture' if needs_finish(plan) else 'staging'


def unique_receipt_ids(work, plan):
    ids = Counter()
    for index in range(1, plan['clips'] + 1):
        path = plain_path(work, work / 'ledger' / f'clip_{index:03d}.json')
        if not path.is_file():
            raise ValueError(f'missing segment receipt: {path.name}')
        receipt = json.loads(path.read_text(encoding='utf-8'))
        ids.update(row['id'] for row in receipt['pieces'])
    duplicates = sorted(identifier for identifier, count in ids.items() if count > 1)
    if duplicates:
        raise ReusedSegments(duplicates)
    expected = {piece['id'] for piece in plan['pieces']}
    if set(ids) != expected:
        raise ValueError('consumed segment IDs differ from the plan')


def read_receipt(work, plan, index, plan_hash, *, legacy=False):
    name = f'clip_{index:03d}.mp4'
    record = plain_path(work, work / 'ledger' / f'clip_{index:03d}.json')
    receipt = json.loads(record.read_text(encoding='utf-8'))
    pieces = clip_pieces(plan, index)
    rows = receipt['pieces']
    directory = 'final' if legacy else picture_location(plan)
    expected_path = work / directory / name
    expected_ids = [piece['id'] for piece in pieces]
    if (receipt.get('status') != 'complete' or receipt.get('clip') != index
            or Path(receipt.get('output_path', '')).resolve() != expected_path
            or [row['id'] for row in rows] != expected_ids):
        raise ValueError(f'{name}: incomplete ledger or ledger identity mismatch')
    if not legacy and receipt.get('plan_sha256') != plan_hash:
        raise ValueError(f'{name}: ledger plan hash differs; make a fresh plan if settings changed')
    if plan.get('workflow') == 'picture_first':
        if receipt.get('schema') != RECEIPT_SCHEMA or receipt.get('assembly_piece_ids') != expected_ids:
            raise ValueError(f'{name}: assembly order or receipt schema differs from the plan')
    for piece, row in zip(pieces, rows, strict=True):
        expected = plain_path(work, work / 'tmp' / f"{piece['id']}.mp4")
        if row.get('tmp_path') != str(expected) or row.get('deleted') is not True or expected.exists():
            raise ValueError(f"{piece['id']}: tmp path or deletion receipt mismatch")
        if receipt.get('schema') == RECEIPT_SCHEMA:
            if any(row.get(key) != piece[key] for key in ('source_path', 'start', 'end', 'frames')):
                raise ValueError(f"{piece['id']}: consumed source range differs from the plan")
            if not re.fullmatch(r'[0-9a-f]{64}', row.get('sha256', '')):
                raise ValueError(f"{piece['id']}: missing consumed segment hash")
    return receipt


def compose_picture(work, plan, pieces, rows, output):
    inputs = []
    for row in rows:
        inputs.extend(['-i', row['tmp_path']])
    filters = [f'[{index}:v]setpts=PTS-STARTPTS[v{index}]' for index in range(len(rows))]
    concat_inputs = ''.join(f'[v{index}]' for index in range(len(rows)))
    filters.append(f'{concat_inputs}concat=n={len(rows)}:v=1:a=0[base]')
    frames = sum(piece['frames'] for piece in pieces)
    command = [
        'ffmpeg', '-v', 'error', '-xerror', '-n', *inputs, '-filter_complex_threads', '1',
        '-filter_complex', ';'.join(filters), '-map', '[base]', '-an',
        '-c:v', plan['encoder'], '-pix_fmt', 'yuv420p', '-r', str(plan['fps']),
        '-frames:v', str(frames), '-movflags', '+faststart', str(output),
    ]
    run_cmd(command, work, plain_path(work, work / 'logs' / f'{output.stem}_picture.log'))


def process_clip(work, plan, index, plan_hash=None):
    name = f'clip_{index:03d}'
    record = plain_path(work, work / 'ledger' / f'{name}.json')
    output = plain_path(work, work / picture_location(plan) / f'{name}.mp4')
    pieces = clip_pieces(plan, index)
    if record.exists():
        receipt = read_receipt(work, plan, index, plan_hash)
        if not output.is_file() or sha(output) != receipt['output_sha256']:
            raise ValueError(f'{name}: locked picture changed')
        print(f'{name}: already assembled')
        return receipt

    segments = [plain_path(work, work / 'tmp' / f"{p['id']}.mp4") for p in pieces]
    if output.exists() or any(segment.exists() for segment in segments):
        raise RuntimeError(f'{name} has partial output/tmp; preserve the evidence and inspect before retrying')
    rows = []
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
        validate_output(segment, plan, [piece], has_audio=False)
        rows.append({
            'id': piece['id'], 'tmp_path': str(segment), 'sha256': sha(segment), 'deleted': False,
            **{key: piece[key] for key in ('source_path', 'start', 'end', 'frames')},
        })
    compose_picture(work, plan, pieces, rows, output)
    validate_output(output, plan, pieces, has_audio=False)
    receipt = {
        'schema': RECEIPT_SCHEMA, 'clip': index, 'status': 'pending_deletion', 'pieces': rows,
        'assembly_piece_ids': [row['id'] for row in rows], 'plan_sha256': plan_hash,
        'output_path': str(output), 'output_sha256': sha(output),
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
    print(f'{name}: picture assembled; {len(rows)} segments used once', flush=True)
    return receipt


def picture_manifest(plan, plan_hash, receipts):
    clips = []
    for receipt in receipts:
        index = receipt['clip']
        frames = 0
        shots = []
        for piece in clip_pieces(plan, index):
            start = frames / plan['fps']
            frames += piece['frames']
            shots.append({
                'id': piece['id'], 'start_s': start, 'end_s': frames / plan['fps'],
                'source': piece['source'], 'source_start_s': piece['start'], 'source_end_s': piece['end'],
            })
        clips.append({
            'clip': index, 'picture_path': receipt['output_path'], 'picture_sha256': receipt['output_sha256'],
            'duration': frames / plan['fps'], 'frames': frames, 'shots': shots,
        })
    return {'schema': 'sj88.nonrepeat.picture_manifest.v1', 'plan_sha256': plan_hash, 'clips': clips}


def execute(args):
    work = args.work.resolve()
    with work_lock(work):
        plan, plan_hash = load_plan(work)
        verify_inputs(plan)
        if plain_path(work, work / 'final').exists():
            raise ValueError('batch already exported or final exists; use verify or a new work folder')
        if plan.get('workflow') != 'picture_first' and plan.get('assets'):
            raise ValueError('old voice-first plan; verify completed outputs or create a new picture-first plan')
        location = picture_location(plan)
        for name in ('tmp', location, 'ledger', 'logs'):
            plain_path(work, work / name).mkdir(exist_ok=True)
        receipts = [process_clip(work, plan, index, plan_hash) for index in range(1, plan['clips'] + 1)]
        save(plain_path(work, work / 'picture_manifest.json'), picture_manifest(plan, plan_hash, receipts))
    print('Picture ready. Review the locked cut and its shot timings before preparing narration.')
    return {'status': 'PASS', 'stage': location, 'clips_checked': plan['clips'], 'output_location': location}


def audio_duration(path):
    info = probe(path)
    audio = next((stream for stream in info['streams'] if stream['codec_type'] == 'audio'), None)
    if audio is None:
        raise ValueError(f'{Path(path).name}: missing audio stream')
    duration = float(audio.get('duration', info['format']['duration']))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f'{Path(path).name}: invalid audio duration')
    return duration


def validate_subtitle_timeline(path, duration):
    event_section = False
    fields = []
    cues = 0
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if line.startswith('['):
            event_section = line.casefold() == '[events]'
        if not event_section:
            continue
        kind, _, contents = line.partition(':')
        if kind.casefold() == 'format':
            fields = [col.strip().casefold() for col in contents.split(',')]
        elif kind.casefold() == 'dialogue':
            if not {'start', 'end'} <= set(fields):
                raise ValueError(f'{path.name}: subtitle Events format has no Start/End')
            cols = contents.split(',', len(fields) - 1)
            times = []
            for field in ('start', 'end'):
                hh, mm, ss = cols[fields.index(field)].split(':')
                times.append(int(hh) * 3600 + int(mm) * 60 + float(ss))
            if not 0 <= times[0] < times[1] <= duration + .01:
                raise ValueError(f'{path.name}: subtitle cue is outside the locked picture')
            cues += 1
    if cues == 0:
        raise ValueError(f'{path.name}: no subtitle Dialogue cues')


def read_assets(path, picture):
    manifest = json.loads(path.read_text(encoding='utf-8-sig'))
    required = {'cover', 'audio', 'subtitle_ass', 'picture_sha256'}
    clip_keys = {str(clip['clip']) for clip in picture['clips']}
    if not isinstance(manifest, dict) or set(manifest) != clip_keys:
        raise ValueError('assets manifest must contain exactly one entry per locked clip')
    result = {}
    for clip in picture['clips']:
        index = clip['clip']
        row = manifest[str(index)]
        if not isinstance(row, dict) or set(row) != required:
            raise ValueError(f'clip {index}: require cover, audio, subtitle_ass and picture_sha256')
        if row['picture_sha256'] != clip['picture_sha256']:
            raise ValueError(f'clip {index}: picture SHA-256 mismatch; prepare audio against the current picture')
        assets = {}
        for key in ('cover', 'audio', 'subtitle_ass'):
            assets[key] = str((path.parent / Path(row[key]).expanduser()).resolve(strict=True))
        duration = audio_duration(assets['audio'])
        if duration > clip['duration'] + .001:
            raise ValueError(f'clip {index}: audio is longer than the locked picture; revise the narration')
        validate_subtitle_timeline(Path(assets['subtitle_ass']), clip['duration'])
        result[index] = {
            **assets, 'picture_sha256': clip['picture_sha256'], 'audio_duration': duration,
            'asset_sha256': {key: sha(value) for key, value in assets.items()},
        }
    if len({row['asset_sha256']['cover'] for row in result.values()}) != len(result):
        raise ValueError('each clip must have a distinct cover file')
    return result


def finish_clip(work, plan, clip, asset, output):
    name = output.stem
    ass = plain_path(work, work / 'assets' / f'{name}.ass')
    shutil.copyfile(asset['subtitle_ass'], ass)
    cover_w = max(2, int(plan['width'] * .82) // 2 * 2)
    cover_h = max(2, int(plan['height'] * .22) // 2 * 2)
    filters = (
        f'[1:v]format=rgba,scale={cover_w}:{cover_h}:force_original_aspect_ratio=decrease:force_divisible_by=2[badge];'
        f"[0:v][badge]overlay=x=(W-w)/2:y={int(plan['height'] * .035)}:shortest=1:enable='lt(t,3)'[covered];"
        f'[covered]ass=assets/{name}.ass[finished]'
    )
    command = [
        'ffmpeg', '-v', 'error', '-xerror', '-n', '-i', clip['picture_path'],
        '-loop', '1', '-framerate', str(plan['fps']), '-i', asset['cover'], '-i', asset['audio'],
        '-filter_complex_threads', '1', '-filter_complex', filters, '-map', '[finished]', '-map', '2:a:0',
        '-c:v', plan['encoder'], '-pix_fmt', 'yuv420p', '-r', str(plan['fps']),
        '-c:a', 'aac', '-b:a', '192k', '-t', str(clip['duration']), '-movflags', '+faststart', str(output),
    ]
    run_cmd(command, work, plain_path(work, work / 'logs' / f'{name}_finish.log'))
    validate_output(output, plan, clip_pieces(plan, clip['clip']), has_audio=True)
    if abs(audio_duration(output) - asset['audio_duration']) > .05:
        raise ValueError(f'{name}: finished audio duration differs from supplied narration')
    for key, expected in asset['asset_sha256'].items():
        if sha(asset[key]) != expected:
            raise ValueError(f'{name}: {key} changed during finishing')
    return {
        'clip': clip['clip'], 'picture_sha256': clip['picture_sha256'], 'output_sha256': sha(output),
        'asset_sha256': asset['asset_sha256'], 'asset_audio_seconds': asset['audio_duration'],
    }


def finish(args):
    work = args.work.resolve()
    with work_lock(work):
        plan, plan_hash = load_plan(work)
        verify_inputs(plan)
        if not needs_finish(plan):
            raise ValueError('finish requires a new voiced picture-first plan; omit --picture-only')
        if any(plain_path(work, work / name).exists()
               for name in ('staging', 'final', 'finish_pending', 'finish.json')):
            raise ValueError('finish output or pending attempt exists; inspect the work folder before retrying')
        audit_batch(work, plan, plan_hash, 'picture')
        receipts = [read_receipt(work, plan, index, plan_hash) for index in range(1, plan['clips'] + 1)]
        manifest = picture_manifest(plan, plan_hash, receipts)
        assets = read_assets(args.assets.resolve(), manifest)
        pending = plain_path(work, work / 'finish_pending')
        pending.mkdir()
        plain_path(work, work / 'assets').mkdir(exist_ok=True)
        clips = [
            finish_clip(work, plan, clip, assets[clip['clip']], pending / f"clip_{clip['clip']:03d}.mp4")
            for clip in manifest['clips']
        ]
        result = {'schema': FINISH_SCHEMA, 'plan_sha256': plan_hash, 'clips': clips}
        save(plain_path(work, work / 'finish.json'), result)
        pending.rename(work / 'staging')
    print(f"Finish complete: {len(clips)} narrated clips staged for export.")
    return {'status': 'PASS', 'stage': 'staging', 'output_location': 'staging', 'clips_checked': len(clips)}


def read_finish(work, plan, plan_hash):
    path = plain_path(work, work / 'finish.json')
    if not path.is_file():
        raise ValueError('picture is ready; run finish with narration bound to picture_sha256 before export')
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema') != FINISH_SCHEMA or data.get('plan_sha256') != plan_hash:
        raise ValueError('finish receipt does not belong to this locked plan')
    clips = data['clips']
    if [clip.get('clip') for clip in clips] != list(range(1, plan['clips'] + 1)):
        raise ValueError('finish receipt has missing or duplicate clips')
    return {clip['clip']: clip for clip in clips}


def audit_batch(work, plan, plan_hash, location, *, legacy=False):
    folder = plain_path(work, work / location)
    names = {f'clip_{index:03d}.mp4' for index in range(1, plan['clips'] + 1)}
    if not folder.is_dir() or {path.name for path in folder.iterdir()} != names:
        raise ValueError(f'{location}: missing or unexpected output files')
    if any(plain_path(work, work / 'tmp').iterdir()):
        raise ValueError('tmp is not empty')
    unique_receipt_ids(work, plan)
    finished = read_finish(work, plan, plan_hash) if needs_finish(plan) and location != 'picture' else {}
    by_clip = []
    for index in range(1, plan['clips'] + 1):
        path = plain_path(work, folder / f'clip_{index:03d}.mp4')
        receipt = read_receipt(work, plan, index, plan_hash, legacy=legacy)
        final_receipt = finished.get(index, receipt)
        if sha(path) != final_receipt['output_sha256']:
            raise ValueError(f'{path.name}: output hash changed')
        expected_audio = None
        if finished:
            original = plain_path(work, Path(receipt['output_path']))
            if final_receipt['picture_sha256'] != receipt['output_sha256'] or sha(original) != receipt['output_sha256']:
                raise ValueError(f'{path.name}: finished narration is not bound to the locked picture')
            expected_audio = final_receipt['asset_audio_seconds']
        elif plan.get('assets'):
            expected_audio = audio_duration(plan['assets'][str(index)]['audio'])
        pieces = clip_pieces(plan, index)
        frames = validate_output(path, plan, pieces, has_audio=expected_audio is not None)
        checked = {
            'clip': index, 'actual_sha256': final_receipt['output_sha256'],
            'probed_frames': frames, 'segments_checked': len(pieces),
        }
        if expected_audio is not None:
            rendered_audio = audio_duration(path)
            if not math.isfinite(expected_audio) or abs(expected_audio - rendered_audio) > .05:
                raise ValueError(f'{path.name}: delivered audio duration differs from asset by over 0.05 seconds')
            checked.update(asset_audio_seconds=expected_audio, output_audio_seconds=rendered_audio)
        by_clip.append(checked)
    return {
        'status': 'LEGACY_PASS' if legacy else 'PASS',
        'mode': GATE_MODE, 'stage': 'legacy' if legacy else location, 'output_location': location,
        'clips_checked': len(by_clip), 'segments_checked': len(plan['pieces']),
        'source_overlap_pairs': 0, 'reused_segment_ids': [], 'clip_checks': by_clip,
        'export_ready': not legacy and location != 'picture',
    }


def export(args, checks=None, before_publish=None):
    work = args.work.resolve()
    with work_lock(work):
        plan, plan_hash = load_plan(work)
        verify_inputs(plan)
        staging = plain_path(work, work / 'staging')
        final = plain_path(work, work / 'final')
        if final.exists() and staging.exists():
            raise ValueError('both final and staging exist; refusing to overwrite')
        if needs_finish(plan) and not (final.exists() or staging.exists()):
            raise ValueError('run finish with narration bound to picture_sha256 before export')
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
        if legacy and plan.get('workflow') == 'picture_first':
            raise ValueError('--legacy is only for older final batches with unbound receipts')
        if final.exists() or legacy:
            location = 'final'
        else:
            location = 'staging' if staging.exists() else picture_location(plan)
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
                    checks[args.action] = {'run': execute, 'finish': finish, 'verify': verify}[args.action](args)
        except Exception as exc:
            error = str(exc)
            details = {'status': 'FAIL', 'error': error}
            if isinstance(exc, ReusedSegments):
                details['reused_segment_ids'] = exc.identifiers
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
    p.add_argument('--picture-only', action='store_true', help='allow a deliberate silent export without finish')
    for action in ('run', 'finish', 'export', 'verify'):
        command = sub.add_parser(action)
        command.add_argument('--work', type=Path, required=True)
        if action == 'finish':
            command.add_argument('--assets', type=Path, required=True,
                                 help='cover, narration, ASS subtitles and picture_sha256 for every clip')
        if action == 'verify':
            command.add_argument('--legacy', action='store_true', help='audit an older final batch without plan-bound receipts')
    run_cli(parser.parse_args())


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
