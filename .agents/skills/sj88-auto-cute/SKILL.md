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
---

# SJ88 AutoCute Skill v6 (Voice8 + Google TTS 3.8 + MCP Server + Reliability Wave)

Complete AI-Agent short-form video production studio ported from `voice8.cutdee.com` and powered by
Google Gemini Vision + **Google TTS 3.8 (`gemini-3.8-flash-tts`)**, accessible via both CLI (12 commands)
and a native zero-dependency local **MCP Server** (`scripts/mcp_server.py`).

Platform reliability upgrades (path sanitize, ApiKeyRing cooldown, parallel frames/TTS, Whisper warm,
usage ledger, preset validation, TypedDict contracts, integration tests, pipeline module split):
see [`docs/RELIABILITY_AND_PLATFORM_UPGRADES.md`](../../../docs/RELIABILITY_AND_PLATFORM_UPGRADES.md).

## Prerequisites

1. **Google API keys**: stored only in local `.env` (gitignored — NEVER commit keys):
   ```env
   GOOGLE_TTS_API_KEYS=key1,key2,key3
   ```
2. **Pre-flight Check**: run `py -3.11 scripts/autocute.py doctor` anytime to inspect FFmpeg/NVENC, CUDA/Whisper cache, Thai font, disk space, and redacted API key slots.

## 12 Subcommands (Default = `render`)

| Command | Purpose | Cost / Speed |
| :--- | :--- | :--- |
| `doctor` | Pre-flight health check (`--ping-api` optional) | 0–1s, 0 TTS |
| `compliance` | Audit Thai copy against **TikTok Shop / Shopee / Thai FDA** rules (`--auto-safe-rewrite` optional) | 0 API (or 1 text call) |
| `audition` | Synthesize 3–6 candidate voices in parallel + interactive `audition.html` player | ~4s, short hook TTS |
| `draft` | Vision OCR/script + Social Pack + real-frame `*_cover_preview.jpg` | Vision only (0 TTS) |
| `render` | Full video or **Photo-to-Reel** render + Vocal Mastering + Clause-Aware WordSub + Export Matrix + `*_timeline.json` + QA Gate + ZIP | Vision + TTS + Whisper |
| `restyle` | Tier-0 instant re-burn of cover/custom cover/subs/platform/logo/end-card from cache | **~4s, 0 API / 0 Whisper** |
| `patch` | Smart incremental edit: Tier 0 (overlays only) or Tier 1 (new voice/script reusing `cut_base.mp4` + Vision ROIs!) | ~4s (T0) / ~10s (T1) |
| `translate` | Transcribe foreign speech (`--source-lang`) → localize to `--target-lang` → dub & sub | Whisper + Gemini + TTS |
| `clip-highlights` | Long video / live replay → top N viral 9:16 shorts via Whisper + Gemini highlight ranker + HTML Gallery | Whisper + 1 rank call |
| `batch` | Multi-product folder or CSV/JSON factory with SHA256 `--resume`, `report.html`, `--zip` | Skips cached SKUs |
| `watch` | Inbox folder automation (`--inbox inbox --output outbox`, supports `--once`) | Auto on new drops |
| `verify` | Standalone QA audit (LUFS/peak, SRT copy/fact guard, 5-frame Contact Sheet + UI HUD) | 0 API |

## Native Local MCP Server (9 Typed JSON Tools)

AI Agents can call SJ88 AutoCute directly via JSON-RPC 2.0 stdio with zero PowerShell escaping issues:
```powershell
py -3.11 scripts/mcp_server.py
```
Tools exposed: `autocute_doctor`, `autocute_list_catalog`, `autocute_compliance_check`, `autocute_audition`,
`autocute_draft`, `autocute_render`, `autocute_patch`, `autocute_translate`, `autocute_clip_highlights`.

## Quick Recipes

