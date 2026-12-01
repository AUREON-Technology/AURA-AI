# ADR-066: a task reports its steps, the Engineer can afford a whole project, images are read, and "This computer" is checked

Status: Proposed (built and tested on the in-memory substrate; nothing is deployed, no CI run has
executed it; a real Tesseract 5.3.4 read an uploaded image in a local test, see ADR-068)

## Problem

ADR-062, ADR-064 and ADR-065 each named a limit they left open:

- **No step progress.** A background task ran `kernel.run`, which reported nothing until the turn
  ended. The task page could only show elapsed time (ADR-065, UX-05 partial).
- **The model-call cap stopped big projects.** One Engineer turn may plan in 9 calls and author up to
  48 files, one call each. The deployment's per-turn cap (`LLM_MAX_ENGINE_GENERATIONS_PER_TURN`) is
  sized for chat and stopped a 24-file project part-way (ADR-062).
- **Images were attached but not read,** even on a deployment that has an OCR engine (ADR-064).
- **"This computer" was offered without a paired computer.** The project then waited for a desktop
  that was never coming (ADR-064).

## Decision

### Step progress (`execution/progress.py`)

- **A sink in a `ContextVar`.** `progress_scope(sink)` sets it; `progress_sink()` reads it. With no
  sink set (every chat and streaming turn) nothing changes.
- **The kernel passes it on.** The non-streaming execution path hands the sink to the executor and
  the agent loop as `on_event`. Both always took that callback; the kernel never passed one. The
  executor already swallows a failing handler, so a sink can never fail a step.
- **The task queue keeps it.** It sets a `StepProgress` sink around the runner and writes
  `progress {done, total, current, updated_at}` to the task record with every heartbeat (10 s) and
  when the task ends. A replan's new steps grow `total`; `done` is kept.
- **Descriptions only.** `current` is the planner's own short step description (at most 200
  characters), never a tool's arguments or output.
- **In the app.** The task page shows "Step 3 of 7: <description>", or "4 of 7 steps done" between
  steps, with the elapsed time beneath. An older server without `progress` still shows elapsed time.

### The Engineer's model-call allowance

`_new_turn_budget(request)`: an Engineer turn gets
`max(LLM_MAX_ENGINE_GENERATIONS_PER_TURN, AURA_ENGINEER_MAX_ENGINE_GENERATIONS)` (default 72: 9
planning calls plus 48 authored files, with room to spare). Every other persona keeps the
deployment's cap. The allowance only raises the Engineer's ceiling; it never lowers anyone's.

### Image OCR at upload

`POST /agents/tasks/attachments`: when the shared reader finds an upload unreadable, the bytes are
an image (PNG, JPEG, GIF, BMP, TIFF or WebP, by magic bytes, never by the name), and the container
has an `ocr_engine`, the image goes through `ocr_image_attachment`:
- text found: status `read`, kind `image`, with a note that layout and pictures are not kept;
- the engine raises, times out (60 s) or finds no text: status `unreadable` with the reason. The
  upload still succeeds.

Without an engine nothing changes.

### "This computer" is checked

The New project composer reads `GET /api/v3/runtime/status`:
- `connected: false`: "This computer" is disabled, with the reason, and a stale choice submits as
  cloud;
- `connected: true`: it can be chosen;
- the call fails (403 without the Engineer grant, offline): unknown, so nothing is blocked and the
  old pairing note shows.

## Not built (stated, not hidden)

- ~~No production OCR adapter ships.~~ **Corrected by ADR-068:** that was wrong. The Tesseract
  adapter exists (`adapters/tesseract_ocr.py`) and the backend image installs it, so image reading
  is on wherever that image runs with `KNOWLEDGE_OCR_ENABLED` (the default).
- **Progress is written every 10 s**, so the page can lag a step behind. The streaming path is not
  used for background tasks.
- **The pairing check is a snapshot** taken when the composer opens. A computer that disconnects
  afterwards is found when the task runs, as before.
- **No real-model run** has shown that 72 calls fit a large project inside the deployment's timeouts.
