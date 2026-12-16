# SJ88-Ai-Agent-Auto-Cute — Agent Instructions (v6 + Reliability Wave)

This repository packages Voice8 (`voice8.cutdee.com`) short-form video editing, kinetic Thai/bilingual
cover & subtitle rendering, Thai e-commerce compliance checks, long-video viral highlight clipping,
Google TTS 3.8 (`gemini-3.8-flash-tts`) voiceover workflows, and a native local JSON-RPC 2.0 MCP Server
into a reusable AI Agent studio.

## Primary Skill & Documentation

- Always activate and follow [.agents/skills/sj88-auto-cute/SKILL.md](.agents/skills/sj88-auto-cute/SKILL.md)
  when editing videos, adding animated Thai/bilingual text/covers/subtitles, or generating voiceovers.
- Full references:
  - [README.md](README.md) — Overview, visual showcase, installation, 10 production recipes
  - [docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md) — All 12 subcommands, 100+ flags, JSON/CSV schemas
  - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Deep technical internals across **29 modules**
  - [docs/RELIABILITY_AND_PLATFORM_UPGRADES.md](docs/RELIABILITY_AND_PLATFORM_UPGRADES.md) — **Detailed platform upgrades 1–10** (security, ApiKeyRing, frames, Whisper warm, parallel TTS, usage ledger, preset validation, TypedDict, integration tests, pipeline split)
  - [docs/MCP_AND_AGENT_GUIDE.md](docs/MCP_AND_AGENT_GUIDE.md) — MCP Server (9 typed tools) & Agent playbook
  - [docs/PRODUCTION_PLAYBOOK.md](docs/PRODUCTION_PLAYBOOK.md) — v6 Viral production workflow, category presets, multi-key pool, QA & benchmarks
  - [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — QA Gate thresholds & troubleshooting cookbook
  - [.agents/skills/sj88-auto-cute/references/catalog.md](.agents/skills/sj88-auto-cute/references/catalog.md) — Complete catalog (30 voices, 55 covers, 9 kinetic text animations, 8 subs, 4 masters, 7 languages)

## Quick Commands

```powershell
# Pre-flight health check
py -3.11 scripts/autocute.py doctor --ping-api

# Full commercial render (TikTok + Kinetic slide_alt + Vocal Master + Compliance + Export Matrix)
py -3.11 scripts/autocute.py render --input input --output output --preset presets/spicy_review.json --text-anim slide_alt

# Start local MCP Server (JSON-RPC 2.0 stdio, 9 typed tools)
py -3.11 scripts/mcp_server.py
```

## Key Rules

- Put Google API keys ONLY in local `.env` (gitignored) via `GOOGLE_TTS_API_KEYS=key1,key2,key3`. NEVER commit or hardcode keys.
- Use `gemini-3.8-flash-tts` via the Gemini Interactions API for narration and `gemini-3.8-flash` for vision/OCR/script writing/compliance rewrite.
- For [Shopee text-only jobs](docs/SHOPEE_TEXT_WORKFLOW.md), use `scripts/shopee_text_workflow.py`. Preserve the source picture timeline and stream-copy original audio. Verify the text bounds in the centered 3:4 preview and pair browser playback with the local media audit.
- For [single-take jobs](docs/SINGLE_TAKE_WORKFLOW.md), review the locked product footage and author the bilingual sales script in chat. Use Google Gemini 3.8 only to synthesize the approved Thai narration.
- Prefer `restyle` (Tier 0) or `patch` (Tier 0/1) over full re-renders when iterating on overlays, animations, voice, or script.
- Always verify rendered MP4 frames visually via `output/<stem>_qa_sheet.jpg` and check `output/manifest.json` (`schema` / `qa.passed == true`, `errors == []`) after every export.
- Invalid presets fail at load (`validate_config_enums`) — fix catalog values before spending Vision/TTS.
- Cache for restyle/patch is `output/.cache/<stem>/state.json` with schema `sj88.autocute.cache_state.v1`.
- For local pytest, set `AUTOCUTE_SKIP_WHISPER_WARM=1`. Never use `key_ring or ApiKeyRing()` with empty rings (use `is not None`).
- Public imports stay on `sj88_autocute.pipeline` (facade); internals live in `config_model` / `pipeline_ops` / `overlay_burn` / `iterate` / `factory` / `contracts`.