### 1. Pre-Flight Check & TikTok Shop / FDA Compliance Guard
```powershell
py -3.11 scripts/autocute.py doctor --ping-api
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
- `--look standard|appetizing_warm|viral_vivid|clean_beauty|tech_punch|film_moody` + `--motion dynamic --punch-zoom`
- Rich 6-kind motion-synced SFX (`impact_sub`, `whoosh_out` on cover exit, `whoosh`, `pop`, `riser`, `ding_cta`, plus optional `assets/sfx/<kind>.wav` drop-in!)

**Kinetic Text Animation Presets (`--text-anim` & optional `--sub-anim`, `--anim-speed fast|normal|smooth`)**:
- Opening Cover starts **100% solid at Frame 0 (`0.00s`)** for instant feed thumbnails, then **stagger-flies smoothly OUT**!
- `slide_alt` *(default)*: alternating Left/Right staggered fly-in & fly-out (cover ribbons + text locked pixel-for-pixel!)
- `slide_lr` / `slide_rl`: fly in Left→Right or Right→Left
- `whip_pan`: high-speed whip-in/out with kinetic `\fax` shear motion feel
- `slide_up` / `drop_in`: vertical glide-in / drop-in & exit
- `zoom_pop`: elastic spring `55% -> 108% -> 100%` enter + shrink exit
- `pop` / `none`: classic gentle pop or static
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

## Generated Image Covers

When the user requests generated artwork on video covers, create one fresh transparent title badge per output and include the requested title text in the image. Keep it small near the top so the source video remains visible; do not add product photography unless requested. Use `scripts/generate_cover_art_prompts.py` for a prompt per clip, call chat `image_gen` with only the style reference and transparent background, inspect the text and transparency, then pass the image as `cover_art_path` to `autocute_render` or `autocute_patch`. Verify the rendered opening frame and thumbnail because an API receipt alone does not prove a readable top overlay. See [cover art generation](../../../docs/COVER_ART_GENERATION.md). Do not silently fall back to the text-only cover when the user requested generated art.

## ข้อความ Shopee ในกรอบ 3:4

ใช้ `scripts/shopee_text_workflow.py` สำหรับงานเติมข้อความจากโฟลเดอร์วิดีโอที่ต้องรักษาภาพและเสียงต้นฉบับ ใส่ข้อความเปิดด้วย `--text` หรือใช้ `prepare` ดึงภาพ 3:4 ให้ดู แล้วเขียน JSON ระบุช่วงและตำแหน่งแยกตามไฟล์ `run` วัดกรอบตัวอักษรจริงก่อนเรนเดอร์ คงเฟรมและเวลาเดิม คัดลอกเสียงเดิม และตรวจ MP4 กับคู่ Browser/API ในเครื่อง ก่อนส่งให้เปิดภาพ 3:4 ดูการบังสินค้า ใบหน้า และฉลากจากไฟล์จริง ดู [คู่มือ Shopee](../../../docs/SHOPEE_TEXT_WORKFLOW.md)

## Continuous Single-Take Product Clips

ใช้ `scripts/single_take_workflow.py` เมื่อต้นฉบับหนึ่งไฟล์ต้องได้คลิปต่อเนื่องหนึ่งไฟล์ ทำ `prepare` ให้ภาพและจังหวะซูมเสร็จก่อน เปิด `review_queue.json` แล้วดูภาพจริง เขียนบทขายภาษาไทยและแปลซับอังกฤษจากสินค้าที่เห็น เก็บชื่อสินค้า ข้อเท็จจริงที่อ่านได้และเวลาที่เห็นในไฟล์บท เจน PNG โปร่งใสใหม่ตามชื่อเรื่องทุกคลิป

`run` ใช้ Google Gemini 3.8 TTS สร้างเสียงจากบทและคำกำกับที่เขียนไว้ ส่งข้อความเท่านั้น แล้วใช้ Whisper ในเครื่องจัดซับ ไทยเริ่ม 140 px และมีซับอังกฤษพร้อม CTA “ใครสนใจ กดตะกร้าด้านล่างได้เลยนะ” รักษาความเร็วพูด 1 เท่า ใช้คลื่นเสียงกับจุดเริ่มคำจัดช่วงพักให้พอดี ตรวจทุกเฟรมและเล่น MP4 จากหลักฐานคู่ UI/API ก่อน `export` ใช้ [คู่มือคลิปเดี่ยว](../../../docs/SINGLE_TAKE_WORKFLOW.md) สำหรับการเขียนบท ทำปก กลับมารันต่อ และเปลี่ยนเทก

## Varied Multi-Source Outputs

When each piece must be used once across outputs from one input folder, use `scripts/nonrepeat_workflow.py` for the whole batch. Set the duration and reserve guarded source ranges with `plan`. Call `run` to cut one temporary file per piece, lock the silent picture, record consumption, and remove used temporary files. Review the locked picture and write narration and subtitles for its timing. Pass the cover, audio and subtitle files with the reference picture SHA-256 to `finish --assets`. Use `plan --picture-only` for intentionally silent delivery.

Before delivery run `export` to check each planned piece ID occurs once in the ledger and source ranges do not overlap across clips. The gate also checks the staged file set, hashes, streams and temporary files. It uses source ranges and receipts for repeat detection. Use `verify` to audit the staged or exported batch. Include `report/report.html`, the shot table, and the findings on source coverage, overlap and any failed checks. See the [picture-first workflow](../../../docs/NONREPEAT_WORKFLOW.md) for the assets manifest, gate, report fields and troubleshooting.

For a folder of related videos, use `autocute_render` with `cut_mode=autocute`, select short shots from as many sources as fit each output, and inspect the actual rendered cuts. The default shot range is 1.2–1.8 seconds; set `target_sec` for the desired duration. The normal multi-output planner avoids overlapping source windows within an output and may reuse footage between outputs. `--outputs max` retains its separate cross-batch non-reuse policy. For original audio, the shot's own source audio follows each cut; silence trimming is skipped for the montage to preserve the planned shots. Supply one freshly generated `cover_art_paths` entry per output when using image covers. See [varied montage guide](../../../docs/VARIED_MONTAGE.md).

## Readable PNG Callouts

When the user requests image-based text during the video, create one fresh transparent PNG per message per output, with the exact Thai text rendered by image generation. Use `scripts/generate_callout_art_prompts.py`, generate each image in chat, visually verify spelling and alpha, and pass its `art_path`, text and time interval through MCP `callouts` or `callouts_by_output`. The renderer shows the PNG near the top up to 90% video width and 15% height. Inspect actual video frames at both callout times and outside the intervals. A missing or invalid PNG must fail; do not silently replace the requested image with plain text. See [PNG callout guide](../../../docs/CALLOUT_PNG_GENERATION.md).

## Mandatory Verification Checklist

For Thai voiceover clips in this chat workflow, deliver Thai/English bilingual subtitles by default
unless the user specifies different languages or opts out. Check every cue has both lines and inspect
the actual rendered frames, including the CTA. CLI/MCP bilingual translation must be explicitly
requested (`--bilingual-sub en` or `bilingual_sub: "en"`); translation errors must stop rendering.

For every product-sales clip in this chat workflow, include a spoken basket CTA and matching
subtitles unless the user explicitly requests otherwise. Generate a separate CTA take for each
output. Before delivery, run `scripts/verify_cta_delivery.py` on a manifest binding each video,
CTA WAV, subtitle SRT, text and start time. Fix every failed automated check and rerun it. Inspect
the rendered subtitle frames and listen to the actual clips separately; SRT text and waveform
correlation do not establish burned-in text, natural pronunciation, or human listening acceptance.
See [CTA audio and subtitle playbook](../../../docs/CTA_AUDIO_SUBTITLE_PLAYBOOK.md) for the
manifest contract, validation limits, evidence requirements, and the six-clip example.

1. Check `output/manifest.json` → `schema` is `sj88.autocute.manifest.v1`, `outputs[i].qa.passed == true`, `errors == []`, `qa.audio.integrated_lufs` in `-16.5..-13.0 LUFS` (even with BGM), `qa.visual_cover_diff.cover_visible_early == true`, `qa.audio.clipping_risk == false`.
2. Inspect `output/<stem>_qa_sheet.jpg`, `output/<stem>_subtitles.srt`, and `output/report.html` visually to verify clean Thai clause-aware WordSub, keyword pop-highlights, and zero UI/face/logo occlusion.
3. For restyle/patch, confirm `output/.cache/<stem>/state.json` exists with `schema: sj88.autocute.cache_state.v1`.
4. Never commit Google API keys; keep them exclusively in gitignored `.env`.
5. Invalid preset enums fail at load — fix against [references/catalog.md](./references/catalog.md) before re-running.
