# AutoCute Resumable Workflow Program

**Project:** SJ88-Ai-Agent-Auto-Cute<br>
**Document type:** Operator runbook and recovery reference<br>
**Status:** Source implementation and workflow contract<br>
**Entry point:** `scripts/autocute_workflow.py`<br>
**Underlying pipeline:** `scripts/rebuild_reels.py`<br>
**Source of truth:** `workflow_state.json`, source hashes, picture/voice receipts, paired QA evidence

This document describes the supported program for starting, checking, resuming, adopting, and delivering a picture-first AutoCute run. Use this entry point for a new batch or a stopped run. It owns the run identity, persists checkpoints, serializes writers, records subprocess logs, and checks each deliverable before it advances. The lower-level commands remain available for diagnosis; operators should use the program commands below for routine production.

สำหรับงานที่ใช้ภาพต่อเนื่องจากต้นฉบับหนึ่งไฟล์ ให้ใช้ `single_take_workflow.py` ตาม [คู่มือ Workflow คลิปเดี่ยว](SINGLE_TAKE_WORKFLOW.md)

## 1. What the program guarantees

| Risk from a manual run | Program behavior | Evidence written |
|---|---|---|
| Returning to the wrong work folder | Stable job ID derives from canonical source path, sorted file paths, sizes, SHA-256 values, and shot/clip timing. `start` finds the same checkpoint again. | `output/autocute_<job-id>/workflow_state.json` |
| Starting the same job twice | An OS-backed exclusive lock protects each work folder. The persistent `.workflow.lock` file is allowed in an otherwise-empty new work folder. | `.workflow.lock`, `workflow_events.jsonl` |
| Source files changed between visits | The program hashes every source again before resuming and stops if the inventory differs. Make a new run from the intended source folder. | `workflow_state.json` source inventory and failure message |
| Work or report path points somewhere else | Checkpoint paths must match the selected work folder and remain separate from both source and report. Existing data is never silently reset. | `workflow_state.json`, CLI error |
| Process stopped during a stage | Stage command, attempt, log, and child PID are checkpointed. A still-running child blocks a second writer; after it exits, resume validates actual artifacts and continues from the first unmet gate. | `workflow_state.json`, `logs/workflow/*.log`, `workflow_events.jsonl` |
| A picture or shot gets reused | Existing picture pool and single-use segment ledger remain authoritative. Resume checks the saved seed and plan, and the picture gate must prove zero reused IDs, zero source-frame overlap, zero uncovered source frames, and no leftover temp media. | `plan_3s.json`, `picture_manifest.json`, `ledger/`, report `evidence/picture_gate.json` |
| Voice is generated before the edit/script/cover is ready | The program pauses for editorial scripts and generated cover PNGs. It starts voice only after scripts match the locked picture hash and every cover is registered and unique. | `scripts/clip_NNN.json`, `generated_art/`, `covers/` |
| Successful clips are rendered again after a return | A clip is reusable only when its verify receipt, media hash, script hash, cover hash, provider, and paired UI/API result still agree. Incomplete or failed pair IDs receive a fresh attempt suffix; previous evidence is retained. | `verify/clip_NNN.json`, `pairs/`, `api/`, `voice` section in checkpoint |
| A report or ZIP is incomplete | Report and export are gates, not best-effort extras. The ZIP is reopened, CRC-checked, and its clip/member hashes are checked before the run becomes `complete`. | `report.md`, `report.html`, `summary.json`, `test_matrix.json`, `delivery_manifest.json`, ZIP |

This program does not invent product claims, script lines, or generated cover art. The operator reviews the cut, authors the script from the locked images, and generates each cover in the chat image workflow. Missing editorial assets produce a clear waiting state; no blank text-only cover or stale run is substituted automatically.

## 2. Files and state model

For a default run, files are kept in separate locations:

```text
output/autocute_<job-id>/
  workflow_state.json       # current durable state and source fingerprint
  workflow_events.jsonl    # append-only lifecycle events
  .workflow.lock            # OS lock; do not delete while a job is running
  plan_3s.json               # deterministic single-use allocation plan and seed
  picture_manifest.json      # locked edited picture clips and picture hashes
  ledger/                    # original source ranges assigned to output shots
  tmp/                       # unconsumed segments; consumed segments are removed by the pool
  picture/                   # locked picture-only edits
  scripts/                   # authored Thai/English narration, tied to picture hash
  cover_requests/            # one distinct badge brief per clip
  generated_art/             # newly generated transparent PNG per clip
  covers/                    # registered cover PNGs and source/hash receipts
  voice/                     # generated narration and combined media
  verify/                    # media and narration receipts
  logs/workflow/             # one UTF-8 log per underlying subprocess attempt
  export/                    # final ZIP and delivery manifest

docs/reports/autocute_<job-id>/
  report.md, report.html, summary.json, test_matrix.json
  screenshots/, api/, pairs/, logs/, evidence/, media/
```

