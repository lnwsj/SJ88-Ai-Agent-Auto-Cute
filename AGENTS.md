# SJ88-Ai-Agent-Auto-Cute — Agent Instructions (v5 + Kinetic Motion + TTS-only Workflow)

This repository packages Voice8 (`voice8.cutdee.com`) short-form video editing, kinetic Thai/bilingual
cover & subtitle rendering, Thai e-commerce compliance checks, long-video viral highlight clipping,
Google TTS 3.8 (`gemini-3.8-flash-tts`) voiceover workflows, and a native local JSON-RPC 2.0 MCP Server
into a reusable AI Agent studio.

## Primary Skill & Documentation

- For a local chat request to turn a new shoot into narrated product Reels, use the [Thai chat Reels skill](.agents/skills/sj88-chat-reels/SKILL.md) alongside the primary editing skill. The [offline handbook](docs/CHAT_REELS_LUNA.html) and [PowerShell runbook](.agents/skills/sj88-chat-reels/references/runbook.md) cover script-only previews, fresh takes, offline visual fixes, final-file verification and numbered delivery.
- Always activate and follow [.agents/skills/sj88-auto-cute/SKILL.md](.agents/skills/sj88-auto-cute/SKILL.md)
  when editing videos, adding animated Thai/bilingual text/covers/subtitles, or generating voiceovers.
- **Production workflow (default):** [docs/WORKFLOW_TTS_ONLY.md](docs/WORKFLOW_TTS_ONLY.md) — the step-by-step
  procedure for "new clips → voiced Reels": the agent reads the frames and writes the content itself;
  the Google Gemini key is used for TTS voice generation only.
