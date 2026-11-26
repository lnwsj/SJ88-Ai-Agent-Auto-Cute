"""Social Post Pack exporter, interactive HTML QA Gallery, Batch job discovery, and verified ZIP export."""
from __future__ import annotations

import csv
import hashlib
import html
import json
import os
from pathlib import Path
from typing import Any
import uuid
import zipfile

from .config import VIDEO_SUFFIXES


def write_social_pack(
    output_dir: Path,
    stem: str,
    social_pack: dict[str, Any] | None,
    *,
    product_name: str = "",
) -> dict[str, str] | None:
    """Write ready-to-post `<stem>_social.json` and copy-pasteable `<stem>_social.txt`."""
    if not social_pack:
        return None
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{stem}_social.json"
    txt_path = output_dir / f"{stem}_social.txt"

    payload = {"product_name": product_name, **social_pack}
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    hashtags = [h for h in (social_pack.get("hashtags") or []) if isinstance(h, str) and h.strip()]

    def _append_missing_tags(caption: str, sep: str = " ") -> str:
        cap = str(caption or "").strip()
        missing = [t for t in hashtags if t.lower() not in cap.lower()]
        return f"{cap}{sep}{' '.join(missing)}".strip() if missing else cap

    txt_lines = [
        f"=== {product_name or stem} ===",
        "",
        "[TikTok Caption]",
        _append_missing_tags(social_pack.get("tiktok_caption", ""), " "),
        "",
        "[Instagram Reels / Facebook Caption]",
        _append_missing_tags(social_pack.get("reels_caption", ""), "\n"),
        "",
        "[YouTube Shorts Title]",
        str(social_pack.get("youtube_title", "")).strip(),
        "",
        "[Pinned Comment CTA]",
        str(social_pack.get("pinned_comment_cta", "")).strip(),
        "",
    ]
    txt_path.write_text("\n".join(txt_lines), encoding="utf-8")
    return {"json": str(json_path), "txt": str(txt_path)}


def _rel_href(target: str | None, base_dir: Path) -> str:
    if not target:
        return ""
    try:
        return os.path.relpath(Path(target).resolve(), base_dir.resolve()).replace("\\", "/")
    except ValueError:
        return str(target).replace("\\", "/")