The source directory is read-only from the workflow's perspective. Only video files directly inside the selected input folder are inventoried; nested folders are not scanned recursively. Work and report directories must not overlap the source directory or each other. Keep the printed `work` and `report` paths with the batch notes; when unsure, run `status` before changing anything.

### State statuses

| Status | Meaning | Safe next action |
|---|---|---|
| `initialized` / `running` | State exists and a stage is or was running. | Check `status`; if a child is still alive, wait. Otherwise run `resume --work <path>`. |
| `waiting_for_user` | A human step is missing or needs correction (usually a script or cover). | Read `pause.details`, add/fix only those named assets, then resume. |
| `interrupted` | The last process exited before finishing a stage. | Review the last stage log and run `resume`; it rechecks outputs before doing work. |
| `failed` | A pipeline subprocess returned nonzero. | Read `failure`, check its log and fix the reported cause. Resume reuses intact checkpoints. |
| `blocked` | A hard content, integrity, or machine preflight gate failed. | Read the exact `failure` and linked BLOCKED report. For a new start with no checkpoint, fix the stated dependency/provider issue and run the same `start` command. For an existing checkpoint, fix it and run `resume --work <path>`. Do not delete evidence to force a pass. |
| `complete` | All clips, paired report gates, playback and export checks passed. | Deliver the ZIP named by `export` in the state/status output. |

## 3. One-time machine setup

Use Python 3.11 and run from the repository root. Install repository dependencies into the Python environment that runs AutoCute:

```powershell
py -3.11 -m pip install -r requirements.txt
py -3.11 -m pip install pytest
py -3.11 -m playwright install chromium
ffmpeg -version
ffprobe -version
ffmpeg -hide_banner -filters | Select-String '\bass\b'
```

The workflow preflight checks Python, FFmpeg/ffprobe, the FFmpeg `ass` subtitle filter, NumPy, Pillow, Markdown, Playwright, disk space, and the selected voice provider. OmniVoice also needs its own model runtime and cached model. If a new `start` fails preflight, it writes a timestamped BLOCKED report beside the planned report and leaves the work folder untouched; fix the named issue and retry `start` with the same input. If `resume` fails preflight, it records `blocked` in the existing checkpoint and writes a separate BLOCKED report, so a later `resume` can continue from that same work folder after recovery. The report lists the exact blocker, required access/configuration, and next step; because no TTS testcase was submitted, its UI/API evidence folders are intentionally empty and it does not claim a pair passed. Set the interpreter explicitly when it differs from AutoCute's Python:

```powershell
$env:AUTOCUTE_OMNI_PYTHON = 'E:\Voice-GPU\.venv-omnivoice\Scripts\python.exe'
```

When using Google TTS, provide a usable key through the environment or the repository's existing secret configuration. Keys are not copied into workflow state, logs, report JSON, or committed files. A provider error does not count as a passing voice or pair.

Confirm the entry point works in the current shell, including Thai help text:

```powershell
py -3.11 scripts/autocute_workflow.py --help
```

## 4. Start a new folder

Pass the input folder exactly. Defaults are three-second shots and 15-second clips; final short remainder handling follows the underlying picture allocator. The default provider is local OmniVoice.

```powershell
Set-Location 'D:\codex\SJ88-Ai-Agent-Auto-Cute'
$input = 'D:\footage 90003'
py -3.11 scripts/autocute_workflow.py start --input $input
```

The command prints `job_id`, `work`, and `report`. The fingerprint-derived folder is stable for that exact input and timing. The first call runs preflight and picture preparation. It then stops at `WAITING_FOR_SCRIPTS` until the locked edit is reviewed and scripts are authored. A waiting return code of `2` is an intentional human gate, not a crash.

Specify alternate timing/provider or absolute folders when needed:

```powershell
py -3.11 scripts/autocute_workflow.py start `
  --input 'D:\footage 90003' `
  --work 'D:\AutoCuteRuns\footage90003_round1' `
  --report 'D:\AutoCuteRuns\reports\footage90003_round1' `
  --shot-seconds 3 --clip-seconds 15 `
  --provider omnivoice `
  --omni-python 'E:\Voice-GPU\.venv-omnivoice\Scripts\python.exe'
```