- Full references:
  - [docs/WORKFLOW_TTS_ONLY.md](docs/WORKFLOW_TTS_ONLY.md) — TTS-only workflow: every step, quotas, script rules, verification, batch log
  - [.agents/skills/sj88-auto-cute/references/tts_only_example.content.json](.agents/skills/sj88-auto-cute/references/tts_only_example.content.json) — real batch content file (template for new batches)
  - [README.md](README.md) — Overview, visual showcase, installation, 10 production recipes, and the full **TTS-only Workflow** section (🧭 Workflow มาตรฐาน)
  - [docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md) — All 12 subcommands, 100+ flags, JSON/CSV schemas
  - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Deep technical internals across all 22 modules
  - [docs/MCP_AND_AGENT_GUIDE.md](docs/MCP_AND_AGENT_GUIDE.md) — MCP Server (9 typed tools) & Agent playbook
  - [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — QA Gate thresholds & troubleshooting cookbook
  - [.agents/skills/sj88-auto-cute/references/catalog.md](.agents/skills/sj88-auto-cute/references/catalog.md) — Complete catalog (30 voices, 55 covers, 12 kinetic text animations, 7 colour looks, 11 SFX kinds, 3 product FX (sparkle/shine/flame), 8 subs, 4 masters, 7 languages)

## Quick Commands

```powershell
# TTS-only workflow (Gemini = voice only). Run from the repo root. 0 API except step 3.
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py                                             # key slots in .env (add --ping once per batch: 1 TTS request per key)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4                  # 1. frames + label crops for the agent to read
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_check.py --content output/<batch>/content.json       # 2. offline checks -> must end with "hard problems=0"
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json --out output/<batch> <STEM>   # 3. render (1 TTS request per clip)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_verify.py --content output/<batch>/content.json --out output/<batch> --frames output/_frames/verify --asr   # 4. verify -> must print "RESULT: PASS"
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_qr_audit.py --content output/<batch>/content.json   # 5. clips with a QR sticker: independent coverage audit -> "RESULT: PASS"

# Pre-flight health check of the local tools (no API)
py -3.11 scripts/autocute.py doctor

# Start local MCP Server (JSON-RPC 2.0 stdio, 9 typed tools)
py -3.11 scripts/mcp_server.py
```

## Key Rules

- Put Google API keys ONLY in local `.env` (gitignored) via `GOOGLE_TTS_API_KEYS=key1,key2,key3`. NEVER commit or hardcode keys, and never print or echo a key value — keys pasted in chat go straight into `.env`; reports mention slot / HTTP status only.
- **Gemini API = TTS voice generation ONLY.** The Google key may be used solely for `gemini-3.8-flash-tts` (Interactions API). Never call Gemini Vision or any Gemini text model — not for reading frames/labels, writing scripts, covers, callouts, translations, compliance rewrites or highlight ranking — and do not use the key for other requests either (`doctor --ping-api` pings the models list). Read the frames yourself, write the batch content file, and render with `tts_only_render.py`, which blocks every Gemini text endpoint. Commands that need Gemini text — `draft`, `render` without `--from-draft`, `compliance --auto-safe-rewrite`, `translate`, `clip-highlights`, `batch` / `watch` (they run `render`), MCP `autocute_draft` / `autocute_render` / `autocute_translate` / `autocute_clip_highlights` — stay OFF unless the user explicitly re-enables them for that request.
- **TTS quota: 10 requests per day per key (Free Tier) → 1 TTS request per clip per take.** Never render before `tts_only_check.py` reports `hard problems=0`; rehearse anything visual with `tts_only_render.py --dry-voice` (0 API); when the voice-over script is unchanged, re-render with `--reuse-voice` (0 API).
- Prefer 0-API iterations: `tts_only_render.py --reuse-voice --extra=...` for animation/overlay changes, `restyle` (Tier 0) or `patch` (Tier 0) for cover/subtitle tweaks.
- Always verify after every export with `tts_only_verify.py` (must print `RESULT: PASS`), view `output/<batch>/<stem>/<stem>_qa_sheet.jpg` plus the `*_moments.jpg` and `*_sub_sync.jpg` sheets, and check `manifest.json` for every export (`outputs[i].qa.passed == true`, `errors == []`).
- The agent cannot listen to audio: judge each TTS take with `tts_only_verify.py --asr` (local Whisper large) and tell the user which claims, usages and product-name pronunciations need their own confirmation.
- **Default delivery rule (user rule, 2026-12-02):** Deliverables stay in `output/<batch>/<stem>/`; **every time a batch finishes and passes QA**, automatically copy all final `*_reels.mp4` files into **`C:\Users\sj88888888\Videos\For bot\<input-folder-name>\`** (with SHA-256 verification) unless the user explicitly asks for another layout (such as `output/Real/<NNNNN>/`).
- **4K / lighting (user rules, 2026-11-28):** sources are 4K and 1080p output is enough → always render with `--zoom-max 1.9` so zoom in/out uses the full resolution, and `--exposure auto` so the lighting is good (the verify line `light out … src …` must not report `darker than its exposure target`).
- **QR code rule (user rule, 2026-11-28):** any clip that shows a QR code (or a phone number / rival logo) must get a censor sticker — content block `censor` with a seed `{at, box}` read off a gridded frame (whole badge) and checked with `tts_only_seed.py` (the box drawn back on a zoomed frame) before it is used, `since`/`until` for passages where the badge is hidden. After every render run `tts_only_qr_audit.py` (must print `RESULT: PASS`) and open `output/_frames/verify/<STEM>_censor.jpg`. Work locally in this repo — no web app.
- **Presenter clips:** the face is in the top third and the product name mid-pouch — render with `--cover-position bottom` (+ `--cover-scale 0.72–0.78` for close-ups) and check the t=0.3/1.2 tiles of `<STEM>_moments.jpg`: the cover must hide neither the face nor the product name.
- **Talking clips (user rule, 2026-11-29):** when a clip has the presenter speaking, keep their voice — content block `"audio": "speech"` (0 TTS): the engine cuts dead air (Silero VAD), subtitles are the agent's cleaned transcript (`phrases`: fillers out, 2–3-word rules, no length window) timed by Whisper large + `subtitles/word_align.py`. Survey with `tts_only_speech.py --input … --asr --json …` and put callouts / `fx.start` / `sfx.extra` on the OUTPUT timeline; verify must PASS (`speech-track sync` ≤ 1.0 s) and the report lists the transcript words that were uncertain. The cut speech track is denoised with DeepFilterNet3 (`--speech-denoise`, `audio_dsp/denoise.py`, 0 API): verify must report `denoise DeepFilterNet3` with the `noise floor A -> B dBFS` line — if it reports `afftdn`, install the network (`py -3.11 -m pip install --no-deps deepfilternet==0.5.6 deepfilterlib==0.5.6`, never with its dependencies) and re-render.
