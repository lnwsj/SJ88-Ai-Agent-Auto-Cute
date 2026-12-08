"""Join a picture-first batch's source ranges, provider receipts and final playback.

Builds a Markdown/HTML report and the machine-readable evidence matrix. Optional
--play verifies the exact H.264/AAC delivery files shown in the generated gallery.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

import markdown
import numpy as np
from playwright.async_api import async_playwright
from qa_picture_first_voice import file_sha, read, save, utc


def link(path, root):
    target = Path(path).resolve()
    base = Path(root).resolve()
    try:
        return Path(os.path.relpath(target, base)).as_posix()
    except ValueError:
        # Relative paths cannot cross Windows drive roots. Keep the report
        # usable for media stored on another local volume.
        return target.as_uri()


def probe(path):
    return json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ]
        )
    )


def audio_pcm(path):
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-threads",
            "1",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "s16le",
            "-c:a",
            "pcm_s16le",
            "pipe:1",
        ]
    )
    return np.frombuffer(raw, dtype="<i2").astype("float64")


def compare_final_audio(work, stem, path, receipt):
    master = work / "audio" / (stem + ".wav")
    if not master.exists() or file_sha(master) != receipt["master_sha256"]:
        raise ValueError(f"{stem} output mix missing or changed")
    ref = audio_pcm(master)
    dest = audio_pcm(path)
    size = min(len(ref), len(dest))
    if size < 1600 or abs(len(ref) - len(dest)) > 2048:
        raise ValueError("Unexpected decoded durations")

    def correlation(start, end):
        x = ref[start:end]
        y = dest[start:end]
        x = x - x.mean()
        y = y - y.mean()
        norm = np.linalg.norm(x) * np.linalg.norm(y)
        return float(np.dot(x, y) / norm) if norm else 0

    all_s = correlation(0, size)
    begin = round(16000 * receipt["cta_start"])
    end = min(size, round(16000 * receipt["cta_end"]))
    cta_s = correlation(begin, end) if end - begin >= 1600 else 0
    if min(all_s, cta_s) < 0.965:
        raise ValueError(
            f"{stem} delivery AAC differs from verified mix: full={all_s:.4f}, CTA={cta_s:.4f}"
        )
    return {
        "master_sha256": receipt["master_sha256"],
        "whole_pcm_correlation": round(all_s, 6),
        "cta_pcm_correlation": round(cta_s, 6),
        "measured_samples": size,
    }


def measure_voice_gaps(work, stem, receipt):
    wav = work / "narration" / (stem + ".wav")
    if file_sha(wav) != receipt["narration_sha256"]:
        raise ValueError(f"{stem} narration bytes changed")
    pcm = audio_pcm(wav) / 32768
    step = 320
    frames = pcm[: len(pcm) // step * step].reshape(-1, step)
    level = np.sqrt(np.mean(frames**2, axis=1))
    active = np.flatnonzero(level >= 10 ** (-45 / 20))
    if not active.size:
        raise ValueError(f"{stem} has no active speech at -45 dBFS")
    largest = float(np.max(np.diff(active) - 1, initial=0)) * 0.02
    return {
        "method": "narration-only 20 ms RMS frames, threshold -45 dBFS",
        "voice_onset_s": round(active[0] * 0.02, 3),
        "voice_tail_s": round((len(frames) - 1 - active[-1]) * 0.02, 3),
        "largest_interior_quiet_s": round(largest, 3),
        "narration_sha256": receipt["narration_sha256"],
    }


def mark(verdict):
    return "ผ่าน" if verdict else "รอตรวจ"


def all_shots(work, report):
    plan = read(work / "plan_3s.json")
    assets = read(report / "evidence/original_inputs.json")
    scanned = {f["name"]: f for f in assets["files"]}
    planned = {s["name"]: s for s in plan["sources"].values()}
    if set(planned) != set(scanned):
        raise ValueError("Input inventory and planned source differ")
    fps = Fraction(plan["fps"])
    piece_ids = Counter()
    native = defaultdict(list)
    issues = []
    rows = []
    locks = {}
    pictures = []
    for name, source in scanned.items():
        if (
            source["sha256"] != planned[name]["sha256"]
            or source["native_frames"] != planned[name]["source_frames"]
        ):
            issues.append(f"source snapshot mismatch {name}")
    for group in plan["groups"]:
        clip = group["clip"]
        parts = group["parts"]
        stem = f"clip_{clip:03}"
        ledger = work / "ledger" / (stem + ".json")
        locked = {}
        if ledger.is_file():
            locked = read(ledger)
            picture = work / "picture" / (stem + ".mp4")
            if not picture.is_file() or file_sha(picture) != locked["picture_sha256"]:
                issues.append(f"picture bytes {clip}")
            else:
                locks[clip] = locked
                pictures.append(
                    {
                        "clip": clip,
                        "sha256": locked["picture_sha256"],
                        "frames": locked["frames"],
                        "path": str(picture),
                    }
                )
        consumed_path = work / "ledger" / (stem + "_consumed.json")
        consumptions = read(consumed_path) if consumed_path.is_file() else []
        consumed = {x["piece_id"]: x for x in consumptions}
        if locked and (len(consumed) != len(parts) or len(consumptions) != len(parts)):
            issues.append(f"consumption receipts {clip}")
        frame0 = 0
        for seq, part in enumerate(parts, 1):
            name = part["source"]
            lo = part["native_start"]
            hi = part["native_end"]
            key = part["parent_id"]
            count = part["piece_frames"]
            if not 0 <= lo < hi <= scanned[name]["native_frames"]:
                issues.append(f"range outside source {clip}/{seq}")
            actual = locked["shots"][seq - 1] if locked else None
            if actual and any(
                actual.get(k) != part[k]
                for k in (
                    "parent_id",
                    "native_start",
                    "native_end",
                    "source",
                    "piece_frames",
                )
            ):
                issues.append(f"planned and locked ranges differ {clip}/{seq}")
            receipt = consumed.get(key, {})
            removed = not Path(part["path"]).exists()
            if actual and (
                receipt.get("sha256") != actual.get("segment_sha256")
                or receipt.get("native_start") != lo
                or receipt.get("native_end") != hi
                or not receipt.get("tmp_absent")
                or not removed
            ):
                issues.append(f"segment consumed proof {clip}/{seq}")
            piece_ids[key] += 1
            native[name].append((lo, hi, clip, seq, key))
            rows.append(
                {
                    "clip": clip,
                    "shot": seq,
                    "piece": key,
                    "source": name,
                    "source_sha256": scanned[name]["sha256"],
                    "native_start": lo,
                    "native_end_exclusive": hi,
                    "source_start_s": part["source_start_s"],
                    "source_end_s": part["source_end_s"],
                    "output_start_s": float(Fraction(frame0, 1) / fps),
                    "output_end_s": float(Fraction(frame0 + count, 1) / fps),
                    "output_frames": count,
                    "locked": bool(locked),
                    "segment_sha256": actual.get("segment_sha256") if actual else None,
                    "receipt_piece_id": receipt.get("piece_id"),
                    "tmp_path": part["path"],
                    "tmp_deleted": removed if locked else None,
                }
            )
            frame0 += count
        if frame0 != group["frames"]:
            issues.append(f"frame budget mismatch {clip}")
    overlaps = []
    uncovered = []
    for source, segments in native.items():
        end = 0
        prev = None
        for s in sorted(segments):
            if s[0] < end:
                overlaps.append({"source": source, "previous": prev, "current": s})
            if s[0] > end:
                uncovered.append({"source": source, "start": end, "end": s[0]})
            if s[1] > end:
                end = s[1]
                prev = s
        if end < scanned[source]["native_frames"]:
            uncovered.append(
                {
                    "source": source,
                    "start": end,
                    "end": scanned[source]["native_frames"],
                }
            )
    duplicates = [k for k, v in piece_ids.items() if v != 1]
    with (report / "evidence/shot_table.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as fh:
        sink = csv.DictWriter(fh, fieldnames=rows[0].keys())
        sink.writeheader()
        sink.writerows(rows)
    evidence = {
        "scope": "Native half-open source frame intervals; source identities verified against actual originals",
        "utc": utc(),
        "source_count": len(scanned),
        "planned_clips": len(plan["groups"]),
        "planned_unique_pieces": len(piece_ids),
        "locked_clips": len(locks),
        "total_frames": sum(g["frames"] for g in plan["groups"]),
        "output_fps": float(fps),
        "source_overlaps": overlaps,
        "duplicate_piece_ids": duplicates,
        "unused_native_intervals": uncovered,
        "issues": issues,
        "pictures": pictures,
        "passed": not any((overlaps, duplicates, uncovered, issues))
        and len(locks) == len(plan["groups"]),
    }
    save(report / "evidence/shot_ranges.json", evidence)
    return evidence, locks


def packet_matrix(report):
    out = []
    for file in sorted((report / "pairs").glob("*__binding.json")):
        p = read(file)
        out.append(
            {
                k: p[k]
                for k in (
                    "id",
                    "pair_id",
                    "provider",
                    "model",
                    "screenshots",
                    "request_file",
                    "response_file",
                    "timing_file",
                    "pair_verdict",
                    "checks",
                )
            }
        )
    return out


def ass_track_sizes(path):
    """Read the effective explicit font-size override on each rendered dialogue."""
    tracks = {"th": [], "en": []}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        item = re.match(r"Dialogue:\s*([01]),", line)
        size = re.search(r"\\fs(\d+)", line)
        if item and size:
            tracks["th" if item.group(1) == "0" else "en"].append(int(size.group(1)))
    return tracks


def caption_approval(work, stem, digest, pair):
    folder = work / "caption_refresh"
    if not folder.exists():
        return True, None
    path = folder / stem / "ready.json"
    if not path.is_file():
        return False, None
    audit = read(path)
    if audit.get("final_sha256") != digest or audit.get("pair_id") != pair:
        return False, audit
    return audit.get("ass_sha256") == file_sha(work / "subs" / (stem + ".ass")), audit


def write_report(work, report):
    report.mkdir(parents=True, exist_ok=True)
    for s in ("evidence", "media", "logs", "api", "screenshots", "pairs"):
        (report / s).mkdir(exist_ok=True)
    planned, locks = all_shots(work, report)
    cases = packet_matrix(report)
    gallery = []
    rows = []
    chosen = []
    actual = []
    open_clips = []
    sizes_all = {"th": [], "en": []}
    for clip in range(1, planned["planned_clips"] + 1):
        stem = f"clip_{clip:03}"
        mp4 = work / "final" / (stem + ".mp4")
        valid = [
            m
            for m in cases
            if m["pair_id"].split("-")[1] == f"{clip:03}"
            and m["pair_verdict"] == "PASS"
        ]
        final_receipt = work / "verify" / (stem + ".json")
        verified = read(final_receipt) if final_receipt.exists() else {}
        selected_id = verified.get("pair_id")
        picked = next((c for c in valid if c["pair_id"] == selected_id), None)
        if picked:
            chosen.append(picked)
        seen = report / "logs" / (stem + "_playback.json")
        opened = read(seen) if seen.exists() else {}
        digest = file_sha(mp4) if mp4.exists() else None
        approved, caption_receipt = (
            caption_approval(work, stem, digest, selected_id)
            if digest
            else (False, None)
        )
        current = bool(
            picked
            and digest
            and opened.get("sha256") == digest
            and opened.get("verdict") == "PASS"
            and opened.get("pair_id") == selected_id
            and opened.get("voice_gaps")
            and opened.get("bilingual_cta_checked") is True
            and approved
            and (
                not caption_receipt
                or opened.get("ass_sha256") == caption_receipt["ass_sha256"]
            )
        )
        if current:
            open_clips.append(clip)
        if mp4.exists():
            actual.append(clip)
            src = link(mp4, report)
            poster = report / "media" / f"{stem}_final.jpg"
            attr = (
                f' poster="{poster.relative_to(report).as_posix()}"'
                if poster.exists()
                else ""
            )
            gallery.append(
                f'<article id="card{clip}"><h3>คลิป {clip}</h3><video id="v{clip}" src="{src}"{attr} controls playsinline preload="none"></video><p><a href="{src}">เปิด MP4</a></p></article>'
            )
        note = (
            f"[{picked['pair_id']}](pairs/{picked['pair_id']}__binding.json) · [คำขอจริง]({picked['request_file']})"
            if picked
            else "รอ"
        )
        evidence_line = "—"
        slots = "—"
        formatted_sizes = "—"
        ass = work / "subs" / (stem + ".ass")
        if picked and ass.exists():
            sizes = ass_track_sizes(ass)
            for language, values in sizes_all.items():
                values.extend(sizes[language])
            if sizes["th"] and sizes["en"]:
                formatted_sizes = f"{min(sizes['th'])}–{max(sizes['th'])} / {min(sizes['en'])}–{max(sizes['en'])}"
            slots = f"{verified['cta_start']:.2f}–{verified['cta_end']:.2f}"
            evidence_line = f"{verified['asr_script_similarity']:.3f} / {verified['cta_asr_similarity']:.3f}"
        rows.append(
            f"| {clip} | {mark(clip in locks)} | {picked['provider'] if picked else '—'} | {note} | {mark(current)} | "
            + (f"[เล่น](#card{clip})" if mp4.exists() else "—")
            + f" | {verified.get('shot_count', '—')} / {verified.get('bilingual_cues', '—')} | {evidence_line} | {slots} | {formatted_sizes} |"
        )
    failures = [c for c in cases if c["pair_verdict"] != "PASS"]
    others = [c for c in cases if c not in chosen]
    full = (
        len(chosen) == len(open_clips) == planned["planned_clips"] and planned["passed"]
    )
    recognition = {}
    for c in cases:
        pid = c["pair_id"]
        asr = work / "api" / pid / "asr.json"
        if not asr.exists():
            continue
        rec = read(asr)
        audio = work / "api" / pid / "provider.wav"
        if not audio.exists() or rec["raw_sha256"] != file_sha(audio):
            raise ValueError(f"ASR refers to a different take: {pid}")
        recognition[pid] = {
            k: rec.get(k)
            for k in (
                "raw_sha256",
                "model",
                "asr_text",
                "similarity",
                "cta_similarity",
                "recognition_attempts",
            )
        }
        save(report / "api" / pid / "speech_recognition.json", recognition[pid])
    summary = {
        "verdict": "PASS" if full else "IN_PROGRESS",
        "scope": "New input, picture and output files only",
        "utc": utc(),
        "planned_clips": planned["planned_clips"],
        "locked": planned["locked_clips"],
        "selected_pairs": len(chosen),
        "provider_testcases": len(cases),
        "provider_attempt_failures": [c["pair_id"] for c in failures],
        "actual_mp4_count": len(actual),
        "files_in_gallery": actual,
        "playback_confirmed": len(open_clips),
        "checks_total": sum(len(c["checks"]) for c in chosen),
        "checks_passed": sum(v is True for c in chosen for v in c["checks"].values()),
        "pair_completeness": round(100 * len(chosen) / planned["planned_clips"], 3),
        "pair_consistency": round(100 * len(chosen) / planned["planned_clips"], 3),
        "critical_errors": len(planned["issues"])
        + len(planned["source_overlaps"])
        + len(planned["duplicate_piece_ids"]),
        "provider_counts_selected": dict(Counter(c["provider"] for c in chosen)),
        "provider_counts_all": dict(Counter(c["provider"] for c in cases)),
        "history": [
            {
                "pair_id": c["pair_id"],
                "transport_verdict": c["pair_verdict"],
                "speech_asr_similarity": recognition.get(c["pair_id"], {}).get(
                    "similarity"
                ),
                "cta_asr_similarity": recognition.get(c["pair_id"], {}).get(
                    "cta_similarity"
                ),
                "selected_for_delivery": False,
            }
            for c in others
        ],
        "missing_output_or_final_playback": sorted(
            set(range(1, planned["planned_clips"] + 1)) - set(open_clips)
        ),
    }
    save(report / "summary.json", summary)
    save(
        report / "evidence/subtitle_size_distribution.json",
        {
            lang: {
                "event_count": len(sizes),
                "min_px": min(sizes, default=None),
                "max_px": max(sizes, default=None),
                "counts": dict(sorted(Counter(sizes).items())),
            }
            for lang, sizes in sizes_all.items()
        },
    )
    save(
        report / "test_matrix.json",
        {
            "testcases": chosen,
            "attempt_history": others,
            "expected_final_count": planned["planned_clips"],
            "utc": utc(),
        },
    )
    md = f"# ผลตรวจการตัดต่อใหม่จากต้นฉบับ\n\nตัดสินจากไฟล์รอบนี้ ณ เวลา {summary['utc']} รับต้นฉบับ {planned['source_count']} ไฟล์ วางแผน {planned['planned_clips']} คลิป ล็อกภาพแล้ว {planned['locked_clips']} คลิป มี MP4 {len(actual)} ไฟล์ และตรวจการเล่นจากไฟล์ส่งมอบครบ {len(open_clips)} คลิป\n\n"
    md += "[ดูคลิปที่สร้างแล้ว](#videos) · [สรุปสถานะ](summary.json) · [ตารางคู่ UI และ API](test_matrix.json)\n\n"
    related = [
        ("เปิดหน้าดูคลิปที่ส่งมอบ", work / "index.html"),
        (
            "ขั้นตอนทำซ้ำจากต้นฉบับ",
            Path(__file__).resolve().parents[1] / "docs/REBUILD_FROM_FOOTAGE.md",
        ),
        ("วิเคราะห์ผลส่งมอบ", report / "evidence/delivery_analysis.md"),
        ("ตารางผลรายคลิป", report / "evidence/delivery_analysis.csv"),
        ("ตรวจรุ่นระบบเสียงและการแก้เทก", report / "evidence/voice_runtime.json"),
        ("ตรวจซับจากภาพวิดีโอจริง", report / "evidence/caption_final_audit.json"),
        ("รายการไฟล์ส่งมอบ", report / "evidence/delivery_package.json"),
        ("ตรวจชุดหลักฐาน", report / "logs/bundle_validation.json"),
        ("ตรวจการเปิดแกลเลอรี", report / "logs/gallery_audit.json"),
        ("ตรวจไฟล์พรีวิวสำหรับแชท", report / "logs/preview_playback.json"),
    ]
    md += (
        " · ".join(
            f"[{label}]({link(path, report)})"
            for label, path in related
            if path.is_file()
        )
        + "\n\n"
    )
    md += f"## ต้นฉบับและช็อต\n\nแผนกำหนดชิ้นส่วน {planned['planned_unique_pieces']} ชิ้น รวม {planned['total_frames']} เฟรมที่ {planned['output_fps']:g} fps ตรวจเลขเฟรมต้นฉบับแบบรวมเฟรมต้นและเว้นเฟรมปลาย พบช่วงทับกัน {len(planned['source_overlaps'])} ช่วง และรหัสชิ้นส่วนซ้ำ {len(planned['duplicate_piece_ids'])} รหัส [ตารางเวลาแต่ละช็อต](evidence/shot_table.csv) · [ผลตรวจขอบเขตชิ้นส่วน](evidence/shot_ranges.json) · [SHA-256 และ ffprobe ต้นฉบับ](evidence/original_inputs.json)\n\n![ภาพกลางไฟล์ต้นฉบับ](media/source_contact_sheet.jpg)\n\n"
    md += "## การกำกับเสียงและหลักฐาน\n\nแต่ละรายการส่งจาก Chrome บนเครื่องเดียวกันเข้าสู่โปรแกรมผลิตเสียง เก็บแนวพากย์ ข้อความที่จัดจังหวะแล้ว และ SHA-256 ของภาพล็อกก่อนคลิก เก็บ JSON ที่ส่งถึงผู้ให้บริการและคำตอบจริง แยกชื่อ Google และ OmniVoice ตามปลายทางจริง ตรวจ WAV ที่ตอบกลับกับไบต์ที่ Chrome เล่น แล้วตรวจ MP4 ที่ส่งมอบอีกครั้ง ค่า PASS รายงานได้เมื่อคู่ข้อมูลและไฟล์สุดท้ายของคลิปนั้นครบ\n\n"
    if any(c["provider"] == "omnivoice" for c in cases):
        md += "ในคำขอ OmniVoice ของแต่ละคลิป เปิดลิงก์ “คำขอจริง” เพื่ออ่าน `body.instruct` (ลักษณะเสียง), `body.text` (ข้อความและเครื่องหมายจัดจังหวะ), `duration`, `guidance_scale` และ `seed` ตามค่าที่โมเดลได้รับจริง เวลา ASR ตรวจคำพากย์จะใช้ WAV ที่มี SHA-256 ตรงกับคำตอบ คู่ Google ที่ปรากฏในประวัติมีเนื้อคำขอและสถานะของ Google แยกต่างหาก\n\n"
    if others:
        md += "ประวัติการส่งที่ยังไม่ใช่คู่ส่งมอบสุดท้าย\n\n"
        for c in others:
            p = report / c["response_file"]
            d = read(p) if p.exists() else {}
            pid = c["pair_id"]
            speech = recognition.get(pid)
            quality = (
                f" · ความตรงกับบท {speech['similarity']:.3f} / CTA {speech['cta_similarity']:.3f} [ผลถอดคำจาก WAV](api/{pid}/speech_recognition.json)"
                if speech
                else ""
            )
            md += f"- {pid} · {c['provider']} · HTTP {d.get('status', '—')} · การส่งคำขอและเล่น WAV {c['pair_verdict']}{quality} [เปิดหลักฐาน](pairs/{pid}__binding.json)\n"
            if d.get("status") == 429:
                error = d.get("body", {}).get("error", {}).get("message")
                if error:
                    md += f"  - ข้อความจากผู้ให้บริการโควตา: {error}\n"
        md += "\n"
    if any(d.get("similarity", 1) < 0.4 for d in recognition.values()):
        md += "มีเทกที่ระบบคืนไฟล์ WAV ได้แต่ถอดคำไทยไม่ตรงกับบท จึงพักการผลิตเทกถัดไปในขั้นทดสอบ pilot เพื่อตรวจการตั้งค่าเสียงและการถอดรหัส เทกดังกล่าวอยู่ในประวัติพร้อมค่า ASR และจะใช้ส่งมอบได้ต่อเมื่อผ่านการตรวจเนื้อหาคำพูดและ CTA จากไฟล์จริง\n\n"
    runtime_evidence = report / "evidence/voice_runtime.json"
    if runtime_evidence.is_file():
        rt = read(runtime_evidence)
        before, after = rt["first_runtime"], rt["corrected_runtime"]
        md += f"รอบ pilot เปลี่ยน OmniVoice {before['omnivoice']} ({before['dtype']}) เป็น {after['omnivoice']} ({after['dtype']}) พร้อมปรับวิธีโหลดโมเดล จึงระบุผลของแต่ละการเปลี่ยนแยกเดี่ยวไม่ได้ อีกเทกที่ต้องพากย์ซ้ำเปลี่ยน seed และ pitch ผลของทั้งสองเทกดูจาก ASR บทและ CTA ในหลักฐาน [รุ่นที่ใช้และเทกก่อน–หลัง](evidence/voice_runtime.json)\n\n"
    pack = report / "evidence/delivery_package.json"
    if pack.is_file():
        info = read(pack)
        archive = work / f"AutoCute-{info['clips']}-MP4-TH-EN.zip"
        if archive.is_file():
            md += f"[ดาวน์โหลด ZIP คลิปและซับ]({link(archive, report)}) · {info['member_count']} ไฟล์ใน ZIP\n\n"
        md += "## เล่นคลิปต่อเนื่องเป็นชุด\n\n"
        for idx, movie in enumerate(info["previews"], 1):
            uri = link(Path(movie["path"]), report)
            md += f'<p><a href="{uri}">{Path(movie["path"]).stem}</a> · {movie["seconds"]:g} วินาที</p><video id="preview{idx}" controls playsinline preload="none" width="240" src="{uri}"></video>\n\n'
    md += (
        "ขนาดในตารางอ่านจากคำสั่งจัดรูปแบบจริงของแต่ละบรรทัด ASS หลังตัดคำและปรับให้พอดี โดยเรียงไทยก่อนอังกฤษ [จำนวนบรรทัดแยกตามขนาดจริง](evidence/subtitle_size_distribution.json)\n\n| คลิป | ล็อกภาพ | ผู้ให้บริการที่ส่งมอบ | คู่หลักฐาน | เล่นถึงท้าย | วิดีโอ | ช็อต / ซับคู่ | ASR บท / CTA | ช่วง CTA (วิ) | ขนาดไทย / EN (px) |\n|---|---|---|---|---|---|---:|---|---|---|\n"
        + "\n".join(rows)
        + "\n\n"
    )
    md += (
        '<h2 id="videos">คลิปที่สร้างแล้ว</h2>\n\n<div class="players">'
        + "\n".join(gallery)
        + "</div>\n"
    )
    (report / "report.md").write_text(md, encoding="utf8")
    css = "body{max-width:1200px;margin:30px auto;padding:0 18px;font:17px/1.64 'Leelawadee UI',sans-serif;color:#26394b}img{max-width:100%}a{color:#075b9b}h1,h2,h3{line-height:1.3}.players{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}.players article{border:1px solid #c1d4e3;margin:4px;padding:8px;border-radius:7px}.players video{height:300px;width:100%;background:#182c39}.players h3,.players p{margin:2px}table{width:100%;border-collapse:collapse}td,th{padding:4px 6px;border:1px solid #cad7df;text-align:left;overflow-wrap:anywhere}th{background:#edf4f8}"
    css += ".players{grid-template-columns:repeat(auto-fill,minmax(220px,1fr))}.players video{display:block;height:auto;aspect-ratio:9/16}"
    (report / "report.html").write_text(
        '<!doctype html><html lang="th"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>ผลตรวจคลิปจากต้นฉบับ</title><style>'
        + css
        + "</style><main>"
        + markdown.markdown(md, extensions=["tables"])
        + "</main></html>",
        encoding="utf8",
    )
    return summary


async def verify_mp4(browser, work, report, n):
    stem = f"clip_{n:03}"
    dest = work / "final" / (stem + ".mp4")
    receipt = work / "verify" / (stem + ".json")
    if not dest.exists() or not receipt.exists():
        return
    verified = read(receipt)
    pid = verified["pair_id"]
    binding = read(report / "pairs" / (pid + "__binding.json"))
    if binding["pair_verdict"] != "PASS":
        raise ValueError(f"{stem} provider QA failed")
    if binding.get("wav_sha256") != verified.get("raw_wav_sha256"):
        raise ValueError(f"{stem} pickup not bound to checked original voice")
    sha = file_sha(dest)
    approved, caption_receipt = caption_approval(work, stem, sha, pid)
    if not approved:
        return
    receipt_sha = (
        verified.get("sha256")
        or verified.get("output_sha256")
        or verified.get("final_sha256")
    )
    if sha != receipt_sha:
        raise ValueError(f"{stem} final file hash differs from producer")
    ledger = read(work / "ledger" / (stem + ".json"))
    if ledger["picture_sha256"] != binding["picture_sha256"]:
        raise ValueError("Wrong picture selected")
    old = report / "logs" / (stem + "_playback.json")
    if old.exists():
        previous = read(old)
        if (
            (
                not caption_receipt
                or previous.get("ass_sha256") == caption_receipt["ass_sha256"]
            )
            and previous.get("poster_kind") == "native video frame"
            and previous.get("voice_gaps")
            and previous.get("bilingual_cta_checked") is True
            and (
                previous["sha256"],
                previous["pair_id"],
                previous["verdict"],
            )
            == (
                sha,
                pid,
                "PASS",
            )
        ):
            return
        save(
            report / "logs" / f"{stem}_{previous['sha256'][:12]}_previous.json",
            previous,
        )
    meta = await asyncio.to_thread(probe, dest)
    vid = [s for s in meta["streams"] if s["codec_type"] == "video"]
    aud = [s for s in meta["streams"] if s["codec_type"] == "audio"]
    if len(vid) != 1 or len(aud) != 1 or int(vid[0]["nb_frames"]) != ledger["frames"]:
        raise ValueError("Stream count or frame count mismatch")
    mix = await asyncio.to_thread(compare_final_audio, work, stem, dest, verified)
    gaps = await asyncio.to_thread(measure_voice_gaps, work, stem, verified)
    subtitle = work / "subs" / (stem + "_th_en.srt")
    if not subtitle.is_file():
        raise ValueError(f"{stem} bilingual subtitle file is missing")
    texts = subtitle.read_text(encoding="utf-8-sig")
    blocks = [
        segment.splitlines()
        for segment in texts.strip().split("\n\n")
        if segment.strip()
    ]
    if (
        not blocks
        or any(len(block) < 4 for block in blocks)
        or len(blocks) != verified["bilingual_cues"]
    ):
        raise ValueError(f"{stem} incomplete paired subtitles")
    script = read(work / "scripts" / (stem + ".json"))

    def normalize_caption(text):
        return re.sub(r"[^\u0e00-\u0e7fA-Za-z0-9]", "", text).lower()

    for language, index in (("th", 2), ("en", 3)):
        actual = normalize_caption("".join(block[index] for block in blocks))
        expected = normalize_caption(script["cues"][-1][language])
        if not expected or not actual.endswith(expected):
            raise ValueError(
                f"{stem} {language} CTA differs from the picture-locked script"
            )
    finished = read(work / "finished_receipts" / (stem + ".json"))
    cover = work / "covers" / (stem + ".png")
    ass_file = work / "subs" / (stem + ".ass")
    assets = {
        "cover": file_sha(cover),
        "audio": mix["master_sha256"],
        "subtitle_ass": file_sha(ass_file),
    }
    if (
        finished["asset_sha256"] != assets
        or finished["output_sha256"] != sha
        or finished["picture_sha256"] != ledger["picture_sha256"]
        or assets["cover"] != verified["cover_sha256"]
    ):
        raise ValueError(
            f"{stem} rendered assets differ from the current picture, cover, voice or subtitles"
        )
    page = await browser.new_page(viewport={"width": 1190, "height": 890})
    try:
        await page.goto((report / "report.html").as_uri())
        el = page.locator(f"#v{n}")
        await el.scroll_into_view_if_needed()
        before = await el.evaluate(
            """async v=>{const wait=(f,t)=>new Promise((ok,no)=>{const stop=Date.now()+t,i=setInterval(()=>{if(f()){clearInterval(i);ok()}else if(Date.now()>stop){clearInterval(i);no(Error('timeout'))}},40)});v.preload='auto';v.load();await wait(()=>v.readyState>=1,7000);await v.play();await wait(()=>v.currentTime>.7,7000);v.pause();return {path:v.getAttribute('src'),first_playhead_s:v.currentTime,duration_s:v.duration,width:v.videoWidth,height:v.videoHeight}}"""
        )
        await asyncio.to_thread(
            subprocess.run,
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                str(before["first_playhead_s"]),
                "-i",
                str(dest),
                "-frames:v",
                "1",
                "-vf",
                "scale=270:-2",
                "-threads",
                "1",
                "-q:v",
                "3",
                str(report / "media" / (stem + "_final.jpg")),
            ],
            check=True,
        )
        after = await el.evaluate(
            """async v=>{v.currentTime=Math.max(0,v.duration-.85);await v.play();await new Promise((ok,no)=>{if(v.ended)return ok();v.addEventListener('ended',ok,{once:true});setTimeout(()=>no(Error('final frame timeout')),6500)});return {ended:v.ended,terminal_playhead_s:v.currentTime,audio_bytes:v.webkitAudioDecodedByteCount||0,video_bytes:v.webkitVideoDecodedByteCount||0}}"""
        )
    finally:
        await page.close()
    expected_uri = dest.resolve().as_uri()
    if before["path"].startswith("file:"):
        path_matches = before["path"] == expected_uri
    else:
        path_matches = (report / before["path"]).resolve() == dest.resolve()
    playback_evidence = {
        "clip": n,
        "player_source": before["path"],
        "expected_uri": expected_uri,
        "path_matches": path_matches,
        "before": before,
        "after": after,
        "utc": utc(),
    }
    save(report / "logs" / f"clip_{n:03d}_playback_attempt.json", playback_evidence)
    if (
        not path_matches
        or abs(before["duration_s"] - ledger["duration"]) > 0.055
        or after["audio_bytes"] <= 0
        or not after["ended"]
    ):
        raise ValueError("Final player did not match locked video/audio")
    save(
        old,
        dict(
            verdict="PASS",
            utc=utc(),
            sha256=sha,
            pair_id=pid,
            clip=n,
            locked_sha256=binding["picture_sha256"],
            raw_provider_wav_sha256=binding["wav_sha256"],
            streams=[vid[0]["codec_name"], aud[0]["codec_name"]],
            bilingual_subtitle_sha256=file_sha(subtitle),
            subtitle_pairs=len(blocks),
            bilingual_cta_checked=True,
            cover_sha256=assets["cover"],
            ass_sha256=file_sha(work / "subs" / (stem + ".ass")),
            poster_kind="native video frame",
            explicit_ass_sizes=sorted(
                {
                    int(size)
                    for size in re.findall(
                        r"\\fs(\d+)",
                        (work / "subs" / (stem + ".ass")).read_text(
                            encoding="utf-8-sig"
                        ),
                    )
                }
            ),
            **mix,
            voice_gaps=gaps,
            **before,
            **after,
        ),
    )


async def playback(work, report, clips):
    sem = asyncio.Semaphore(3)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome", args=["--autoplay-policy=no-user-gesture-required"]
        )

        async def bounded(n):
            async with sem:
                await verify_mp4(browser, work, report, n)

        results = await asyncio.gather(
            *(bounded(n) for n in clips), return_exceptions=True
        )
        await browser.close()
        problems = [
            (n, str(r)) for n, r in zip(clips, results) if isinstance(r, BaseException)
        ]
        if problems:
            raise ValueError(problems)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--play", nargs="*", type=int)
    a = p.parse_args()
    w = a.work.resolve()
    r = a.report.resolve()
    snapshot = write_report(w, r)
    if a.play is not None:
        ready = set(snapshot["files_in_gallery"])
        clips = [n for n in (a.play or sorted(ready)) if n in ready]
        asyncio.run(playback(w, r, clips))
        snapshot = write_report(w, r)
    print(
        json.dumps(
            {
                k: snapshot[k]
                for k in (
                    "verdict",
                    "planned_clips",
                    "locked",
                    "selected_pairs",
                    "actual_mp4_count",
                    "playback_confirmed",
                )
            }
        )
    )
