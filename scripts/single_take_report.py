"""Reports and real Browser UI + Google API verification for the single-take CLI."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np

from scripts.autocute_workflow import atomic_json, canonical_hash
from scripts.qa_picture_first_voice import STAGES, body_sha, text_sha
from sj88_autocute.google_tts_38 import INTERACTIONS_ENDPOINT
from sj88_autocute.locked_voice import body_hash, read, sha_file
from sj88_autocute.single_take_media import HEIGHT, TIMESCALE, WIDTH, ffmpeg, still


def relative(path, report):
    return path.relative_to(report).as_posix()


def report_structure(report):
    for dirname in ("screenshots", "api", "pairs", "logs", "media"):
        (report / dirname).mkdir(parents=True, exist_ok=True)


def screenshot_paths(binding, report):
    paths = binding["screenshots"]
    hashes = binding["screenshot_sha256"]
    if len(paths) != len(STAGES) or len(set(paths)) != len(STAGES):
        raise ValueError("Five separate browser states are required")
    for stage, path in zip(STAGES, paths):
        actual = (report / path).resolve()
        if (
            actual.parent != report / "screenshots"
            or stage not in actual.stem
            or actual.suffix != ".png"
            or sha_file(actual) != hashes[path]
        ):
            raise ValueError(f"Missing or mismatched screenshot: {stage}")
    return paths


def paired_audio(work, report, pair, plan=None):
    root = report / "api" / pair
    binding = read(report / "pairs" / f"{pair}__binding.json")
    if binding["pair_id"] != pair or binding["pair_verdict"] != "PASS":
        raise ValueError(f"Google/UI pair is incomplete or failed: {pair}")
    screenshot_paths(binding, report)
    for role in ("request", "response", "timing"):
        if binding[f"{role}_file"] != f"api/{pair}/{role}.json":
            raise ValueError(f"Unexpected {role} path in {pair}")
    request, response, timing = [
        read(root / f"{role}.json") for role in ("request", "response", "timing")
    ]
    ui = read(root / "ui_request.json")["body"]
    visible = read(root / "browser_result.json")
    start = read(root / "browser_start.json")
    raw = work / "api" / pair / "provider.wav"
    body = request["body"]
    speech = body["input"]
    model = body["model"]
    if (
        not all(
            x["request_id"] == x["pair_id"] == pair for x in (request, response, timing)
        )
        or ui["pair_id"] != pair
        or binding["request_ids"] != [pair] * 5
        or not binding["request_id_match"]
        or not binding["mode_text_hash_match"]
        or not all(binding["checks"].values())
        or not ui["body"] == visible["visible_input"]["body"] == body
        or not request["spoken_text"]
        == ui["spoken_text"]
        == visible["visible_input"]["spoken_text"]
        or not text_sha(request["spoken_text"]) == binding["ui_spoken_sha256"]
        or not request["picture_sha256"]
        == ui["picture_sha256"]
        == binding["picture_sha256"]
        or not body_sha(body)
        == binding["actual_body_sha256"]
        == binding["expected_body_sha256"]
        or not body_hash(body) == request["body_sha256"] == response["body_sha256"]
        or request["provider"] != binding["provider"]
        or request["provider"] != "google"
        or request["url"] != INTERACTIONS_ENDPOINT
        or request["mode"] != "gemini_38"
        or model != binding["model"]
        or model not in ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")
        or not model == response["body"]["model"] == visible["visible_input"]["model"]
        or len(speech) != 1
        or speech[0]["type"] != "user_input"
        or len(speech[0]["content"]) != 1
        or speech[0]["content"][0]["type"] != "text"
        or body["store"] is not False
        or body["response_format"]
        != {"type": "audio", "mime_type": "audio/wav", "sample_rate": 24000}
        or body["generation_config"]["speech_config"] != [{"voice": binding["voice"]}]
        or start["status"] != 202
        or response["http_status"] != 200
        or response["body"]["status"] != "completed"
        or timing["elapsed_seconds"] <= 0
        or not request["headers"]["x-goog-api-key"] == "[REDACTED]"
    ):
        raise ValueError(f"Browser, Google request, and response differ: {pair}")
    upstream = [
        item["data"]["sha256"]
        for step in response["body"]["steps"]
        if step["type"] == "model_output"
        for item in step["content"]
        if item["type"] == "audio"
    ]
    digest = sha_file(raw)
    if (
        upstream != [digest]
        or response["wav_sha256"] != digest
        or binding["wav_sha256"] != digest
        or visible["wav"]["sha256"] != digest
    ):
        raise ValueError(
            f"Google response WAV does not match the audio played in the browser: {pair}"
        )
    if plan is not None and (
        plan["body"] != body or plan["picture_sha256"] != binding["picture_sha256"]
    ):
        raise ValueError(
            f"Attempt {pair} used a different script, voice, or picture. Choose a new --attempt."
        )
    return raw, binding


def _sample(path, t, crop):
    return np.frombuffer(
        ffmpeg(
            [
                "-ss",
                f"{t:.6f}",
                "-threads",
                "2",
                "-i",
                str(path),
                "-an",
                "-vf",
                f"{crop},scale=216:-2,format=gray",
                "-frames:v",
                "1",
                "-threads:v",
                "1",
                "-f",
                "rawvideo",
                "pipe:1",
            ]
        ),
        dtype=np.uint8,
    )


def _visual_review(result, cues, report):
    path = Path(result["final"])
    picture = Path(result["picture"])
    head = min(0.6, result["title_layout"]["ends_at_s"] * 0.55)
    last = (cues[-1]["start"] + cues[-1]["end"]) / 2
    sections = [
        ("title", head, "crop=960:300:60:115"),
        ("cta", last, "crop=930:380:15:1170"),
    ]
    deltas = {}
    for label, t, crop in sections:
        a, b = (_sample(f, t, crop) for f in (path, picture))
        if len(a) != len(b) or len(a) == 0:
            raise ValueError("Output frame could not be compared to the locked picture")
        deltas[label] = round(float(np.abs(a.astype(np.int16) - b).mean()), 4)
        if deltas[label] < 1.7:
            raise ValueError(f"{label} missing or difficult to see on the actual frame")

    # Frame order is checked with full presentation timestamps and the content
    # of the center band, away from both title and captions.
    def center_media(f):
        raw = ffmpeg(
            [
                "-threads",
                "2",
                "-i",
                str(f),
                "-an",
                "-vf",
                "crop=1080:480:0:480,scale=96:48:flags=area,format=gray",
                "-threads:v",
                "1",
                "-fps_mode:v",
                "passthrough",
                "-enc_time_base:v",
                f"1:{TIMESCALE}",
                "-f",
                "rawvideo",
                "pipe:1",
            ]
        )
        return np.frombuffer(raw, np.uint8).reshape(-1, 96 * 48)

    a, b = (center_media(f) for f in (path, picture))
    if a.shape != b.shape or len(a) != result["timeline"]["output_frames"]:
        raise ValueError("Frame count differs in full decode")
    if (score := float(np.abs(a.astype(np.int16) - b).mean(axis=1).max())) > 6:
        raise ValueError(f"Center of frame differs from locked picture by {score:.2f}")
    snaps = {}
    tag = result["pair_id"] + "_" + result["recipe_sha256"][:10]
    for label, t in (
        ("opening", head),
        ("middle", result["seconds"] / 2),
        ("cta", last),
    ):
        dest = report / "media" / f"{tag}_{label}.jpg"
        still(path, t, dest)
        snaps[label] = relative(dest, report)
    return {
        "center_max_frame_mae": round(score, 4),
        "title_visible_early": True,
        "image_delta": deltas,
        "frames": snaps,
    }


def final_review(result, report, *, cues=None, browser_channel="chrome"):
    """Check or capture actual MP4 playback and verify its bound screenshot."""
    final = Path(result["final"])
    if cues is None:
        player = result.get("playback", {})
        pictures = result.get("visual", {}).get("frames", {})
        assets = final.parent
        return (
            player.get("passed") is True
            and final.is_file()
            and sha_file(final) == result["sha256"]
            and sha_file(report / player["screenshot"]) == player["screenshot_sha256"]
            and player["sha256"] == result["sha256"]
            and player["pair_id"] == result["pair_id"]
            and result["cta"]["passed"]
            and result["visual"]["title_visible_early"]
            and all((report / p).is_file() for p in pictures.values())
            and len(pictures) == 3
            and sha_file(assets / "voice.wav") == result["master_sha256"]
            and sha_file(assets / "cta.wav") == result["cta_wav_sha256"]
            and sha_file(assets / "subtitles.srt") == result["srt_sha256"]
            and sha_file(assets / "subtitles.ass") == result["ass_sha256"]
        )
    result["visual"] = _visual_review(result, cues, report)
    from playwright.sync_api import sync_playwright

    tag = result["pair_id"] + "_" + result["recipe_sha256"][:10]
    shot = report / "screenshots" / f"{tag}_final_mp4.png"
    with TemporaryDirectory(dir=report / "media") as scratch:
        view = Path(scratch) / "player.html"
        view.write_text(
            f"""<!doctype html><html lang="th"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ตรวจไฟล์ MP4 · {escape(result['pair_id'])}</title>
