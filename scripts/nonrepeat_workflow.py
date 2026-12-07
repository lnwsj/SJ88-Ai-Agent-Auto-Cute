#!/usr/bin/env python3
"""Build a batch of videos from non-overlapping source ranges, used once per run."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

EXTENSIONS = {'.mp4', '.mov', '.mkv', '.m4v', '.avi', '.webm'}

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
    if args.clips < 1 or args.shots < 1 or args.fps < 1 or args.seconds <= 0 or args.guard < 0.1:
        raise ValueError('clips/shots/fps/seconds must be positive; guard must be at least 0.1 seconds')
    if args.width < 2 or args.height < 2 or args.width % 2 or args.height % 2: raise ValueError('width/height must be even positive numbers')
    if work.exists() and any(work.iterdir()): raise ValueError('work folder must be new or empty')
    files = sorted((p.resolve() for p in source.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS), key=lambda p: p.name.casefold())
    if len(files) < args.shots: raise ValueError(f'need at least {args.shots} different source files per clip; found {len(files)}')
    sources = []
    for p in files:
        info = probe(p)
        if not any(s.get('codec_type') == 'video' for s in info['streams']): continue
        sources.append({'path':str(p),'name':p.name,'sha256':sha(p),'duration':float(info['format']['duration'])})
    if len({x['sha256'] for x in sources}) != len(sources): raise ValueError('identical source files detected; remove duplicates from input')
    if len(sources) < args.shots: raise ValueError('not enough video files with video streams')
    frames = max(1, round(args.seconds * args.fps)); sec = frames / args.fps
    cursors = {x['path']:0.5 for x in sources}; pieces = []
    for clip in range(1, args.clips+1):
        used = set()
        for shot in range(1, args.shots+1):
            eligible = [x for x in sources if x['path'] not in used and cursors[x['path']] + sec <= x['duration'] - 0.5]
            if not eligible: raise ValueError(f'insufficient non-overlapping footage at clip {clip}, shot {shot}; reduce counts or add footage')
            # Consume the file with most available time; rotate equal ties between clips.
            rank = {x['path']:(i-clip) % len(sources) for i,x in enumerate(sources)}
            item = min(eligible,key=lambda x:(-(x['duration']-cursors[x['path']]), rank[x['path']]))
            start = round(cursors[item['path']],6); end = round(start+sec,6);used.add(item['path'])
            pieces.append({'id':f'c{clip:03d}_s{shot:03d}','clip':clip,'shot':shot,'source':item['name'],'source_path':item['path'],'start':start,'end':end,'frames':frames,'duration':sec})
            cursors[item['path']] = end + args.guard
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
        for i in range(1,args.clips+1):
            info=probe(manifest[str(i)]['audio']);
            if not any(x.get('codec_type')=='audio' for x in info['streams']): raise ValueError(f'clip {i} asset has no audio stream')
            if float(info['format']['duration']) > args.shots*sec+0.02: raise ValueError(f'clip {i} audio is longer than the montage; increase shot duration/count to avoid cutting CTA')
    plan={'schema':'sj88.nonrepeat.v1','input':str(source),'work':str(work),'fps':args.fps,'width':args.width,'height':args.height,'encoder':args.encoder,'guard_seconds':args.guard,'clips':args.clips,'shots_per_clip':args.shots,'sources':sources,'pieces':pieces,'assets':manifest,'asset_hashes':asset_hashes}
    verify_plan(plan)
    work.mkdir(parents=True,exist_ok=True);save(work/'plan.json',plan)
    print(f"Plan saved: {len(sources)} files, {len(pieces)} non-overlapping pieces; {work/'plan.json'}")

def verify_plan(plan):
    pieces=plan['pieces']; ids=[p['id'] for p in pieces]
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
    for a in pieces:
        for b in pieces:
            if a['id']>=b['id'] or a['source_path']!=b['source_path']: continue
            if max(a['start'],b['start']) < min(a['end'],b['end']) + plan['guard_seconds'] - .000002: raise ValueError('overlap or missing guard')

def execute(args):
    work=args.work.resolve(); plan=json.loads((work/'plan.json').read_text(encoding='utf-8'));verify_plan(plan)
    if Path(plan['work']).resolve()!=work: raise ValueError('plan belongs to another work folder')
    lock=work/'.running.lock'
    try: fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    except FileExistsError: raise RuntimeError('work is locked; inspect the previous process before removing lock')
    os.close(fd)
    try:
        for source in plan['sources']:
            if sha(source['path'])!=source['sha256']: raise ValueError(f"source changed: {source['name']}")
        if plan['assets']:
            for number,row in plan['assets'].items():
                for key,path in row.items():
                    if sha(path)!=plan['asset_hashes'][number][key]:raise ValueError(f'asset changed: clip {number} {key}')
        for d in ('tmp','final','ledger','logs','assets'):
            folder=work/d
            if folder.is_symlink():raise ValueError(f'work directory is a symlink: {folder}')
            folder.mkdir(exist_ok=True)
        for i in range(1,plan['clips']+1): process_clip(work,plan,i)
    finally: lock.unlink(missing_ok=True)
    print('Batch complete. Run verify to check the ledger and files.')

def process_clip(work,plan,i):
    name=f'clip_{i:03d}'; record=work/'ledger'/f'{name}.json';output=work/'final'/f'{name}.mp4';pieces=[x for x in plan['pieces'] if x['clip']==i];tmp=(work/'tmp').resolve()
    if record.exists():
        data=json.loads(record.read_text(encoding='utf-8'))
        rows=data.get('pieces',[])
        matched=[x.get('id') for x in rows]==[x['id'] for x in pieces]
        safe=all(x.get('deleted') is True and Path(x['tmp_path']).resolve()==tmp/(x['id']+'.mp4') and not Path(x['tmp_path']).exists() for x in rows)
        if data.get('status')=='complete' and matched and safe and Path(data.get('output_path','')).resolve()==output.resolve() and output.is_file() and sha(output)==data['output_sha256']: print(f'{name}: already complete');return
        raise RuntimeError(f'{name} has incomplete ledger; inspect before continuing')
    if output.exists() or any((tmp/(p['id']+'.mp4')).exists() for p in pieces): raise RuntimeError(f'{name} has partial output/tmp; inspect before continuing')
    rows=[]
    for p in pieces:
        segment=tmp/(p['id']+'.mp4')
        vf=f"fps={plan['fps']},scale={plan['width']}:{plan['height']}:force_original_aspect_ratio=increase,crop={plan['width']}:{plan['height']},setsar=1"
        cmd=['ffmpeg','-v','error','-n','-ss',str(p['start']),'-i',p['source_path'],'-an','-vf',vf,'-frames:v',str(p['frames']),'-c:v',plan['encoder'],'-pix_fmt','yuv420p',str(segment)]
        run_cmd(cmd,work,work/'logs'/f"{p['id']}.log")
        v=next(x for x in probe(segment)['streams'] if x['codec_type']=='video')
        if int(v.get('nb_frames',-1))!=p['frames']: raise RuntimeError(f"wrong frame count: {p['id']}")
        rows.append({'id':p['id'],'tmp_path':str(segment),'sha256':sha(segment),'deleted':False})
    inputs=[]
    for r in rows:inputs+=['-i',r['tmp_path']]
    flt=[f'[{j}:v]setpts=PTS-STARTPTS[v{j}]' for j in range(len(rows))]
    flt+=[''.join(f'[v{j}]' for j in range(len(rows)))+f'concat=n={len(rows)}:v=1:a=0[base]']
    assets=plan['assets'];video='base';audio=[]
    if assets:
        asset=assets[str(i)]; n=len(rows); inputs+=['-loop','1','-framerate',str(plan['fps']),'-i',asset['cover'],'-i',asset['audio']]
        import shutil
        ass=work/'assets'/f'{name}.ass';shutil.copyfile(asset['subtitle_ass'],ass)
        flt+=[f'[{n}:v]format=rgba,scale={int(plan["width"]*.82)//2*2}:{int(plan["height"]*.22)//2*2}:force_original_aspect_ratio=decrease:force_divisible_by=2[badge]',f"[base][badge]overlay=x=(W-w)/2:y={int(plan['height']*.035)}:shortest=1:enable='lt(t,3)'[covered]",f'[covered]ass=assets/{name}.ass[finished]'];video='finished';audio=['-map',f'{n+1}:a:0','-c:a','aac','-b:a','192k']
    duration=sum(p['frames'] for p in pieces)/plan['fps']
    cmd=['ffmpeg','-v','error','-n',*inputs,'-filter_complex_threads','1','-filter_complex',';'.join(flt),'-map',f'[{video}]',*audio,'-c:v',plan['encoder'],'-pix_fmt','yuv420p','-t',str(duration),'-movflags','+faststart',str(output)]
    run_cmd(cmd,work,work/'logs'/f'{name}.log');streams=probe(output)['streams'];v=next(x for x in streams if x['codec_type']=='video')
    if int(v.get('nb_frames',-1))!=sum(p['frames'] for p in pieces): raise RuntimeError(f'{name} has incorrect output frame count')
    if assets and not any(x['codec_type']=='audio' for x in streams):raise RuntimeError(f'{name} has no audio')
    data={'clip':i,'status':'pending_deletion','pieces':rows,'output_path':str(output),'output_sha256':sha(output)};save(record,data)
    for row in rows:
        path=Path(row['tmp_path'])
        if path.is_symlink() or path.resolve().parent!=tmp or path.name!=row['id']+'.mp4' or sha(path)!=row['sha256']:raise RuntimeError('unsafe or modified tmp file')
        path.unlink();row['deleted']=True;save(record,data)
    data['status']='complete';save(record,data);print(f'{name}: {len(rows)} pieces used and deleted',flush=True)

def verify(args):
    work=args.work.resolve();plan=json.loads((work/'plan.json').read_text(encoding='utf-8'));verify_plan(plan);ids=[]
    if Path(plan['work']).resolve()!=work:raise ValueError('plan belongs to another work folder')
    for source in plan['sources']:
        if sha(source['path'])!=source['sha256']:raise ValueError(f"source changed: {source['name']}")
    for i in range(1,plan['clips']+1):
        row=json.loads((work/'ledger'/f'clip_{i:03d}.json').read_text(encoding='utf-8'));expected=[p['id'] for p in plan['pieces'] if p['clip']==i]
        if row['status']!='complete' or [x['id'] for x in row['pieces']]!=expected:raise ValueError(f'ledger mismatch clip {i}')
        if Path(row['output_path']).resolve()!=(work/'final'/f'clip_{i:03d}.mp4').resolve() or not Path(row['output_path']).is_file() or sha(row['output_path'])!=row['output_sha256']:raise ValueError(f'output changed clip {i}')
        for p in row['pieces']:
            if Path(p['tmp_path']).resolve()!=(work/'tmp'/f"{p['id']}.mp4").resolve() or not p['deleted'] or Path(p['tmp_path']).exists(): raise ValueError(f"piece not deleted: {p['id']}")
            ids.append(p['id'])
    if len(ids)!=len(set(ids)):raise ValueError('piece used more than once')
    leftovers=list((work/'tmp').iterdir())
    if leftovers:raise ValueError(f'tmp is not empty: {leftovers}')
    print(f"PASS: {plan['clips']} outputs, {len(ids)} pieces, no source-time overlaps, all used pieces removed. Visual similarity across source files was not checked.")

def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('plan');p.add_argument('--input',type=Path,required=True);p.add_argument('--work',type=Path,required=True);p.add_argument('--clips',type=int,required=True);p.add_argument('--shots',type=int,default=10);p.add_argument('--seconds',type=float,default=1.0,help='seconds per shot');p.add_argument('--fps',type=int,default=30);p.add_argument('--guard',type=float,default=.2);p.add_argument('--width',type=int,default=1080);p.add_argument('--height',type=int,default=1920);p.add_argument('--encoder',default='libx264');p.add_argument('--assets',type=Path,help='JSON manifest mapping clip numbers to cover/audio/subtitle_ass')
    for action in ('run','verify'):
        q=sub.add_parser(action);q.add_argument('--work',type=Path,required=True)
    args=parser.parse_args();{'plan':make_plan,'run':execute,'verify':verify}[args.action](args)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,KeyError,subprocess.CalledProcessError) as e:print(f'ERROR: {e}',file=sys.stderr);sys.exit(1)
