"""Single durable media worker for the studio."""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
import threading
import time
from pathlib import Path

import cv2

from . import store
from .media import MediaError, assemble, check_qr, file_hash, verify
from .settings import BUILD, DATA, job_dir
from .voice import clean_source_voice, detect_sections, edit_timeline, subtitle_cues

LOG = logging.getLogger("app2.worker")
AUTO_INPUT_MESSAGES = {
    "NARRATION_LENGTH": "เสียงพากย์ยาวกว่าคลิปนี้ กรุณาเลือกคลิปที่ยาวขึ้นแล้วอัปโหลดใหม่",
    "NARRATION_ALIGNMENT": "จัดซับให้ตรงกับเสียงพากย์ไม่ครบ กรุณาลองคลิปที่ยาวขึ้นหรือเห็นฉลากชัดขึ้น",
    "NARRATION_SCRIPT": "สร้างบทพากย์จากฉลากนี้ไม่สำเร็จ กรุณาลองคลิปที่เห็นฉลากชัดขึ้น",
    "NARRATION_CLAIM": "บทจากฉลากนี้ไม่ผ่านเกณฑ์ กรุณาเลือกคลิปที่แสดงชื่อและประเภทสินค้าชัดเจน",
    "NARRATION_CACHE_INVALID": "อ่านไฟล์เสียงพากย์ที่บันทึกไม่ได้ กรุณาเริ่มงานใหม่",
    "QR_TRACK": "ติดตามตำแหน่ง QR ไม่ครบ กรุณาปิด QR ในคลิปแล้วอัปโหลดใหม่",
}


def heartbeat() -> None:
    path = DATA / "worker.heartbeat"
    while True:
        path.write_text(str(time.time()), encoding="ascii")
        time.sleep(5)