def generate_html_qa_gallery(manifest: dict[str, Any], html_path: Path) -> str:
    """Generate a self-contained dark-mode Studio HTML QA Gallery for instant visual & copy review."""
    html_path.parent.mkdir(parents=True, exist_ok=True)
    base_dir = html_path.parent
    outputs = manifest.get("outputs") or []
    passed_cnt = sum(1 for o in outputs if (o.get("qa") or {}).get("passed") is True)
    lufs_vals = [
        o["qa"]["audio"]["integrated_lufs"]
        for o in outputs
        if isinstance((o.get("qa") or {}).get("audio", {}).get("integrated_lufs"), (int, float))
    ]
    avg_lufs = f"{sum(lufs_vals) / len(lufs_vals):.1f} LUFS" if lufs_vals else "-"
    total_sec = manifest.get("total_elapsed_seconds", 0)

    cards_html: list[str] = []
    for idx, o in enumerate(outputs, 1):
        qa = o.get("qa") or {}
        audio = qa.get("audio") or {}
        cover = o.get("cover") or {}
        pl = cover.get("placement") or {}
        tts = o.get("tts") or {}
        pacing = o.get("pacing") or {}
        social = o.get("social_pack") or {}
        passed = qa.get("passed", True)
        badge_cls = "pass" if passed else "fail"
        badge_txt = "QA PASS" if passed else "QA NEEDS REVIEW"
        warns = qa.get("warnings") or []
        errs = qa.get("errors") or []

        mp4_href = _rel_href(o.get("final_mp4"), base_dir)
        sheet_href = _rel_href(qa.get("qa_sheet"), base_dir)
        thumb_href = _rel_href(o.get("thumbnail_jpg"), base_dir)
        cache_dir = str(o.get("cache_dir") or "").replace("\\", "/")
        restyle_cmd = (
            f'py -3.11 scripts/autocute.py restyle --cache "{cache_dir}" '
            f'--output "{str(base_dir).replace(chr(92), "/")}" --cover-style yellow_flash --sub-style yellow_pop'
            if cache_dir else ""
        )
        social_copy = f"{social.get('tiktok_caption', '')} {' '.join(social.get('hashtags') or [])}".strip()
        variant_tag = f" · Variant {o['variant_label']} ({o.get('variant_angle', '')})" if o.get("variant_label") else ""

        cards_html.append(f"""
        <section class="card">
          <div class="card-head">
            <div>
              <h2>#{idx} {html.escape(Path(str(o.get('final_mp4', 'clip'))).name)}{html.escape(variant_tag)}</h2>
              <div class="meta">
                <span>Product: <b>{html.escape(str(o.get('product_name') or '-'))}</b></span>
                <span>Cut: <b>{html.escape(str(o.get('cut_mode', '-')))}</b> ({len(o.get('cut_segments') or [])} shots)</span>
                <span>Platform: <b>{html.escape(str(o.get('platform', 'clean')))}</b></span>
                <span>Voice: <b>{html.escape(str(tts.get('voice', o.get('audio_mode', '-'))))}</b></span>
                <span>LUFS: <b>{audio.get('integrated_lufs', '-')}</b> / Peak: <b>{audio.get('true_peak_dbfs', '-')} dBFS</b></span>
                <span>Match: <b>{qa.get('pronunciation_similarity', '-')}</b></span>
                <span>Pacing: <b>{html.escape(str(pacing.get('strategy', 'natural')))}</b></span>
              </div>
            </div>
            <span class="badge {badge_cls}">{badge_txt}</span>
          </div>

          <div class="visuals">
            {f'<div class="thumb-box"><div class="lbl">9:16 Thumbnail</div><img src="{html.escape(thumb_href)}" alt="Thumbnail"/></div>' if thumb_href else ''}
            {f'<div class="sheet-box"><div class="lbl">5-Frame QA Contact Sheet</div><img src="{html.escape(sheet_href)}" alt="QA Sheet"/></div>' if sheet_href else ''}
          </div>

          <div class="grid2">
            <div class="panel">
              <div class="lbl">Display Script (Subtitles)</div>
              <p>{html.escape(str(o.get('display_script') or ''))}</p>
              <div class="lbl" style="margin-top:10px">Spoken TTS Script (Normalized)</div>
              <p class="dim">{html.escape(str(o.get('tts_script') or ''))}</p>
              <div class="lbl" style="margin-top:10px">Cover &amp; Callouts</div>
              <p class="dim">
                Cover: [{html.escape(str(cover.get('style', '-')))}] {html.escape(' / '.join(cover.get('lines') or []))}
                (pos={html.escape(str(pl.get('position', '-')))}, top={pl.get('top_percent', '-')}%, scale={pl.get('scale_factor', '-')})<br/>
                Callouts: {html.escape(', '.join(c.get('text', '') for c in (o.get('visual_callouts') or [])) or '-')}
              </p>
            </div>
            <div class="panel">
              <div class="lbl">Ready-to-Post Social Caption</div>
              <pre id="soc-{idx}">{html.escape(social_copy or '-')}</pre>
              <button class="btn" onclick="copyText('soc-{idx}', this)">Copy Social Caption</button>
              {f'<div class="lbl" style="margin-top:12px">Instant 3s Restyle Command (0 API calls)</div><pre id="cmd-{idx}">{html.escape(restyle_cmd)}</pre><button class="btn" onclick="copyText(&#39;cmd-{idx}&#39;, this)">Copy Restyle Command</button>' if restyle_cmd else ''}
              <div class="lbl" style="margin-top:12px">Files &amp; QA Notes</div>
              <p class="dim">
                <a href="{html.escape(mp4_href)}">Open MP4</a>
                {f' · Errors: {html.escape(", ".join(errs))}' if errs else ''}
                {f' · Warnings: {html.escape(", ".join(warns))}' if warns else ' · Zero warnings'}
              </p>
            </div>
          </div>
        </section>
        """)

    doc = f"""<!DOCTYPE html>
<html lang="th">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>SJ88 AutoCute v3 — QA Gallery Report</title>
  <style>
    :root {{ --bg:#0d1117; --card:#161b22; --panel:#0f141c; --border:#30363d; --fg:#e6edf3; --dim:#8b949e; --accent:#ff5a5f; --ok:#2ea043; --warn:#d29922; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; padding:24px; background:var(--bg); color:var(--fg); font-family:"Segoe UI",Tahoma,sans-serif; line-height:1.5; }}
    .wrap {{ max-width:1440px; margin:0 auto; }}
    header {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:16px; border-bottom:1px solid var(--border); padding-bottom:16px; margin-bottom:24px; }}
    h1 {{ margin:0; font-size:24px; }}
    .stats {{ display:flex; gap:12px; flex-wrap:wrap; }}
    .stat {{ background:var(--card); border:1px solid var(--border); padding:8px 14px; border-radius:10px; font-size:13px; }}
    .stat b {{ color:#fff; font-size:15px; }}
    .card {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:18px; margin-bottom:22px; }}
    .card-head {{ display:flex; justify-content:space-between; align-items:flex-start; gap:12px; margin-bottom:14px; }}
    .card-head h2 {{ margin:0 0 6px; font-size:18px; }}
    .meta {{ display:flex; flex-wrap:wrap; gap:10px 16px; font-size:12.5px; color:var(--dim); }}
    .meta b {{ color:var(--fg); }}
    .badge {{ padding:5px 12px; border-radius:999px; font-weight:700; font-size:12px; white-space:nowrap; }}
    .badge.pass {{ background:rgba(46,160,67,.18); color:#56d364; border:1px solid #2ea043; }}
    .badge.fail {{ background:rgba(248,81,73,.18); color:#ff7b72; border:1px solid #f85149; }}
    .visuals {{ display:grid; grid-template-columns:180px 1fr; gap:14px; align-items:start; margin-bottom:14px; }}
    .visuals img {{ width:100%; border-radius:8px; border:1px solid var(--border); display:block; }}
    .grid2 {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; }}
    .panel {{ background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:12px 14px; }}
    .lbl {{ font-size:11px; text-transform:uppercase; letter-spacing:.06em; color:var(--dim); margin-bottom:4px; }}
    p {{ margin:0; font-size:13.5px; }}
    p.dim {{ color:#b1bac4; font-size:12.5px; }}
    pre {{ margin:4px 0 8px; padding:8px 10px; background:#090d13; border:1px solid var(--border); border-radius:6px; white-space:pre-wrap; word-break:break-word; font-size:12px; color:#d2a8ff; }}
    .btn {{ background:#21262d; color:#f0f6fc; border:1px solid var(--border); border-radius:6px; padding:5px 10px; cursor:pointer; font-size:12px; }}
    .btn:hover {{ background:#30363d; }}
    a {{ color:#58a6ff; text-decoration:none; }}
    @media (max-width:900px) {{ .visuals, .grid2 {{ grid-template-columns:1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>SJ88 AutoCute v3 — Studio QA Gallery</h1>
        <div class="meta">Powered by Voice8 Pipeline + Google TTS 3.8 (gemini-3.8-flash-tts)</div>
      </div>
      <div class="stats">
        <div class="stat">Clips: <b>{len(outputs)}</b></div>
        <div class="stat">QA Passed: <b>{passed_cnt}/{len(outputs)}</b></div>
        <div class="stat">Avg Loudness: <b>{avg_lufs}</b></div>
        <div class="stat">Runtime: <b>{total_sec}s</b></div>
      </div>
    </header>
    {''.join(cards_html)}
  </div>
  <script>
    function copyText(id, btn) {{
      const el = document.getElementById(id);
      if (!el) return;
      navigator.clipboard.writeText(el.innerText).then(() => {{
        const orig = btn.innerText; btn.innerText = 'Copied!';
        setTimeout(() => btn.innerText = orig, 1400);
      }});
    }}
  </script>
</body>
</html>
"""
    html_path.write_text(doc, encoding="utf-8")
    return str(html_path)


