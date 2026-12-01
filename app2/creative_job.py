"""Render a narrated cut while retaining the studio's verified export gate."""

from __future__ import annotations

from pathlib import Path

from sj88_autocute.audio_dsp.sfx import mix_sfx_into_wav

from . import store
from .creative_visual import render_creative
from .media import MediaError, assemble, inspect_video, verify
from .narration import synthesize


def render_job(source: Path, scratch: Path, folder: Path, options: dict, metadata: dict, job_id: str):
    source_seconds = metadata["duration"]
    if source_seconds < 6:
        raise MediaError("CREATIVE_DURATION", "โหมดตัดต่อพร้อมพากย์รองรับคลิปตั้งแต่ 6 วินาที")

    voice, cues, narration = synthesize(options["narration_text"], scratch, cache_dir=folder / "narration")
    voice_seconds = float(narration["duration_seconds"])
    if voice_seconds > source_seconds:
        raise MediaError("NARRATION_LENGTH", "บทพากย์ยาวกว่าคลิป กรุณาสร้างงานใหม่ด้วยบทพากย์ที่สั้นลง")

    video = scratch / "cut.mp4"
    encoder, creative = render_creative(source, video, source_seconds=source_seconds,
                                        target_seconds=min(source_seconds, max(6.0, voice_seconds + 0.15)))
    duration = inspect_video(video)["duration"]
    events = [(event["at"], "whoosh") for event in creative["effects"] if event["at"] + 0.12 < voice_seconds]
    mixed = scratch / "voice-and-effects.wav"
    sfx = mix_sfx_into_wav(voice, events, mixed, sfx_volume=0.13)
    creative["sound_effects"] = {**sfx, "events":events if sfx["sfx_used"] else []}
    active_cues = cues if options["subtitles"] else []
    final, plain, final_encoder = assemble(source, scratch, [], mixed, options, active_cues, has_audio=True,
                                           prepared_encoder=encoder)
    store.mark_verifying(job_id)
    receipt = verify(source, final, plain, expected=duration, audio=True, cover=options["cover"],
                     cues=active_cues, speech=False, denoise={})
    checks = receipt["checks"]
    checks["narrated_audio"] = checks.pop("original_audio") and voice_seconds <= receipt["media"]["duration"] + 0.07
    checks.pop("speech_cleanup")
    checks["cuts_zoom_and_effects"] = bool(creative["cut_count"] >= 2 and creative["effects"]
                                           and creative["zoom_range"][1] - creative["zoom_range"][0] >= 0.12)
    if not all(checks.values()):
        failures = ", ".join(name for name, passed in checks.items() if not passed)
        raise MediaError("VERIFY_FAILED", f"ไฟล์ตัดต่อยังไม่ผ่านการตรวจ ({failures})")
    receipt.update(verified=True, workflow="creative", audio="narration", speech=True, subtitle_language="th",
                   encoder=final_encoder, tts_requests=narration["tts_requests"], narration=narration, creative=creative)
    if draft := options.get("review_draft"):
        receipt["review_draft"] = draft
    return final, receipt, active_cues