Use `--new-run` only when a genuinely separate production run is intended. It creates a new job identity and fresh work/report folders; it does not clean or overwrite the previous run. A different source, edited input, different timing, or new cover generation belongs in the new run.

## 5. Picture-first review and editorial gates

After `start`, inspect status and open the work paths it prints:

```powershell
py -3.11 scripts/autocute_workflow.py status --work '<printed-work-path>'
```

Before writing scripts, inspect `review_queue.json`, `frames/clip_NNN.jpg`, and `picture/clip_NNN.mp4` for every output clip. The picture-only edit is fixed first. The allocator's saved plan and source ledger must show that source ranges are assigned once, do not overlap across output clips, and are fully accounted for. Do not hand-pick or reuse a segment from `tmp` after the allocator consumes it.

Write one script per output clip to `scripts/clip_NNN.json`. Bind it to that clip's exact `picture_sha256` from the picture manifest. Include paired Thai/English `cues`, `tone_profile`, `direction`, `voice`, `tagged_text`, `cover_title_lines`, and product-appropriate cover style. The final Thai cue for sales videos must contain the explicit user action: **“ใครสนใจ กดตะกร้าด้านล่างได้เลยนะ”**. The two subtitle languages must match what is spoken. Narration should sell the product in natural speech and fit the already-edited pictures rather than describe on-screen details line by line.

Resume once scripts are present:

```powershell
py -3.11 scripts/autocute_workflow.py resume --work '<printed-work-path>'
```

If scripts are missing, outdated, or invalid for the chosen provider, status lists the specific clip/file. The program pauses before TTS. Do not change a script after its voice receipt exists; that would break the selected voice binding and requires a new clean run or a reviewed retake flow.

### Covers

Resume creates `cover_requests/badge_briefs.json` from the reviewed scripts and locked image set. Generate **one new cover PNG per output clip for this run**, with the Thai cover words rendered inside the image, styled as a small decorative badge at the top of the video. Keep the rest of the frame transparent so the product footage remains visible. Do not place the product itself in the badge. Save each image exactly as:

```text
generated_art/clip_001.png
generated_art/clip_002.png
...
```

Use different artwork per clip. The registration stage verifies the picture binding, alpha, cover/art hashes, and uniqueness; it also compares exact PNG hashes against other discoverable runs under the repository `output` directory and the current work's parent directory. Only then can voice start. If it reports a duplicate or invalid PNG, correct that image and resume. Reusing a previously registered cover from another run is not the new-cover workflow. Runs stored outside those discoverable parent folders cannot be compared automatically, so keep their original generated-art files with the run.

## 6. Voice, bilingual subtitles, CTA, and pair evidence

Voice synthesis is started only after all picture, script, and cover gates pass. The orchestrator makes a batch request for pending clips and saves the expected script/picture/cover hashes and `pair_id` before starting the stage. Already completed clips are skipped only when the verify receipt, actual MP4 hash, provider, cover/script hashes, and paired UI/API report all agree.

Each TTS testcase needs a complete evidence pair: the five browser screenshots `01_open_page`, `02_input_ready`, `03_click_generate`, `04_result_state`, and `05_audio_ready_or_error`; API `request.json`, `response.json`, and `timing.json`; and a pair binding with request ID and mode/text hash consistency checks. A request that returns HTTP success but whose audio, script, CTA, or playback check fails is not a successful clip. The program retains failed attempts and chooses a fresh attempt suffix on resume instead of overwriting them.

The final QA report must have 100% pair completeness and consistency, equal passed/total checks, zero critical errors, a testcase for every clip, and playback confirmation for every clip. The output MP4, SRT, bilingual caption timing, audio, cover, source shots, and delivery manifest are checked before export. A failed pair/report gate stops export.

## 7. Returning to a run safely

Use the printed work path for all return visits. No timestamp or working-directory guess is required:

```powershell
$work = 'D:\codex\SJ88-Ai-Agent-Auto-Cute\output\autocute_<job-id>'
py -3.11 scripts/autocute_workflow.py status --work $work
py -3.11 scripts/autocute_workflow.py resume --work $work
```

`status` is read-only. It shows the source, report path, clip count, gate results, incomplete scripts/art/voice/report/export items, and next action. `resume` re-hashes the source, validates saved seed/timing, checks for another running child, acquires the exclusive lock, and re-evaluates actual artifacts. It does not trust an old in-memory assumption or a stage status alone.

If the work path is lost, locate `workflow_state.json` under the repo `output` folder and select the exact run. The program can locate the deterministic default run from the unchanged source with:

