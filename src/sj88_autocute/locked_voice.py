"""Picture-locked narration plans and provider contracts."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

from .google_tts_38 import resolve_style, VIP_VOICES
from .speech_delivery import prepare_speech_text

CTA = "ใครสนใจ กดตะกร้าด้านล่างได้เลยนะ"
MODELS = {"google": "gemini-3.8-flash-lite-tts", "omnivoice": "k2-fsa/OmniVoice"}
LOCAL_EVENTS = {
    "short pause": "… ",
    "long pause": "… ",
    "breath": "… ",
    "gasp": "[surprise-oh] ",
    "laugh": "[laughter] ",
    "laughter": "[laughter] ",
    "chuckle": "[laughter] ",
    "sigh": "[sigh] ",
}


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path: Path, value):
    import os

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def sha_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def body_hash(body: dict) -> str:
    return sha_bytes(
        json.dumps(
            body, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    )


def workspace_file(work, value):
    path = Path(value)
    return path if path.is_absolute() else work / path


def load_lock(work: Path, clip: int):
    name = f"clip_{clip:03d}"
    ledger = read(work / "ledger" / f"{name}.json")
    script = read(work / "scripts" / f"{name}.json")
    picture = workspace_file(work, ledger["picture_path"]).resolve(strict=True)
    if ledger["clip"] != clip or script["clip"] != clip or not ledger["shots"]:
        raise ValueError(f"{name}: clip or locked shot list differs")
    if (
        sha_file(picture) != ledger["picture_sha256"]
        or script["picture_sha256"] != ledger["picture_sha256"]
    ):
        raise ValueError(f"{name}: authored speech is not bound to this picture")
    if not script["cues"] or not all(
        c["th"].strip() and c["en"].strip() for c in script["cues"]
    ):
        raise ValueError(f"{name}: incomplete bilingual cue")
    if script["cues"][-1]["th"] != CTA:
        raise ValueError(f"{name}: missing required Thai basket invitation")
    return {**ledger, "picture_path": str(picture)}, script


def provider_plan(work: Path, clip: int, provider: str, pair_id: str | None = None):
    ledger, script = load_lock(work, clip)
    plain = " ".join(c["th"] for c in script["cues"])
    profile = script["tone_profile"]
    spoken, marked = prepare_speech_text(plain, profile, script["tagged_text"])
    if not re.search(r"<[^<>]+>", marked):
        raise ValueError(
            "A picture-locked delivery run requires an authored inline vocal event"
        )
    model = MODELS[provider]
    if provider == "google":
        model = script.get("google_model", model)
        voice = script["voice"]
        if voice not in VIP_VOICES or model not in (
            "gemini-3.8-flash-tts",
            "gemini-3.8-flash-lite-tts",
        ):
            raise ValueError("Unsupported Google TTS voice/model")
        style = resolve_style(profile, script["direction"])
        wire = marked
        body = {
            "model": model,
            "store": False,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": wire,
                            "annotations": [
                                {"type": "speech_metadata", "style": style}
                            ],
                        }
                    ],
                }
            ],
            "response_format": {
                "type": "audio",
                "mime_type": "audio/wav",
                "sample_rate": 24000,
            },
            "generation_config": {"speech_config": [{"voice": voice}]},
        }
    elif provider == "omnivoice":
        genders = {
            "Charon",
            "Puck",
            "Fenrir",
            "Orus",
            "Achird",
            "Sadachbia",
            "Iapetus",
            "Algenib",
            "Algieba",
            "Alnilam",
            "Enceladus",
            "Rasalgethi",
            "Sadaltager",
            "Schedar",
            "Umbriel",
            "Zubenelgenubi",
        }
        gender = "male" if script["voice"] in genders else "female"
        pitch = "high pitch" if profile == "playful" else "moderate pitch"
        style = script.get("omni_instruct", f"{gender}, young adult, {pitch}")
        valid = {
            "male",
            "female",
            "young adult",
            "middle-aged",
            "high pitch",
            "moderate pitch",
            "low pitch",
        }
        if any(t.strip() not in valid for t in style.split(",")):
            raise ValueError(
                "Use stock voice design attributes for the Thai local synthesizer"
            )
        voice = style

        def native_tag(m):
            value = m.group(1)
            if value not in LOCAL_EVENTS:
                raise ValueError(f"No native OmniVoice mapping for <{value}>")
            return LOCAL_EVENTS[value]

        wire = re.sub(r"<([^<>]+)>", native_tag, marked)
        if "<" in wire or ">" in wire:
            raise ValueError("Google angle events reached local voice input")
        duration = float(ledger["duration"])
        body = {
            "model": model,
            "mode": "design",
            "text": wire,
            "language": "Thai",
            "instruct": style,
            "duration": round(duration - (0.45 if duration >= 8 else 0.28), 3),
            "num_step": 32,
            "guidance_scale": 2.0,
            "seed": int(ledger["picture_sha256"][:8], 16) & 0x7FFFFFFF,
        }
        if pair_id:
            if not re.fullmatch(r"[A-Za-z0-9_-]{3,96}", pair_id):
                raise ValueError("Invalid take identifier")
            amendment = work / "voice_retakes" / f"{pair_id}.json"
            if amendment.is_file():
                change = read(amendment)
                if (
                    change["clip"] != clip
                    or change["picture_sha256"] != ledger["picture_sha256"]
                ):
                    raise ValueError(
                        "The corrective performance settings belong to a different picture"
                    )
                seed = change["seed"]
                if type(seed) is not int or not 0 <= seed <= 2147483647:
                    raise ValueError("Invalid local voice seed")
                reference = change["prior_pair"]
                if (
                    not re.fullmatch(r"[A-Za-z0-9_-]{3,96}", reference)
                    or reference == pair_id
                ):
                    raise ValueError("Missing original take")
                prior = read(work / "api" / reference / "response.json")
                if prior.get("wav_sha256") != change["prior_raw_sha256"]:
                    raise ValueError("Original take SHA differs")
                before = read(work / "api" / reference / "request.json")
                if (
                    before.get("clip") != clip
                    or before.get("picture_sha256") != ledger["picture_sha256"]
                    or before.get("provider") != "omnivoice"
                ):
                    raise ValueError(
                        "The original local take belongs to a different clip or picture"
                    )
                style = change.get("instruct", style)
                if any(t.strip() not in valid for t in style.split(",")):
                    raise ValueError("Invalid stock voice correction")
                voice = style
                body.update(seed=seed, instruct=style)
    else:
        raise ValueError(f"Unsupported voice provider {provider}")
    return {
        "clip": clip,
        "provider": provider,
        "mode": ("design" if provider == "omnivoice" else "gemini_38"),
        "model": model,
        "voice": voice,
        "spoken_text": spoken,
        "style": style,
        "tagged_text": wire,
        "authored_tagged_text": marked,
        "tone_profile": profile,
        "picture_sha256": ledger["picture_sha256"],
        "picture_duration_s": ledger["duration"],
        "body": deepcopy(body),
        "body_sha256": body_hash(body),
    }
