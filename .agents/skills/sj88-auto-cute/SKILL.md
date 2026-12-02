---
name: sj88-auto-cute
description: >-
  Use this skill whenever the user asks to edit, cut, add on-screen Thai or bilingual text/covers/subtitles,
  turn product photos into reels, clip long videos into viral shorts, check TikTok Shop/Shopee/Thai FDA
  ad compliance, translate/dub foreign clips, audition voices, or batch-produce short-form product/review
  videos in this repository using Voice8 skills and Google TTS 3.8 (gemini-3.8-flash-tts). Supports
  commercial vocal mastering presets (tiktok_punch/broadcast/podcast_warm/asmr_soft), clause-aware Thai
  WordSub + keyword pop-highlighting, e-commerce compliance guard + auto-safe rewrite, long-video viral
  highlight clipper, one-shot multi-platform export matrix (TikTok/Reels/Shorts/1:1/4:5), editable
  storyboard timeline JSON, local JSON-RPC 2.0 MCP server, Photo-to-Reel, PNG logo overlay, animated CTA
  end-cards, CV shot quality scoring, TikTok/Reels/Shorts UI safe-zones, Ken Burns & xfade, procedural SFX
  & Mood BGM, 55 cover templates, multi-language translate + bilingual subtitles, smart 3-tier patch,
  doctor, atomic SKU naming, watch daemon, resumable batch factory, HTML QA Gallery, and ZIP export.
  DEFAULT PRODUCTION PATH is the TTS-only workflow: the agent reads the frames and writes the script,
  covers, callouts and EN subtitle lines itself; the Google Gemini key is used for TTS voice generation only.
---

สำหรับงานรีวิวสินค้าจากโฟลเดอร์ในแชท อ่าน [สกิลตัด Reels จากแชท](../sj88-chat-reels/SKILL.md) เพื่อเริ่ม batch ใหม่ ขอตรวจบทก่อนพากย์ หรือแก้ภาพด้วยเทกเดิมในเครื่อง

# SJ88 AutoCute Skill v5 (Voice8 + Google TTS 3.8 + MCP Server)

Complete AI-Agent short-form video production studio ported from `voice8.cutdee.com` and powered by
**Google TTS 3.8 (`gemini-3.8-flash-tts`)** plus agent-authored content, accessible via both CLI (12 commands)
and a native zero-dependency local **MCP Server** (`scripts/mcp_server.py`).
Gemini Vision / Gemini text models exist in the code base but are **off by default** (user policy — see the next section).

## Prerequisites

1. **Google API keys**: stored only in local `.env` (gitignored — NEVER commit or print keys):
   ```env
   GOOGLE_TTS_API_KEYS=key1,key2,key3
   ```
   The key is used for **one thing only — `gemini-3.8-flash-tts` voice generation** (Free Tier: 10 requests per day per key).
   List slots with `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py` (add `--ping` once per batch to test each key with a real TTS request).
   Do not run `doctor --ping-api`: it sends a non-TTS request with every key.
2. **Pre-flight Check**: run `py -3.11 scripts/autocute.py doctor` (without `--ping-api`) anytime to inspect FFmpeg/NVENC, CUDA/Whisper cache, Thai font and disk space.
3. **Local Whisper large** for subtitle timing: `openai/whisper-large-v3-turbo` via `transformers` (downloaded once, ~1.6 GB, on first use).

## Default Production Path — TTS-only Workflow (Gemini = voice only)

**Rule: the Google Gemini key is used only to generate voice (`gemini-3.8-flash-tts`).** Never call Gemini Vision or a Gemini
text model for frames, labels, scripts, covers, callouts, translations, compliance rewrites or highlight ranking. Full step-by-step
(quota, script rules, verification, real batch log): **[docs/WORKFLOW_TTS_ONLY.md](../../../docs/WORKFLOW_TTS_ONLY.md)**.

