# Engineer Projects — Phase 9 Implementation Plan: OCR reads English as English under `ara+eng`

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner's choice for Phase 9 (2026-12-01), "Fix OCR misreads": with `ara+eng`, Tesseract stops reading small English text as Arabic, Arabic is still read, and nothing else gets worse.

**Architecture:**
- `TesseractOcrEngine._read_text` replaces `image_to_string` with `image_to_data`, keeping its layout.
- It enlarges the page when the median word height is under 14 px.
- `_reread_line` reads a mostly Latin line that holds Arabic-script words again, from its crop at 3x, and keeps the more confident reading.

**Spec:** ADR-069 and the failing test `test_knowledge_upload_endpoint.py::TestUploadScannedPdf`.

## Global Constraints

- **Arabic is read as before.**
- **An ordinary page costs one pass.**
- **The port's contract is unchanged:** `""` means no text, an exception means recognition failed.
- **The structured path is untouched.**

## Review Focus

1. **An Arabic line with a Latin word ("CSV"):** left alone, one pass. (`test_an_arabic_line_with_a_latin_word_is_left_alone`)
2. **An English line quoting an Arabic name:** kept when the re-read is less confident. (`test_a_less_confident_reread_is_not_kept`)
3. **Paragraph breaks:** kept. (`test_paragraphs_keep_a_blank_line_between_them`)
4. **A 16 px Arabic line:** not enlarged into a misread. (`test_arabic_is_still_read`; corpus ar-16 1.000)
5. **An image with no text:** empty. (`test_an_image_with_no_text_is_empty`)

---

### Task 1: Measure

Build a rendered corpus (English: tiny, 12, 16 and 28 px; Arabic: 12, 16 and 28 px) and compare strategies. Done; the results are in ADR-069.

### Task 2: The adapter

Files: `adapters/tesseract_ocr.py`. Test file: `tests/unit/test_tesseract_script_mixups.py`.

### Task 3: Docs and verification

- ADR-069.
- Full suites.
- Status files.
- Report §12.
- Push, and update the PR.