```powershell
py -3.11 scripts/autocute_workflow.py status --input 'D:\footage 90003'
```

If more than one run matches, it intentionally asks for `--work` instead of guessing. Never create a new run just because the computer restarted or the CLI returned a waiting state.

### Recovery table

| Situation | Check | Recovery |
|---|---|---|
| Command returned `waiting_for_user` | `status --work ...`; inspect `pause.code` and `pause.details`. | Add/fix only named scripts, brief, or artwork, then run `resume --work ...`. |
| PowerShell/Codex closed during a stage | Inspect state, event log, and last workflow log. | If status reports a live child PID, wait for it. Otherwise run `resume`; it checks for valid receipts before deciding what is missing. |
| `resume` says another process owns the lock | Check for a running `autocute_workflow.py` or child process. | Do not delete `.workflow.lock`. Wait for the process to finish/exit and retry. The OS lock releases automatically when its process exits. |
| Original file changed or was replaced | Compare saved inventory and the actual folder; do not rename files back to imitate the old hash. | Keep the old run as evidence. Start a new run from the intended complete input set. |
| Work/report path mismatch | Compare paths in `workflow_state.json` to the command. | Use the originally printed paths, or explicitly start a new run in distinct directories. Do not move work folders while active. |
| Pair failed or audio is wrong | Open the pair binding, request/response/timing, screenshots, and voice log. | Fix the cause, keep failed evidence, then resume; a new attempt suffix is allocated. Do not edit a selected script silently. |
| `start` or `resume` returns `blocked` at preflight | Open the timestamped `report` path returned by the CLI; read `summary.json`, `test_matrix.json`, and `logs/preflight_blocked.log`. | Supply the named dependency, GPU runtime, or provider configuration. Retry the same `start` command for a fresh run or `resume --work` for an existing checkpoint. The failure report is stored separately from the main report. |
| A clip is missing from export | Check picture gate, script/art readiness, voice receipts, pair bindings, and `test_matrix.json`. | Resume from the first failing gate. Export runs only after every clip passes. |
| Old work has no `workflow_state.json` | Confirm `plan_3s.json` exists and note the matching report folder. | Run `adopt --work <old-work> --report <existing-report>`; it compares the full source inventory with the saved plan before writing state. If they differ, stop and keep the old work intact. |
| Checkpoint JSON is corrupt or unknown schema | Preserve the directory and read the last event/log. | Do not delete or hand-edit the checkpoint. Use a compatible code revision or make a new run from verified sources. |

An old work tree may be adopted only when its `plan_3s.json` and current source file list/hashes match exactly. Adoption is an explicit compatibility operation, not a way to bypass source validation.

## 8. Commands at a glance

```powershell
# Start (or re-enter) the default run for a source set
py -3.11 scripts/autocute_workflow.py start --input 'D:\footage 90003'

# Check state without writing it
py -3.11 scripts/autocute_workflow.py status --work '<work>'

# Continue an existing run, including after closing the console
py -3.11 scripts/autocute_workflow.py resume --work '<work>'

# Change provider only before any clip has a selected successful voice
py -3.11 scripts/autocute_workflow.py resume --work '<work>' --provider omnivoice --omni-python 'E:\Voice-GPU\.venv-omnivoice\Scripts\python.exe'

# Start a separate production run; old files stay in place
py -3.11 scripts/autocute_workflow.py start --input 'D:\footage 90003' --new-run

# Adopt a compatible legacy run after matching its plan and source hashes
py -3.11 scripts/autocute_workflow.py adopt --work '<legacy-work>' --report '<legacy-report>'
```

Do not put API keys directly in command history. `start` defaults to one stable run for the exact source and timing; `--new-run` is the explicit way to request a fresh run.

## 9. Test, report, and release checklist

Before using a new program revision on a customer batch:

1. Run the focused workflow regression tests and CLI help check: `py -3.11 -m pytest tests/test_autocute_workflow.py tests/test_fresh_picture_pool.py tests/test_locked_voice_plan.py tests/test_locked_captions.py tests/test_autocute_upgrades.py tests/integration/test_tts_interactions_mock.py tests/integration/test_mcp_edge_cases.py -q`.
2. Start a small, disposable source folder in a separate test work/report directory; confirm it stops at the expected editorial gate with a stable job ID.
3. Call `status`; verify it identifies missing script/cover inputs instead of silently generating audio or substituting artwork.
4. Resume after supplying complete scripts and unique transparent PNG covers; interrupt a disposable stage and verify the saved run can be resumed without double consumption or parallel writers.
5. Complete at least one real voice testcase and inspect its five screenshots, request/response/timing, binding, audio, subtitles, and CTA.
6. Confirm the final report's pair and playback gates, ZIP CRC, member hashes, single-use source segment table, and source inventory.
7. Keep failed attempts and regression reports; never replace `FAIL` with `PASS` by weakening the assertion.

