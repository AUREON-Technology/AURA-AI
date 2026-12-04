# ADR-070: the structured OCR path gets ADR-069's corrections, with boxes in the original pixels

Status: Proposed (built and tested locally on a real Tesseract 5.3.4 with the Arabic and English
packs; nothing is deployed and no CI run has executed it)

## Problem

ADR-069 fixed `image_text`, which reads plain text. It left `image_data` alone: the structured path
that returns words, lines, confidences and pixel boxes (`StructuredOcrEngine`, used by the
`ocr_image` tool through `tools/media.py::_recognise`). Enlarging an image changes its pixel
coordinates, and a box the caller cannot place on the original image is worse than a misread word.
So the structured path still read "Invoice total forty two dollars" as "Invoice انها اماما
twodollars".

## Decision

Both paths now read through one routine, `TesseractOcrEngine._read_lines(picture, lang)`. It returns
the corrected lines with every box mapped back to the original image's pixels:

- **a page read again enlarged** (tiny text, ADR-069): each box is divided by the scale (2x to 4x);
- **a line read again from its crop at 3x** (a mostly Latin line holding Arabic words): each box is
  divided by 3, then moved by the crop's offset on the page.

What each path does with those lines:
- `image_text` joins them with `image_to_string`'s layout, as before;
- `image_data` builds its `OcrResult` from them (`_result_from_lines`), shaped as
  `parse_tesseract_data` shapes Tesseract's own rows.

The language override (`lang=`) still applies. A read with no Arabic in its languages has nothing to
correct and costs one pass.

`parse_tesseract_data` stays, unchanged and exported; its own tests still use it.

## Evidence

- On ADR-069's rendered corpus (32 English and 18 Arabic lines), the structured path's word
  accuracy rose from 0.905 to 0.949, the same as the text path, with no group getting worse. The
  text path is unchanged by the refactor (0.949).
- `tests/unit/test_tesseract_script_mixups.py`:
  - on the real engine: the structured path reads the small invoice line as English, its first
    word's box is at the drawn x (20, ±6 px) inside the 600 x 73 image, and Arabic is still read;
  - with a scripted `pytesseract`: enlarged boxes are divided back, a re-read line's boxes stay
    inside its crop on the page, and an English-only override makes one pass.
- Removing either coordinate mapping makes a test fail.

## Not built (stated, not hidden)

- **Tiny-font word spacing** ("hasa") is still Tesseract's own segmentation.
- **Box precision.** A box mapped back from an enlarged read is rounded to whole pixels and can be
  a pixel or two off the glyphs.