<style>body{{background:#132c25;color:#fff;font:18px Tahoma,sans-serif;margin:28px}}main{{display:flex;gap:28px}}
video{{width:405px;height:720px;background:#111;object-fit:contain}}small{{color:#dcefc6}}</style>
<h1>{escape(result['title'])}</h1><main><video controls preload="auto" src="{final.as_uri()}"></video>
<div><p>{escape(result['pair_id'])}</p><p>{escape(result['source'])}</p>
<p>{escape(result['model'])} · {escape(result['voice'])}</p><p id="state">กำลังทดสอบการเปิดเล่น</p></div></main>
</html>""",
            encoding="utf8",
        )
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel=browser_channel,
                args=[
                    "--allow-file-access-from-files",
                    "--autoplay-policy=no-user-gesture-required",
                    "--mute-audio",
                ],
            )
            try:
                page = browser.new_page(viewport={"width": 1100, "height": 930})
                page.goto(view.as_uri())
                player = page.locator("video")
                player.evaluate("async v=>await v.play()")
                page.wait_for_function(
                    "()=>document.querySelector('video').currentTime>.5", timeout=10000
                )
                first = player.evaluate(
                    """v=>({seconds:v.duration,current:v.currentTime,source:v.currentSrc,
                    width:v.videoWidth,height:v.videoHeight,audio_bytes:v.webkitAudioDecodedByteCount||0,
                    frames:v.getVideoPlaybackQuality().totalVideoFrames})"""
                )
                player.evaluate(
                    f"""v=>{{v.pause();v.currentTime={min(.68,result['title_layout']['ends_at_s']*.6)};}}"""
                )
                page.wait_for_function("()=>!document.querySelector('video').seeking")
                page.locator("#state").evaluate(
                    "(e)=>e.textContent='ตรวจเฟรมเปิดและการถอดรหัสเสียงแล้ว'"
                )
                page.screenshot(path=str(shot))
                player.evaluate(
                    """async v=>{v.currentTime=Math.max(0,v.duration-.68);await v.play()}"""
                )
                page.wait_for_function(
                    "()=>document.querySelector('video').ended", timeout=10000
                )
                ending = player.evaluate(
                    "v=>({seconds:v.currentTime,ended:v.ended,error:v.error?.message||''})"
                )
            finally:
                browser.close()
    if (
        first["source"] != final.as_uri()
        or first["width"] != WIDTH
        or first["height"] != HEIGHT
        or abs(first["seconds"] - result["seconds"]) > 0.055
        or first["frames"] <= 0
        or first["audio_bytes"] <= 0
        or not ending["ended"]
        or ending["error"]
    ):
        raise ValueError("Browser failed to decode the final picture, voice, or ending")
    result["playback"] = {
        "passed": True,
        "pair_id": result["pair_id"],
        "sha256": result["sha256"],
        "opening": first,
        "ending": ending,
        "screenshot": relative(shot, report),
        "screenshot_sha256": sha_file(shot),
    }
    atomic_json(report / "logs" / f"{tag}_playback.json", result["playback"])
    return True


def attempt_records(report):
    outcome = []
    for path in sorted((report / "api").glob("TAKE_*/ui_request.json")):
        pair = path.parent.name
        response = path.with_name("response.json")
        data = read(response) if response.exists() else {}
        binding = report / "pairs" / f"{pair}__binding.json"
        proof = read(binding) if binding.exists() else {}
        status = data.get("http_status")
        category = "external" if status in (401, 403, 429, 500, 503) else "runtime"
        resolution = (
            "ดูข้อความ 429 แล้วรอเวลาที่ Google แจ้งก่อนลองเทกใหม่ หรือเลือกโมเดล 3.8 อีกตัวในบท"
            if status == 429
            else "ตรวจข้อความผิดพลาดใน API และ log ก่อนสร้างเทกใหม่"
        )
        outcome.append(
            {
                "pair_id": pair,
                "http_status": status,
                "verdict": proof.get("pair_verdict", "FAIL"),
                "model": read(path)["body"]["model"],
                "clip": read(path)["body"]["clip"],
                "category": category if proof.get("pair_verdict") != "PASS" else None,
                "corrective_action": (
                    resolution if proof.get("pair_verdict") != "PASS" else None
                ),
                "binding": relative(binding, report) if binding.exists() else None,
                "response": relative(response, report) if response.exists() else None,
            }
        )
    return outcome


def publish_report(job, *, problem=None):
    work, report = Path(job["work"]), Path(job["report"])
    report_structure(report)
    errors, pairs, finals = [], [], []
    checks_total = 0
    for row in job["rows"]:
        selected = work / "selected" / f"clip_{row['clip']:03d}.json"
        if not selected.exists():
            continue
        checks_total += 3
        try:
            result = read(selected)
            _, pair = paired_audio(work, report, result["pair_id"])
            name = selected.stem
            align = work / "alignment" / f"{name}.json"
            current_alignment = read(align) if align.is_file() else {}
            if (
                result["clip"] != row["clip"]
                or result["source_sha256"] != row["sha256"]
                or result["script_sha256"]
                != canonical_hash(read(work / "scripts" / f"{name}.json"))
                or result["alignment_sha256"] != canonical_hash(current_alignment)
                or result["cover_sha256"]
                != sha_file(work / "generated_art" / f"{name}.png")
                or pair["picture_sha256"] != result["picture_sha256"]
                or sha_file(Path(result["picture"])) != result["picture_sha256"]
                or pair["wav_sha256"] != result["raw_wav_sha256"]
                or not pair["provider"] == result["provider"] == "google"
                or pair["model"] != result["model"]
                or not final_review(result, report)
            ):
                raise ValueError(
                    "Current assets or evidence differ from the selected render; run the clip again"
                )
        except (ValueError, OSError, KeyError, TypeError) as exc:
            errors.append(
                f"{selected.name}: {str(exc) or 'receipt differs from final evidence'}"
            )
            continue
        pair["final_media"] = result["playback"]
        atomic_json(report / "pairs" / f"{result['pair_id']}__binding.json", pair)
        pairs.append(pair)
        finals.append(result)
    checks_total += 3
    distinct = (
        len({x["pair_id"] for x in finals}) == len(finals)
        and len({x["cta_wav_sha256"] for x in finals}) == len(finals)
        and len({x["cover_sha256"] for x in finals}) == len(finals)
    )
    if not distinct:
        errors.append("Selected CTA takes, pairs, or cover PNGs are duplicated")
    attempts = attempt_records(report)
    failure_path = report / "logs" / "workflow_failures.json"
    failure_history = read(failure_path) if failure_path.exists() else []
    if problem:
        problem = re.sub(r"AIza[A-Za-z0-9_-]{24,}", "[REDACTED]", problem)
        failure_history.append(
            {
                "utc": datetime.now(timezone.utc).isoformat(),
                "error": problem,
                "plan": "ตรวจผล API, เสียงและไทม์ไลน์ แก้สาเหตุ แล้วเรียก prepare หรือ run ที่เกี่ยวข้องซ้ำ",
            }
        )
        atomic_json(failure_path, failure_history)
    skeleton_written = (work / "review_queue.json").exists()
    complete = skeleton_written and len(finals) == len(job["rows"]) and distinct
    verdict = (
        "FAIL"
        if errors
        else ("BLOCKED" if problem else ("PASS" if complete else "PENDING"))
    )
    if verdict == "PENDING" and failure_history:
        verdict = "BLOCKED"
        problem = failure_history[-1]["error"]
    checks_passed = len(finals) * 3 + sum([distinct, complete, skeleton_written])
    percent = round(100 * len(pairs) / len(job["rows"]), 2)
    summary = {
        "verdict": verdict,
        "pairs": len(pairs),
        "required_pairs": len(job["rows"]),
        "timestamp": datetime.now(timezone(timedelta(hours=7))).isoformat(
            timespec="seconds"
        ),
        "pair_completeness": percent,
        "pair_consistency": percent,
        "checks_passed": checks_passed,
        "checks_total": checks_total,
        "critical_errors": len(errors) + (1 if problem else 0),
        "outputs": len(finals),
        "errors": errors,
        "blocker": problem,
        "work": str(work),
        "report": str(report),
        "attempts": len(attempts),
        "failed_attempts": sum(x["verdict"] != "PASS" for x in attempts),
    }
    atomic_json(
        report / "test_matrix.json", {"testcases": pairs, "attempt_history": attempts}
    )
    atomic_json(report / "summary.json", summary)
    atomic_json(
        work / "manifest.json",
        {
            "schema": "sj88.autocute.manifest.v1",
            "mode": "single_take",
            "verdict": verdict,
            "outputs": [
                {
                    **r,
                    "qa": {
                        "passed": True,
                        "audio": r["audio"],
                        "visual_cover_diff": {
                            "cover_visible_early": r["visual"]["title_visible_early"]
                        },
                    },
                }
                for r in finals
            ],
            "errors": errors + ([problem] if problem else []),
        },
    )
    with (report / "shot_table.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "clip",
                "source",
                "start_s",
                "end_s",
                "source_frames",
                "output_frames",
                "max_pts_error_s",
                "video_end_delta_s",
                "zoom_max",
                "pair_id",
                "model",
                "cta_start_s",
                "lufs",
                "file_sha256",
            ]
        )
        for r in finals:
            t = r["timeline"]
            writer.writerow(
                [
                    r["clip"],
                    r["source"],
                    0,
                    r["source_seconds"],
                    t["source_frames"],
                    t["output_frames"],
                    t["max_pts_error_s"],
                    t["video_end_delta_s"],
                    r["zoom"]["peak"],
                    r["pair_id"],
                    r["model"],
                    r["cta"]["audio_offset_seconds"],
                    r["audio"]["integrated_lufs"],
                    r["sha256"],
                ]
            )
    _write_reports(report, summary, attempts, finals, pairs)
    return summary


def _write_reports(report, summary, attempts, finals, pairs):
    verdict = summary["verdict"]
    count = f'{summary["outputs"]}/{summary["required_pairs"]}'
    paragraph = f"ไฟล์ที่ตรวจผ่าน {count} · {summary['checks_passed']}/{summary['checks_total']} ข้อ · คู่หลักฐานครบ {summary['pair_completeness']:g}%"
    problem = summary["blocker"] or "\n".join(summary["errors"])
    md = [
        "# AutoCute คลิปเดี่ยว",
        f"**{verdict}** · {paragraph}",
        "",
        "[ดูและฟังคลิป](report.html) · [ตารางช็อต](shot_table.csv) · [คู่ UI/API](test_matrix.json)",
        "",
        "หนึ่งไฟล์ต้นฉบับต่อหนึ่งคลิป คงเวลาภาพ ซูมเข้าออก และใช้ Google Gemini 3.8 เฉพาะเจนเสียงจากบทที่เขียนไว้",
        "ตรวจการถอดรหัส เสียงและซับ CTA และเฟรมจริง เจ้าของงานควรดูและฟังคลิปเต็มก่อนนำไปเผยแพร่",
        "",
        "| คลิป | ต้นฉบับ | วินาที | รุ่น | คู่หลักฐาน | ผล |",
        "|---|---|---:|---|---|---|",
    ]
    markup = [
        f"""<!doctype html><html lang="th"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AutoCute คลิปเดี่ยว</title><style>
*{{box-sizing:border-box}}body{{background:#f5f5ef;color:#18342c;margin:0;font:16px/1.6 Tahoma,sans-serif}}
header{{background:#184539;color:#f5ffe8;padding:26px max(calc((100% - 1100px)/2),22px)}}h1{{margin:0 0 8px}}
main{{max-width:1144px;margin:auto;padding:20px 22px}}a{{color:#12583d}}nav a{{margin-right:14px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:16px}}
article{{background:#fff;border:1px solid #dae3d8;border-radius:9px;padding:14px}}video{{width:100%;aspect-ratio:9/16;background:#102721}}
article h3{{margin:4px 0 8px}}code{{overflow-wrap:anywhere}}li{{margin:.36em 0}}</style>
<header><h1>AutoCute คลิปเดี่ยว</h1><p>{escape(verdict)} · {escape(paragraph)}</p></header>
<main><nav><a href="shot_table.csv">ตารางช็อต</a><a href="test_matrix.json">คู่ UI/API</a><a href="summary.json">ผลตรวจ</a><a href="report.md">Markdown</a></nav>"""
    ]
    if problem:
        markup.append(f"<p>{escape(problem)}</p>")
        md.extend(["", problem, ""])
    if not finals:
        markup.append("<p>เปิด review_queue.json ในโฟลเดอร์งานเพื่อดูภาพที่ล็อกไว้และกรอกบท</p>")
    markup.append('<div class="grid">')
    for r, pair in zip(finals, pairs):
        final, clip = Path(r["final"]), r["clip"]
        pid = r["pair_id"]
        md.append(
            f"| {clip:03} | {r['source']} | {r['seconds']:.3f} | {r['model']} | [{pid}](pairs/{pid}__binding.json) | PASS |"
        )
        shots = " · ".join(
            f'<a href="{escape(name)}">{label}</a>'
            for name, label in zip(
                pair["screenshots"], ("เปิด", "ป้อนบท", "กดสร้าง", "ผล", "เสียง")
            )
        )
        markup.append(
            f"""<article><h3>{clip:03} · {escape(r['title'])}</h3>
<video controls playsinline preload="none" poster="{escape(r['visual']['frames']['opening'])}" src="{final.as_uri()}"></video>
<p>{r['seconds']:.2f} วินาที · {escape(r['model'])} · {escape(r['voice'])}</p>
<a href="{escape(pair['request_file'])}">คำขอ</a> · <a href="{escape(pair['response_file'])}">ผล Google</a>
 · <a href="{escape(pair['timing_file'])}">เวลา</a> · <a href="{escape(r['visual']['frames']['cta'])}">ซับ CTA</a>
<p>{shots}</p></article>"""
        )
    markup.append("</div><h2>ประวัติเทก</h2><ul>")
    md.extend(["", "## ประวัติเทก", ""])
    for x in attempts:
        line = (
            f"{x['pair_id']} · {x['verdict']} · HTTP {x['http_status']} · {x['model']}"
        )
        if x["corrective_action"]:
            line += " · " + x["corrective_action"]
        md.append(f"- {line}")
        href = x["response"] or x["binding"] or "test_matrix.json"
        markup.append(
            f'<li>{escape(line)} · <a href="{escape(href)}">รายละเอียด</a></li>'
        )
    markup.append(
        """</ul><p>ก่อนเผยแพร่ให้ตรวจการออกเสียง ความเป็นธรรมชาติ และความถูกต้องของข้อขายจากสินค้า</p></main></html>"""
    )
    (report / "report.md").write_text("\n".join(md) + "\n", encoding="utf8")
    (report / "report.html").write_text("".join(markup), encoding="utf8")