For any task run, deliver the required report bundle at `docs/reports/<task_slug>_<timestamp>/`: `report.md`, `report.html`, `summary.json`, `test_matrix.json`, `screenshots/`, `api/`, `pairs/`, and `logs/`. A missing artifact or incomplete UI/API binding is a failure or a specifically reported blocker, never an inferred pass.

## 10. Known limits

- Cover generation and narration writing remain human-reviewed creative steps. The program gates them and checks their bindings; it does not claim to judge product truth or Thai typography quality automatically.
- A paused run still requires access to the same source files and compatible local software/model versions. Keep the source folder immutable until completion.
- A computer hard power-off can interrupt a child process outside Python's cleanup path. The saved PID guard prevents an immediate second writer while the recorded child remains alive; if the machine was restarted, inspect the last log and re-run the gates.
- Voice service availability, model files, GPU memory, external API quotas, browser engine, and output disk space can block a run. Their exact failure is recorded; no stage is marked complete without its expected files and checks.
- Use `--new-run` for changes to source, duration, or product brief. Never remove an old `tmp`, `ledger`, `verify`, `pairs`, or report folder to make a gate appear clean.

## 11. Verified implementation result (8 December 2026)

The workflow controller and this runbook were exercised end to end against one disposable 15-second test clip derived from `D:\footage 90003\GX015124.MP4`. The original source and earlier delivery files were left untouched. The controller built the picture edit first from five unique 3-second shots, stopped for the Thai/English script and fresh transparent cover, then ran OmniVoice, subtitle/audio assembly, QA, and ZIP export.

The selected voice testcase used pair ID `AUTO_INPUT_E539A33FA842_3S15S-001-L1`. It has all five required browser screenshots, API request/response/timing, matching request IDs, matching mode/text hashes, confirmed browser playback, and a binding with all 16 provider checks true. The completed ZIP passed CRC and member hash checks. Calling `resume` again kept the selected pair and did not generate another voice.

The final focused regression command covered `tests/test_autocute_workflow.py`, `tests/test_fresh_picture_pool.py`, `tests/test_locked_voice_plan.py`, `tests/test_locked_captions.py`, `tests/test_autocute_upgrades.py`, `tests/integration/test_tts_interactions_mock.py`, and `tests/integration/test_mcp_edge_cases.py`: **72 passed, 0 failed**. The preflight recovery tests verify both the no-partial-work BLOCKED report for new starts and a persisted BLOCKED checkpoint for resumed runs. The TTS and MCP cases also cover inline delivery tags reaching the provider, style composition, plain-script hash binding, and the chat-facing arguments; a focused MCP dispatch check confirms the script, style profile, delivery direction, and tagged text reach the renderer. `pytest.ini` adds `src` to pytest's import path so the source-layout package tests work from a clean checkout. The aggregate task report records **100/100 checks**, 100% pair completeness, 100% pair consistency, and zero critical errors for its completed testcase.

Evidence bundle: [report.md](reports/autocute_resumable_workflow_20261208_20261208_061009/report.md), [report.html](reports/autocute_resumable_workflow_20261208_20261208_061009/report.html), [summary.json](reports/autocute_resumable_workflow_20261208_20261208_061009/summary.json), [test_matrix.json](reports/autocute_resumable_workflow_20261208_20261208_061009/test_matrix.json). This verifies one disposable clip and the current machine/provider combination; it does not establish success for every source folder, model runtime, browser, GPU, or external provider.

## 12. Implementation references

- Program: `scripts/autocute_workflow.py`
- Picture-first lower-level stages: `scripts/rebuild_reels.py`
- Picture pool/checkpoint and single-use segment allocation: `scripts/fresh_picture_pool.py`
- Picture-first script/cover/voice QA and export: `scripts/picture_first_briefs.py`, `scripts/register_picture_covers.py`, `scripts/qa_picture_first_voice.py`, `scripts/report_picture_first_qa.py`, `scripts/export_picture_first.py`
- Related runbooks: [Rebuild from footage](REBUILD_FROM_FOOTAGE.md), [Picture-first voice and bilingual subtitle workflow](PICTURE_FIRST_VOICE.md), [Non-repeat segment allocation](NONREPEAT_WORKFLOW.md)
- Regression tests: `tests/test_autocute_workflow.py`, `tests/test_fresh_picture_pool.py`
