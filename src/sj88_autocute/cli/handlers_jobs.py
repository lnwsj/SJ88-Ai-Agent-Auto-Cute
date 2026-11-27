"""CLI commands that run the pipeline: clip-highlights, watch, batch, draft, render, translate."""
from __future__ import annotations

import json
from pathlib import Path

from ..highlights import run_clip_highlights
from ..pipeline import run_autocute, run_batch, run_draft, run_translate, run_watch


def _cmd_clip_highlights(args, cfg) -> int:
    """Long-video viral highlight clipper (`clip-highlights`)."""

    res = run_clip_highlights(
        cfg, count=args.highlights, min_sec=args.hl_min, max_sec=args.hl_max, source_lang=args.source_lang,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"OK [clip-highlights] — ตัดได้ {len(res['outputs'])} ไฮไลท์ใน {res['total_elapsed_seconds']}s")
        for o in res["outputs"]:
            hl = o.get("highlight") or {}
            print(f"  MP4: {o['final_mp4']}  (score={hl.get('viral_score')}, {hl.get('start')}..{hl.get('end')}s, {hl.get('title')})")
        if res.get("html_report"):
            print(f"  Gallery: {res['html_report']}")
        print(f"  Manifest: {res['manifest_path']}")
    return 0


def _cmd_watch(args, cfg) -> int:
    """Inbox folder daemon (`watch`)."""

    res = run_watch(cfg, Path(args.inbox), Path(args.output), interval=args.interval, once=args.once)
    print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else
          f"OK [watch] — processed_now={len(res['processed_now'])} total_tracked={res['total_tracked']}")
    return 0


def _cmd_batch(args, cfg) -> int:
    """Resumable batch factory (`batch`)."""

    res = run_batch(cfg, Path(args.input), resume=args.resume, export_zip=args.zip)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"OK [batch] — {res['jobs_total']} jobs (resumed={res['jobs_resumed']}, failed={res['jobs_failed']}, outputs={len(res['outputs'])}) ใน {res['total_elapsed_seconds']}s")
        if res.get("html_report"):
            print(f"  Gallery:  {res['html_report']}")
        if res.get("zip_export"):
            print(f"  ZIP:      {res['zip_export']['zip_path']}")
        print(f"  Manifest: {res['manifest_path']}")
    return 0 if res["ok"] else 1


def _cmd_draft(args, cfg) -> int:
    """Vision-only draft with cover preview (`draft`)."""

    draft = run_draft(cfg)
    if args.json:
        print(json.dumps(draft, ensure_ascii=False, indent=2))
    else:
        print(f"OK [draft] — เสร็จใน {draft['elapsed_seconds']}s (0 TTS, photo_mode={draft['photo_mode']}, platform={draft['platform']})")
        print(f"  Draft:   {draft['draft_path']}")
        print(f"  Preview: {draft['cover_preview_jpg']}")
        print(f"  Display: {draft['display_script']}")
        print(f"  Cover:   [{' / '.join(draft['cover_lines'])}]")
    return 0


def _cmd_render(args, cfg) -> int:
    """Full render (default command) or cross-language dubbing (`translate`)."""

    manifest = run_translate(cfg, source_lang=args.source_lang) if args.command == "translate" else run_autocute(cfg)
    if args.json:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        tag = "translate" if args.command == "translate" else "render"
        print(f"OK [{tag}] — เสร็จใน {manifest['total_elapsed_seconds']}s ({len(manifest['outputs'])} คลิป)")
        for out in manifest["outputs"]:
            print(f"  MP4:     {out['final_mp4']} ({out.get('cut_mode', '-')}, {len(out.get('cut_segments') or [])} shots, platform={out.get('platform')}, aspect={out.get('aspect', '9:16')})")
            if out.get("voice_wav"):
                pacing_s = (out.get("pacing") or {}).get("strategy", "reused")
                sfx_u = (out.get("sfx") or {}).get("sfx_used", False)
                print(f"  Audio:   {out['voice_wav']} ({(out.get('tts') or {}).get('voice', '-')}, master={out.get('audio_master', '-')}, pacing={pacing_s}, sfx={sfx_u})")
            if out.get("compliance"):
                comp = out["compliance"]
                print(f"  Comply:  profile={comp.get('profile')} passed={comp.get('passed')} blockers={comp.get('blocker_count', 0)} warnings={comp.get('warning_count', 0)}")
            if out.get("timeline_json"):
                print(f"  Timeline:{out['timeline_json']}")
            if out.get("branding", {}).get("end_card", {}).get("applied"):
                print(f"  CTA:     {out['branding']['end_card']['cta_text']} ({out['branding']['end_card']['duration_seconds']}s)")
            qa = out.get("qa") or {}
            if not qa.get("skipped"):
                print(f"  QA:      passed={qa.get('passed')} sim={qa.get('pronunciation_similarity')} LUFS={qa.get('audio', {}).get('integrated_lufs')} warnings={qa.get('warnings')} sheet={qa.get('qa_sheet')}")
        if manifest.get("html_report"):
            print(f"  Gallery: {manifest['html_report']}")
        if manifest.get("zip_export"):
            print(f"  ZIP:     {manifest['zip_export']['zip_path']}")
        print(f"  Manifest: {manifest['manifest_path']}")
    return 0
