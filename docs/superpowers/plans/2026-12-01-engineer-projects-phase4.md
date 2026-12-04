# Engineer Projects — Phase 4 Implementation Plan: intake

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A person starts a project from one **New project** screen. There they can:
- write the spec, with a counter against the server's limit;
- attach **files of any type** (decision D-5);
- choose the delivery: a GitHub repository from their linked account and a base branch, or none;
- choose where it runs: Cloud or This computer.

The analyst then plans from the **full text** of the readable attachments, not from two retrieved chunks. This closes COMP-006 and UX-01, UX-02 and UX-09.

**Architecture:**
- **Upload.** `POST /api/v3/agents/tasks/attachments` (multipart) reads one file and keeps it, owner-scoped, in the shared cache for `AGENT_TASKS_ATTACHMENT_TTL_S` (default 24 h). It answers `{id, name, bytes, kind, status, chars, notes}`, where `status` is `read`, `partly_read` or `unreadable`.
- **Reading.** `tasks/intake.py`'s `read_attachment` reuses `read_source_bytes` (PDF with OCR where configured, DOCX/PPTX/XLSX, any text). It adds:
  - **ZIP members**, one level deep, bounded, with path-safe names;
  - an honest **unreadable** status for images, audio and other binaries. The file is attached and named to the analyst, but its contents are not read.
- **Submission.** `POST /agents/tasks` accepts `attachments: [id…]` (at most 20). Their text becomes the turn's caller context: DATA, fenced, guarded, chunked into 2,000-character entries, up to 60 entries (about 120k characters across all attachments). The task records each attachment's name and status. Plan approve and revise carry the same attachment context forward.
- **Repositories.** `GET /api/v3/integrations/github/repos` lists the repositories the person's linked account can push to, filtered by `GITHUB_ALLOWED_REPOS` where set. It needs a new `list_repositories` call on the GitHub client port, its adapter and the fake.
- **Client:**
  - `NewProjectPage` (`/engineer-tasks/new`):
    - spec field with a counter;
    - attachment tray with a status chip per file;
    - delivery: a "Use a GitHub repository" switch, then a repo picker, an inline **Connect GitHub** when not linked, and a base-branch field;
    - target: Cloud or This computer.
  - Entry points (UX-01): a labelled **New project** button on the Engineer page and on the tasks page, and a command-palette entry.

**Spec:** the audit report (COMP-006, UX-01, UX-02, UX-09, D-5), plus ADR-061, ADR-062 and ADR-063.

## Global Constraints

- **Size limits:**
  - each upload: 25 MB raw (`AGENT_TASKS_ATTACHMENT_MAX_BYTES`);
  - a ZIP: at most 100 members read, 50 MB uncompressed in total, members over 25 MB skipped, nested archives not opened;
  - every member name is reduced to a safe relative path, never absolute, never `..`.
- **Trust (ADR-006).** Attachment text is DATA: it goes through the same guards as caller context, and a quarantined entry is dropped. A turn with attachments is tainted, as any turn with caller context already is.
- **Nothing is silently dropped.** Every file over a limit, unreadable or skipped is reported to the person (in the upload answer) and to the analyst (as a one-line note in the context).
- **Ownership.** Attachments and repo lists are owner-scoped. Another person's attachment id is "not found" and cannot be attached.
- **Client strings** in English and Arabic; design-system components only; the hard-coded-text ratchet must not grow.

## Review Focus

1. **A ZIP with `../../etc/passwd` or an absolute member path** is read under a safe name, or refused, and never escapes. (Task 1: `test_zip_member_names_are_made_safe`.)
2. **A ZIP bomb** (a small archive that expands past 50 MB) stops at the limit and says so. (Task 1: `test_a_zip_that_expands_past_the_limit_stops_there`.)
3. **An image or audio file** is accepted as `unreadable`, and the analyst is told it exists. (Task 1: `test_binaries_are_attached_but_unreadable`; Task 2: `test_the_analyst_is_told_about_unreadable_files`.)
4. **Attaching someone else's attachment id** gives 404, and nothing is attached. (Task 2: `test_bob_cannot_attach_alices_file`, plus the IDOR suite.)
5. **Attachments over the 120k-character context cap** give 422 naming which files to drop, instead of being truncated silently. (Task 2: `test_too_much_attachment_text_is_refused_with_the_names`.)

---

### Task 1: `tasks/intake.py`, reading any attachment

`read_attachment(name: str, data: bytes) -> AttachmentRead` (`kind`, `status`, `text`, `notes`, `members`).

Tests in `tests/unit/test_task_intake.py`:
- PDF, DOCX and XLSX are read (fixtures are built in the test with the repo's own helpers);
- a UTF-8 source file is `read`;
- `test_binaries_are_attached_but_unreadable`
- `test_zip_members_are_read_one_level_deep`
- `test_zip_member_names_are_made_safe`
- `test_a_zip_that_expands_past_the_limit_stops_there`
- a nested ZIP is listed, not opened.

### Task 2: the upload route, the store, and attachments on a task

- `tasks/attachments.py`: `TaskAttachmentStore`.
- `api/agent_tasks.py`: `POST /agents/tasks/attachments`. `TaskCreateRequest.attachments`. Context injection in `_submit_task`, and carrying it forward on approve and revise.
- The task records `attachments: [{id, name, status}]`.
- IDOR entry. Reachability matrix.

Tests in `tests/unit/test_task_attachments.py`:
- upload, then submit, then the analyst's turn context holds the full text in order;
- `test_the_analyst_is_told_about_unreadable_files`
- `test_bob_cannot_attach_alices_file`
- `test_too_much_attachment_text_is_refused_with_the_names`
- `test_approval_carries_the_attachments_to_the_engineer`
- over-size upload: 413 or 422.

### Task 3: listing the person's repositories

- Port: `GitHubClient.list_repositories(*, limit: int = 100) -> list[dict]` returns `{full_name, default_branch, private, can_push}`.
- Adapter: `GET /user/repos?per_page=100&sort=pushed`.
- Fake.
- Route `GET /api/v3/integrations/github/repos`: 409 `github_not_connected` when not linked; filtered by the allowlist.

Tests in `tests/unit/test_github_repo_listing.py`:
- the linked account's repositories are listed, newest push first, push-able only;
- the allowlist filters;
- not connected gives 409.

### Task 4: client — New project composer and entry points

- `agent_task_repository.dart`: `uploadAttachment(name, bytes) -> TaskAttachment`; `submitProject({goal, attachmentIds, delivery})` (direct, online).
- `github_integration_repository.dart`: `listRepositories()`.
- `features/engineering/presentation/new_project_page.dart`. Route `/engineer-tasks/new`.
- Entry points on `engineer_history_page.dart`, `agent_tasks_page.dart` and `command_palette.dart`.
- Both `.arb` files.

Tests in `test/engineering_new_project_test.dart`:
- uploads show a status chip per file, including unreadable;
- submit sends goal, attachments, delivery and the `analyst` persona;
- the repo picker lists the linked repositories;
- not linked shows Connect GitHub;
- the counter turns red over 32,000 and Submit is disabled;
- a failed upload can be removed and retried.

### Task 5: docs and verification

- ADR-064.
- Full suites, with counts quoted.
- Status files.
- Report §12.
- Push, and update the PR.