def run_job(row) -> None:
    job_id = row["id"]
    folder = job_dir(job_id)
    source = folder / f"input{row['extension']}"
    opts = json.loads(row["settings"])
    metadata = json.loads(row["info"])
    try:
        with tempfile.TemporaryDirectory(prefix="render-", dir=folder) as run:
            scratch = Path(run)
            visual = source
            qr_protection = None
            if opts.get("auto_review"):
                from .auto_qr import prepare_auto_visual
                from .narration import reuse_verified_auto_take
                from .review_workflow import prepare_automatic_review

                if opts.get("workflow") != "creative":
                    raise MediaError("REVIEW_PROVENANCE", "การตั้งค่างานรีวิวไม่ครบ กรุณาเริ่มงานใหม่")
                if not source.is_file() or file_hash(source) != metadata["sha256"]:
                    raise MediaError("SOURCE_MISMATCH", "ตรวจสอบไฟล์ต้นฉบับที่อัปโหลดไม่ได้ กรุณาอัปโหลดใหม่")
                prepared = prepare_automatic_review(source, job_id, metadata, opts)
                if prepared is not opts:
                    store.save_render_settings(job_id, row["attempts"], prepared)
                    opts = prepared
                visual, qr_protection = prepare_auto_visual(source, scratch, source_sha256=metadata["sha256"])
                scanned = qr_protection["sampled_frames"]
                reuse_verified_auto_take(folder / "narration", opts["narration_text"],
                                         owner=row["owner"], source_sha256=metadata["sha256"])
            else:
                scanned = check_qr(source)
            if opts.get("workflow") == "creative":
                from .creative_job import render_job

                final, receipt, cues = render_job(visual, scratch, folder, opts, metadata, job_id)
                if opts.get("auto_review"):
                    review = opts["review_draft"]
                    if (receipt.get("review_draft") != review
                            or receipt.get("narration", {}).get("script_sha256") != review["script_sha256"]):
                        raise MediaError("NARRATION_PROVENANCE", "ตรวจสอบความตรงกันของบทกับเสียงพากย์ไม่ได้ กรุณาเริ่มงานใหม่")
                    receipt["narration"].setdefault("reused", False)
                    receipt.update(auto_review=True, review_title=opts["review_title"], qr_protection=qr_protection)
                publish_result(job_id, folder, scratch, final, receipt, cues, metadata, scanned)
                return

            speech_result = detect_sections(source, metadata["duration"], metadata["has_audio"])
            timeline = edit_timeline(speech_result, opts.get("edit_mode", "auto"))
            sections = timeline["sections"]
            has_speech = speech_result["speech_seconds"] > 0
            sound, denoise = clean_source_voice(source, scratch, sections) if has_speech else (None, {})
            cues, language = (subtitle_cues(source, sections, opts.get("caption_language", "auto"))
                              if opts["subtitles"] and has_speech else ([], None))
            if opts["subtitles"] and has_speech and not cues:
                raise MediaError("NO_CAPTIONS", "ถอดคำพูดไม่ได้ ลองใช้คลิปที่เสียงชัดขึ้นหรือเลือกทำคลิปแบบปิดซับ")
            final, plain, encoder = assemble(source, scratch, sections, sound, opts, cues, has_audio=metadata["has_audio"])
            store.mark_verifying(job_id)
            receipt = verify(source, final, plain, expected=timeline["kept_seconds"], audio=metadata["has_audio"],
                             cover=opts["cover"], cues=cues, speech=has_speech, denoise=denoise)
            if not receipt["verified"]:
                failed = ", ".join(key for key, value in receipt["checks"].items() if not value)
                LOG.warning("%s verify rejected %s luma=%s cover=%s",job_id,failed,receipt["luma"],receipt["cover"])
                raise MediaError("VERIFY_FAILED", "วิดีโอยังไม่ผ่านการตรวจคุณภาพ กรุณาตรวจต้นฉบับหรือค่าปกแล้วลองใหม่")
            receipt.update(encoder=encoder, speech=has_speech, audio_seconds_kept=timeline["kept_seconds"],
                           timeline=timeline, speech_seconds=speech_result["speech_seconds"], subtitle_language=language)
            publish_result(job_id, folder, scratch, final, receipt, cues, metadata, scanned)
    except MediaError as exc:
        LOG.info("%s failed %s", job_id, exc.code)
        message = AUTO_INPUT_MESSAGES.get(exc.code, str(exc)) if opts.get("auto_review") else str(exc)
        store.finish(job_id, error=message, error_code=exc.code)
    except Exception as exc:
        LOG.exception("%s worker error", job_id)
        message = ("ตัดเสียงรบกวนไม่สำเร็จ กรุณาลองอีกครั้ง" if "DeepFilter" in str(exc)
                   else "ตัดต่อไม่สำเร็จ ลองอีกครั้งหรือเลือกไฟล์ใหม่")
        store.finish(job_id, error=message)


def publish_result(job_id, folder, scratch, final, receipt, cues, metadata, scanned) -> None:
    receipt.update(sha256=file_hash(final), size_bytes=final.stat().st_size, build=BUILD,
                   qr_sampled_frames=scanned, source_sha256=metadata["sha256"])
    if cues:
        captions = scratch / "captions.srt"
        receipt["subtitle_sha256"] = file_hash(captions)
        captions.replace(folder / "result.srt")
    final.replace(folder / "result.mp4")
    store.finish(job_id, receipt=receipt)
    LOG.info("%s verified sha256=%s", job_id, receipt["sha256"])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cv2.setNumThreads(2)
    store.initialize()
    store.resume_interrupted()
    threading.Thread(target=heartbeat, daemon=True).start()
    cleanup = 0
    while True:
        if time.time() >= cleanup:
            for job_id in store.expired():
                shutil.rmtree(job_dir(job_id), ignore_errors=True)
            cleanup = time.time() + 60
        job = store.next_job()
        if job:
            run_job(job)
        else:
            time.sleep(.7)


if __name__ == "__main__":
    main()
