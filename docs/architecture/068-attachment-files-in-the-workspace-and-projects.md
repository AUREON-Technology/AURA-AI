# ADR-068: attached files land in the Engineer's workspace; one Projects list; Tesseract is the OCR engine

Status: Proposed (built and tested on the in-memory substrate, with a real Tesseract 5.3.4 for
OCR; nothing is deployed and no CI run has executed it)

## Problem

- **Attached files never reached the workspace (ADR-064's "raw bytes are not kept").** The analyst
  and the Engineer saw an attachment's text as caller context. The file itself never existed in the
  workspace: a CSV the app must load, or a module the person wrote, had to be retyped by the model
  from its context.
- **UX-03: three lists, and one project as two rows.** Tasks, Engineer History and run search were
  separate lists. In the tasks list, a project showed up as unrelated rows: the analyst's plan, its
  revisions, and the Engineer task the approved plan became.
- **A wrong claim about OCR.** ADR-066 (and the OCR port's own docstring) said no production OCR
  adapter ships. It does: `adapters/tesseract_ocr.py` (Phase F1), and the backend image installs
  `tesseract-ocr` and `tesseract-ocr-ara`.

## Decision

### Attached files in the workspace

- **At upload,** each read part is recorded as `(path, text)` (`AttachmentRead.files`):
  - a text file under its own name;
  - anything else's extracted text as `<name>.txt` (a PDF's text never poses as the PDF);
  - an archive's readable members under their own paths; binaries are not recorded.
- **On submission,** `_attachment_context` gives each file its workspace path:
  - `attachments/<name>` for a file;
  - `attachments/<archive name>/<member>` for an archive's members;
  - a second file with the same name gets `.2`.

  The files ride in the task's stored request (`TurnRequest.workspace_files`), whole. That is not
  the attachment store, whose records expire after 24 h, possibly before the plan is approved. The
  plan hand-off carries them to the Engineer task.
- **In the Engineer's turn,** before the plan's first step, the kernel writes them with `write_files`
  steps (`attach_files_N`, 100 files each, at most 300 files). They go through the executor, with
  the turn's grant and gate, like the plan's own writes. The planner is told the files are there
  and not to write them again.
- **Guarded like their text.** A file is written only if its attachment's caller context survived
  guarding: a quarantined attachment's text was not shown, so its file is not written either
  (ADR-006).
- **A resumed turn writes nothing:** the person approved a held call, and the Engineer may have
  edited the files since.
- **Any other persona writes nothing.**

### One Projects list (UX-03)

- **The client joins tasks into projects.** `groupProjects` follows the `handoff` links: an
  analyst's plan, each revision, and the Engineer task it became form one project.
  - A task without links is a project of one.
  - A link to a task outside the list starts its own chain; nothing is dropped, and a cycle cannot
    loop.
- **The row** shows the goal the person wrote, the latest task's status, and how the project got
  there ("Planned by the analyst, built by the Engineer · Plan revised 1 times"). It opens the latest
  task.
- **The Engineer page** shows the projects still in progress, at most three, with See all.
- **The tasks page is titled "Projects and tasks".**

### Tesseract is the OCR engine

The stale docstring, ADR-066 and the Phase 6 report are corrected. A test uploads an image to a
project, and a real Tesseract reads "Sign in" from it; it is skipped where the binary is missing, as
the other Tesseract tests are. Image reading at intake (ADR-066) therefore works wherever the backend
image runs with `KNOWLEDGE_OCR_ENABLED` on (the default).

## Not built (stated, not hidden)

- **Binary files are not placed.** An image or a font the app needs is still only named. That
  needs a binary write on the sandbox port, the Docker runner and the desktop daemon's protocol
  (the owner chose not to do it in this phase).
- **Run search** (`/engineer-runs`) stays its own page: it searches the Engineer's runs, which are
  not projects.
- **The resume rule is not covered by a test.** It is one condition (`resume is None`); a resumed
  Engineer turn could not be set up cheaply in the in-memory suite.
- **No deployed run** has shown a real image read, or real files placed, on Railway or the VPS.
