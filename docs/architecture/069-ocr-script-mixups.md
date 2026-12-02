# ADR-069: Tesseract with `ara+eng` no longer reads small English text as Arabic

Status: Proposed (built and tested locally on a real Tesseract 5.3.4 with the Arabic and English
packs; nothing is deployed and no CI run has executed it)

## Problem

The deployment default is `KNOWLEDGE_OCR_LANG=ara+eng`
(`docs/plans/arabic-language_plan.md`, decision 16), and the backend image installs
`tesseract-ocr-ara`. On small English text, the combined model read some words as Arabic glyphs:

```
Invoice total forty two dollars  ->  Invoice انها اماما twodollars
```

A scanned invoice was then unsearchable by "forty". The existing test
`test_knowledge_upload_endpoint.py::TestUploadScannedPdf` failed wherever the Arabic pack is
installed: the production image's own configuration. It was skipped everywhere else, so nobody saw
it until Phase 8 installed Tesseract to prove intake OCR. Project attachments (ADR-066) take the
same path, so an attached screenshot of a spec lost words the same way.

Why the obvious fixes did not work:

- **Reading English only would lose Arabic,** which the platform supports by decision.
- **Keeping whichever language reads the whole page most confidently changed nothing.** The
  misread is confined to a few words, so the combined model still wins overall.
- **Comparing per-line confidence at the same size fails too.** For the line above, English-only
  reads "total forty" correctly, but at confidence 39, while the Arabic misreads score 46 and 57.
  At 3x, the combined model reads the whole line correctly at 96.

## Decision

`TesseractOcrEngine.image_text` (the `OcrEngine` port) now reads with `image_to_data`, and lays the
text out as `image_to_string` did: each line on its own line, a blank line between paragraphs. It
makes two corrections:

1. **Tiny text is read again, enlarged.** When the words' median height is under 14 px, the page
   is read again at 2x to 4x.
2. **A suspicious line is read again from its own crop, at 3x.** A suspicious line is one that is
   mostly Latin but holds Arabic-script words. The reading with the higher mean confidence is
   kept. This applies only when the engine's languages include Arabic.

Left alone:
- an Arabic line;
- an Arabic line with a Latin word in it ("صدّر التقرير CSV الشهري");
- any line whose re-read is less confident (an English sentence quoting an Arabic name stays as
  read).

An ordinary page costs one pass, as before.

Unchanged: the structured path (`image_data`, words with boxes), because enlarging would change its
pixel coordinates. The port's contract is also unchanged: `""` means no text, an exception means
recognition failed.

## Evidence

A rendered corpus of 32 English lines (Pillow's tiny bitmap font, and DejaVu Sans at 12, 16 and
28 px) and 18 Arabic lines (DejaVu Sans, shaped right to left), scored by word accuracy:

| Group | Before | After |
|---|---|---|
| English, tiny bitmap font | 0.544 | 0.775 |
| English, 12 px | 0.982 | 0.982 |
| English, 16 px / 28 px | 1.000 / 1.000 | 1.000 / 1.000 |
| Arabic, 12 px | 0.878 | 0.939 |
| Arabic, 16 px / 28 px | 1.000 / 0.958 | 1.000 / 0.958 |
| **Overall** | **0.905** | **0.949** |

No group got worse. The corpus took 6.5 s before and 10.9 s after; the extra time is spent only on
tiny text and suspicious lines.

Two approaches were measured and rejected:
- Enlarging whenever the median height is under 20 px lowered one 16 px Arabic line from 1.00 to
  0.60.
- Choosing the language by whole-page confidence did not change any result.

Tests:
- `tests/unit/test_tesseract_script_mixups.py` runs against the real engine: small English read
  as English, Arabic still read, normal English unchanged. Its logic tests use a scripted
  `pytesseract`.
- The knowledge test that failed before now passes.
- Removing either correction, or the confidence check, makes a test fail.

## Not built (stated, not hidden)

- **Tiny-font word spacing.** In the tiny bitmap font some English words still run together
  ("hasa"). That is Tesseract's segmentation, not a script mix-up.
- ~~The structured path (`ocr_image`'s words and boxes) has neither correction.~~ Done in ADR-070, with boxes mapped back to the original pixels.
- **The corpus is rendered,** not photographed or scanned. Real scans at 200–300 dpi have larger
  glyphs and were already read well.