| Step | Do | Command (from the repo root) | API |
| :--- | :--- | :--- | :--- |
| 0 | Keys in `.env`; test slots once | `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py [--ping]` | `--ping`: 1/key |
| 1 | **Read the clip yourself**: 12-frame contact sheets, 4 opening frames, sharp label crops → open with the Read tool | `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4` | 0 |
| 2 | Pick the animation set per clip (cover / text-anim / sub-style / transition / look) | — | 0 |
| 3 | **Write `output/<batch>/content.json`**: voice-over as 2–3-word phrases `["ไทย", "English"]` (1 phrase = 1 subtitle cue, ≤ 15 chars), cover lines, callouts, product boxes, social pack, optional `sfx` plan and `fx` events (effects on the product itself) | copy [references/tts_only_example.content.json](./references/tts_only_example.content.json) | 0 |
| 4 | Offline checks: cue splitting, script length vs clip, compliance, TTS text → **`hard problems=0`** | `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_check.py --content output/<batch>/content.json --all` | 0 |
| 5 | Optional rehearsal of the visuals with an existing voice file | `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content … --out output/_dry_<batch> --dry-voice <old voice_raw.wav> <STEM>` | 0 |
| 6 | **Render** (first clip alone, then the rest) — blocks every Gemini text endpoint | `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content … --out output/<batch> <STEM…>` | **1 TTS/clip** |
| 7 | **Verify** → `RESULT: PASS`, then view `*_qa_sheet.jpg`, `*_moments.jpg`, `*_sub_sync.jpg` | `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_verify.py --content … --out output/<batch> --frames output/_frames/verify --asr` | 0 |
| 8 | Deliver: Reels → `output/Real/<NNNNN>/`; report in Thai incl. what the user must confirm by ear | — | 0 |

Never spend TTS before step 4 passes. Re-render with an unchanged script via `--reuse-voice --force` (0 API; the real take is journaled to
`tts_take.json` right after the TTS call, so a render that crashes later resumes from the same voice); `--extra=--flag --extra=value` appends CLI flags.

### Content rules the agent must satisfy (all checked offline by `tts_only_check.py`)

- **Voice-over = list of phrases `["ไทย", "English"]`; 1 phrase = 1 subtitle cue.** Every space-separated phrase must tokenise to **2–3 words**;
  a 2-word phrase is **≥ 7 characters**, a 3-word phrase **≤ 15 characters** (count vowels and tone marks; a spaced `ๆ` counts too).
  Never end a phrase with a connector (`ก็ กับ จาก ที่ ใน ของ เพื่อ และ แต่ ว่า เป็น จะ ต้อง ไม่ ให้ คือ`) — the WordSub chunker drags it into the
  next cue and the subtitle breaks mid-word. Trailing intensifiers (`เลย มาก จริง เต็ม นะ`) are fine. Write foreign words in Thai spelling
  and add product terms to `extra_tokens`. If a phrase breaks the rules, reword it.
- **Script length** (characters without spaces) must sit in the natural-fit window the check prints for the clip: about 239–259 chars for
  a 22 s clip, 272–296 for 25 s, 283–308 for 26 s (TTS 3.8 reads these short-phrase scripts at 10.2–11.3 chars/s). Longer → the pipeline
  speeds the voice up to ~1.12×; shorter → it speeds the video up instead.
- **Only facts readable on the label or visible in the clip** — no prices or promos. Avoid TikTok Shop / Thai FDA blockers
  (`หายขาด รักษาโรค ขาวถาวร ผอมทันที เห็นผลทันที การันตีผล 100% ปลอดภัย 100% ดีที่สุดในโลก อันดับ 1 ของโลก แอดไลน์ ทักแชท อินบ็อกซ์ โอนเงิน
  ช้อปปี้ เฟซบุ๊ก lazada`): a violation would need a Gemini rewrite, which the driver blocks.