def _sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def export_deliverable_zip(manifest: dict[str, Any], zip_path: Path) -> dict[str, Any]:
    """Package rendered MP4s, thumbnails, social packs, SRTs, HTML gallery, and SHA256SUMS into a verified ZIP."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    files_to_pack: list[Path] = []
    seen: set[Path] = set()

    def add(p_raw: str | None) -> None:
        if not p_raw:
            return
        p = Path(p_raw)
        if p.is_file() and p.resolve() not in seen:
            seen.add(p.resolve())
            files_to_pack.append(p)

    add(manifest.get("manifest_path"))
    add(manifest.get("html_report"))
    for o in manifest.get("outputs") or []:
        add(o.get("final_mp4"))
        add(o.get("thumbnail_jpg"))
        add(o.get("timeline_json"))
        add(o.get("subtitles_srt"))
        add(o.get("script_txt"))
        qa = o.get("qa") or {}
        add(qa.get("qa_sheet"))
        sp_files = o.get("social_files") or {}
        add(sp_files.get("txt"))
        add(sp_files.get("json"))

    checksum_lines = [f"{_sha256_path(p)}  {p.name}" for p in files_to_pack]
    tmp_zip = zip_path.with_name(f".{zip_path.stem}.{uuid.uuid4().hex[:8]}.tmp.zip")
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for p in files_to_pack:
                zf.write(p, arcname=p.name)
            zf.writestr("SHA256SUMS.txt", "\n".join(checksum_lines) + "\n")
        os.replace(tmp_zip, zip_path)
    finally:
        tmp_zip.unlink(missing_ok=True)

    return {
        "zip_path": str(zip_path),
        "zip_sha256": _sha256_path(zip_path),
        "files_packed": len(files_to_pack) + 1,
        "bytes": zip_path.stat().st_size,
    }


def discover_batch_jobs(source: Path) -> list[dict[str, Any]]:
    """Discover independent product jobs from a CSV/JSON manifest or a directory of videos/subfolders."""
    p = Path(source)
    if not p.exists():
        raise FileNotFoundError(f"ไม่พบอินพุต batch: {p}")

    if p.is_file():
        suf = p.suffix.lower()
        if suf == ".json":
            raw = json.loads(p.read_text(encoding="utf-8"))
            items = raw.get("jobs", raw) if isinstance(raw, dict) else raw
            if not isinstance(items, list):
                raise ValueError("ไฟล์ batch JSON ต้องเป็น list หรือมีคีย์ jobs")
            return [dict(item) for item in items if isinstance(item, dict) and item.get("input")]
        if suf == ".csv":
            jobs: list[dict[str, Any]] = []
            with p.open("r", encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    clean = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
                    if clean.get("input"):
                        jobs.append(clean)
            return jobs
        if suf in VIDEO_SUFFIXES:
            return [{"input": str(p)}]
        raise ValueError(f"ไม่รองรับไฟล์ batch: {p.name} (รองรับโฟลเดอร์, .csv, .json, หรือวิดีโอ)")

    # Directory mode: each root video file is 1 independent job; each subfolder containing videos is 1 product job
    jobs = []
    for child in sorted(p.iterdir()):
        if child.is_file() and child.suffix.lower() in VIDEO_SUFFIXES:
            jobs.append({"input": str(child), "name": child.stem})
        elif child.is_dir() and not child.name.startswith("."):
            vids = sorted(v for v in child.iterdir() if v.is_file() and v.suffix.lower() in VIDEO_SUFFIXES)
            if vids:
                jobs.append({"input": str(child), "name": child.name})
    if not jobs:
        raise FileNotFoundError(f"ไม่พบวิดีโอหรือโฟลเดอร์สินค้าใน {p}")
    return jobs