- `cover_lines`: 3 lines, ≤ 22 chars each · `callouts`: 3–4 pills, ≤ 24 chars, start ≥ 3.3 s, ≥ 0.3 s apart, end ≥ 0.25 s before the clip ends,
  matching what is spoken/seen at that moment · `product_boxes`: 1–2 boxes `[x1, y1, x2, y2]` in 0–1 frame coordinates measured on the 4
  opening frames (whole pouch + main food picture) · `social_pack`: no competitor platform names.
- Structure of a 20–26 s review: hook in the first 3 s (talk to the viewer, not a brand-first ad) → product + brand → label facts →
  how to use → CTA ("กดตะกร้าเหลืองเลย!").
- Keys pasted in chat go straight into `.env` (newest first, older keys kept as backup) — never echo a key value.

### What a finished clip must show

- `tts_only_verify.py` prints `RESULT: PASS`; every export (tiktok, reels, clean 1:1) has `QA passed=True warn=[]`, `cues N/N exact N`
  (N = phrase count), LUFS between −16.5 and −13.
- `--asr` report: 10–12 chars/s, similarity ≥ 0.6, transcript contains every phrase; `final-mix sync` max ≤ 0.5 s. A `rushed take (> 12.5 chars/s)`
  or a garbled product name means one new take: add an unhurried `tts_style` and run with `--force` for that clip only.
- Deliver Reels to `output/Real/<NNNNN>/` (the user's numbered batch folders) and report in Thai what still needs the user's own confirmation:
  taste/usage claims not printed on the label, names read from a blurry label, and everything about the voice (the agent cannot listen).

## 12 Subcommands (Default = `render`)

"Gemini text?" marks commands that call a Gemini Vision / text model — they are **off by default** (use the TTS-only workflow above)
and may only be used when the user explicitly re-enables them for that request.

| Command | Purpose | Cost / Speed | Gemini text? |
| :--- | :--- | :--- | :--- |
| `doctor` | Pre-flight health check (`--ping-api` optional — a non-TTS request per key, do not use) | 0–1s, 0 TTS | no |
| `compliance` | Audit Thai copy against **TikTok Shop / Shopee / Thai FDA** rules (`--auto-safe-rewrite` optional) | 0 API | only with `--auto-safe-rewrite` when copy violates |
| `audition` | Synthesize 3–6 candidate voices in parallel + interactive `audition.html` player | ~4s, short hook TTS | no |
| `draft` | Vision OCR/script + Social Pack + real-frame `*_cover_preview.jpg` | Vision only (0 TTS) | **yes** |
| `render` | Full video or **Photo-to-Reel** render + Vocal Mastering + Clause-Aware WordSub + Export Matrix + `*_timeline.json` + QA Gate + ZIP | Vision + TTS + Whisper | **yes**, unless the TTS-only driver (`render --from-draft`) is used |
| `restyle` | Tier-0 instant re-burn of cover/custom cover/subs/platform/logo/end-card from cache | **~4s, 0 API / 0 Whisper** | no |
| `patch` | Smart incremental edit: Tier 0 (overlays only) or Tier 1 (new voice/script reusing `cut_base.mp4` + Vision ROIs!) | ~4s (T0) / ~10s (T1) | no |
| `translate` | Transcribe foreign speech (`--source-lang`) → localize to `--target-lang` → dub & sub | Whisper + Gemini + TTS | **yes** |
| `clip-highlights` | Long video / live replay → top N viral 9:16 shorts via Whisper + Gemini highlight ranker + HTML Gallery | Whisper + 1 rank call | **yes** |
| `batch` | Multi-product folder or CSV/JSON factory with SHA256 `--resume`, `report.html`, `--zip` | Skips cached SKUs | **yes** (runs `render`) |
| `watch` | Inbox folder automation (`--inbox inbox --output outbox`, supports `--once`) | Auto on new drops | **yes** (runs `render`) |
| `verify` | Standalone QA audit (LUFS/peak, SRT copy/fact guard, 5-frame Contact Sheet + UI HUD) | 0 API | no |

## Native Local MCP Server (9 Typed JSON Tools)

AI Agents can call SJ88 AutoCute directly via JSON-RPC 2.0 stdio with zero PowerShell escaping issues:
```powershell
py -3.11 scripts/mcp_server.py
```
Tools exposed: `autocute_doctor`, `autocute_list_catalog`, `autocute_compliance_check`, `autocute_audition`,
`autocute_draft`, `autocute_render`, `autocute_patch`, `autocute_translate`, `autocute_clip_highlights`.
`autocute_draft` / `autocute_translate` / `autocute_clip_highlights` need Gemini text; `autocute_render` needs it too unless it is
given a hand-written `from_draft` and runs without `--bilingual-sub` — and none of them enforce the block. Render through the
TTS-only workflow instead.

## Quick Recipes

> **The `render` / `draft` / `clip-highlights` recipes below call Gemini Vision/text** (script, callouts, cue translation).
> They are kept for users who opt in. For production use the **TTS-only workflow** above — it reaches the same output
> (same preset, motion kit, export matrix) with 0 Gemini text calls and 1 TTS request per clip.
> Skip `doctor --ping-api` (non-TTS request per key); test keys with `tts_only_keys.py --ping` instead.

### 1. Pre-Flight Check & TikTok Shop / FDA Compliance Guard
```powershell
py -3.11 scripts/autocute.py doctor
py -3.11 scripts/autocute.py compliance --compliance tiktok_shop --auto-safe-rewrite --text "ครีมนี้ขาวถาวรใน 3 วัน หายขาด 100% แอดไลน์สั่งเลย"
```

### 2. Full v6 Viral Edition Render (Challenge Hook + Hormozi Pill + Vector Icons + Basket CTA + Progress Bar + Dynamic Punch-Zoom + Appetizing Warm Look!)
```powershell
py -3.11 scripts/autocute.py render --input input --output output `
  --preset presets/spicy_review.json --platform tiktok `
  --hook-framework challenge --sub-style hormozi_pill --reaction-icons `
  --progress-bar --basket-cta "กดตะกร้าเหลือง!" `
  --motion dynamic --punch-zoom --look appetizing_warm --transition whip `
  --text-anim slide_alt --audio-master tiktok_punch --bgm-mood cooking --sfx `
  --compliance tiktok_shop --auto-safe-rewrite --bilingual-sub en `
  --export-matrix tiktok,reels,clean:1:1 `
  --end-card "กดตะกร้าเลย!" --end-card-sub "ส่งไว ของแท้" --zip
```

**v6 Viral Retention Controls**:
- `--hook-framework auto|pain_to_payoff|curiosity_gap|challenge|secret_hack|pov_story` + `--loop-ending`
- `--sub-style hormozi_pill|word_bounce` (106px active-word pop pill + 116% bounce) + `--reaction-icons` (flame/star/bolt vector badges)
- `--progress-bar` (smooth 0→100% top retention bar) + `--basket-cta "กดตะกร้าเหลือง!"` (lower-left bouncing arrow CTA pointer)
- `--look standard|appetizing_warm|viral_vivid|clean_beauty|tech_punch|film_moody|teal_orange` + `--motion dynamic --punch-zoom`
- Rich 11-kind motion-synced SFX (`impact_sub`, `whoosh_out` on cover exit, `whoosh`, `pop`, `riser`, `ding_cta`, plus `swish`, `boing`, `zip`, `boom`, `ding` — the last five are reached through the
  content file's `sfx` plan (`remap` / `on_phrase` / `extra`) in the TTS-only workflow — plus optional `assets/sfx/<kind>.wav` drop-in!)
- Product FX on the food/product itself (`--fx-json` or the content file's `fx` block): `sparkle`, `shine`, `flame` anchored to a spoken phrase (`at`) inside a normalised `box` that can follow a moving subject (`box_end`); drawn underneath subtitles/callouts, 0 API — check placement on `output/_frames/verify/<STEM>_fx.jpg`. With `seed_at` the effect follows the subject on its own (box in source coordinates at that source time).
- Presenter clips: `--cover-position bottom` (+ `--cover-scale 0.72–0.78` when the product name sits mid-frame) so the cover hides neither the face nor the name.
- Talking clips (the presenter speaks and the voice stays — user rule 2026-11-29): content block `"audio": "speech"` (0 TTS). The engine cuts dead air on Silero voice activity (pauses > 0.6 s → 0.35 s, shots of `--seg-min`..`--seg-max` cut at their quietest point, lips and words stay together), `phrases` is the CLEANED transcript (fillers out, homophones corrected; the 2–3-word rules still apply, no length window), and callouts / `fx.start` / `sfx.extra` are timed on the OUTPUT timeline — survey with `scripts/tts_only_speech.py --input … --asr --json …` (≈30 s GPU, 0 API) and write them from that. Verify must PASS with `speech-track sync max off` ≤ 1.0 s; report the transcript words that were uncertain (homophones such as ลอด/หลอด, ปัก/ปลัก) so the user can confirm them by ear.
- Noise removal on talking clips (user request 2026-11-29 "เพิ่มตัดเสียงรบกวนด้วยได้ไหม"): after the dead-air cut the speech track is denoised by **DeepFilterNet3** (`--speech-denoise auto` by default; `audio_dsp/denoise.py`, model bundled, helper process, sample-aligned) and falls back to FFmpeg `afftdn` when it is not installed. `tts_only_check.py` prints the tool, verify prints `denoise … | noise floor A -> B dBFS` (10th-percentile level of the pause frames, source vs the cut track). Measure — never describe how it sounds; do not stack gates/EQ on top; a delivered talking clip that reports `afftdn` means the network is not installed (see `docs/TROUBLESHOOTING.md`).
- Subtitle readability (both kinds of clip): each word's end is held until the next word starts (≤ 1 s apart) or lingers 0.25 s, and no cue is shorter than 0.50 s (`MIN_WORD_CUE`) — the engine does it; never pad phrases to get longer cues.
- TTS clips: callouts are first timed on a planned timeline (≈10.8 chars/s), so after the real take RE-TIME every callout from `<STEM>_reels.srt` (start = the cue of the phrase it talks about − 0.15 s, first callout ≥ 3.2 s because the opening cover hides it) and re-render with `--reuse-voice --force` (0 API) before delivering; check them on `_moments.jpg`.
- 4K sources → 1080p: `--zoom-max 1.9` (hi-res working frame, sharp punch-ins) and `--exposure auto` (measured light correction in front of the look — a clip never comes out darker than its source); the verify line `light out … src …` must not fail.
- Anything that must be hidden (a QR code, a phone number, a rival logo) → the content file's `censor` block: `{at, box, since?, until?}` read off a gridded frame (whole badge), checked with `scripts/tts_only_seed.py --input … --at … --box x1 y1 x2 y2 --out …` (the box is drawn back on a zoomed frame) before it is used; after rendering run `scripts/tts_only_qr_audit.py --content …` (independent per-frame coverage audit, must print `RESULT: PASS`). The tracker follows it (template + red-badge finder) and a smiley sticker covers it on top of every overlay; check `output/_frames/verify/<STEM>_censor.jpg` and `censor Ns` after every render. QR detectors do not work on these clips — seeds are given by eye.

**Kinetic Text Animation Presets (`--text-anim` & optional `--sub-anim`, `--anim-speed fast|normal|smooth`)**:
- Opening Cover starts **100% solid at Frame 0 (`0.00s`)** for instant feed thumbnails, then **stagger-flies smoothly OUT**!
- `slide_alt` *(default)*: alternating Left/Right staggered fly-in & fly-out (cover ribbons + text locked pixel-for-pixel!)
- `slide_lr` / `slide_rl`: fly in Left→Right or Right→Left
- `whip_pan`: high-speed whip-in/out with kinetic `\fax` shear motion feel
- `slide_up` / `drop_in`: vertical glide-in / drop-in & exit
- `zoom_pop`: elastic spring `55% -> 108% -> 100%` enter + shrink exit
- `pop` / `none`: classic gentle pop or static
- `blur_zoom`: focus pull — blurred 124% -> sharp 100% in, blur to 64% out (cinematic)
- `bounce_drop`: cartoon drop with squash & stretch on landing, leaps out stretched
- `flip_in`: 3D flip in from the side, flips out the other way (cover lines stagger their flips)
- Preview any preset in ~4s with **0 TTS / 0 API** via `restyle --cache output/.cache/<stem> --text-anim whip_pan --suffix whip`!

### 3. Re-render from Edited Storyboard/Timeline JSON
```powershell
# Every render exports output/<stem>_timeline.json — edit script/cuts/callouts/SFX then re-render:
py -3.11 scripts/autocute.py render --input input --output output --from-timeline output/VID_20261126_213148_timeline.json
```

### 4. Long-Video Viral Highlight Clipper (Live / Podcast / Review → Top N Shorts)
```powershell
py -3.11 scripts/autocute.py clip-highlights --input long_live.mp4 --output output/shorts --highlights 3 --hl-min 15 --hl-max 40 --audio-mode original --platform tiktok
```

### 5. Voice Audition, Smart `patch`, Photo-to-Reel, `translate`, `batch`, `watch`
```powershell
py -3.11 scripts/autocute.py audition --text "ซอสเคลือบไก่เผ็ด x2 แค่คลุกก็ฉ่ำ!" --voices Zephyr,Laomedeia,Puck --delivery-style "ผู้หญิงวัยรุ่น สดใส"
py -3.11 scripts/autocute.py patch --cache output/.cache/VID_... --voice Puck --bgm-mood upbeat
py -3.11 scripts/autocute.py --input product_photos_dir --output output --platform tiktok --bgm-mood upbeat --end-card "ช้อปเลย!"
py -3.11 scripts/autocute.py translate --input douyin_clip.mp4 --output output --target-lang th --bilingual-sub en
py -3.11 scripts/autocute.py batch --input jobs.csv --output output --resume --zip
py -3.11 scripts/autocute.py watch --inbox inbox --output outbox --once
```

Full catalog: [references/catalog.md](./references/catalog.md).

## Mandatory Verification Checklist

1. **TTS-only renders**: run `tts_only_verify.py --content … --out … --frames output/_frames/verify --asr` — it must print `RESULT: PASS`
   (QA of every export, cue count == phrase count with the authored Thai + English lines, cover/overlap, pacing) — then view
   `<STEM>_moments.jpg` (cover, callouts, basket CTA, end card), `<STEM>_sub_sync.jpg` (subtitle switches at the cue boundaries)
   and `<STEM>_fx.jpg` (every product FX event at its start and middle — effects must sit on the product).
2. Check `output/manifest.json` → `outputs[i].qa.passed == true`, `errors == []`, `qa.audio.integrated_lufs` in `-16.5..-13.0 LUFS` (even with BGM), `qa.visual_cover_diff.cover_visible_early == true`, `qa.audio.clipping_risk == false` — for **every** export (tiktok, reels, clean 1:1).
3. Inspect `output/<stem>_qa_sheet.jpg`, `output/<stem>_subtitles.srt`, and `output/report.html` visually to verify clean Thai clause-aware WordSub, keyword pop-highlights, and zero UI/face/logo occlusion.
4. TTS takes cannot be heard by the agent: read the `--asr` transcript (local Whisper large) and tell the user which product names / claims to confirm by ear.
5. Never commit Google API keys; keep them exclusively in gitignored `.env` — and use them for TTS voice generation only.
