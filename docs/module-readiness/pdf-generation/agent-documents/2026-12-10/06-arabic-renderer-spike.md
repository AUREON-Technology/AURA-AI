# 06 — Arabic renderer spike (WP3), first result

Date: 2026-12-10. Status: **spike, not a decision.** Nothing was added to `requirements.lock`, the image or the backend.

## What was tried

`fpdf2` with text shaping on (HarfBuzz through `uharfbuzz`), the Cairo font already shipped in
`aura_client/assets/fonts/cairo/` (Regular and Bold), in an isolated scratch virtualenv (Python 3.11,
pure pip wheels, no apt packages). Fixture script: `06-arabic-renderer-spike.py.txt` (a text copy so the
tree stays free of stray Python). One A4 page with: an English paragraph, an Arabic-only paragraph with
diacritics and Arabic-Indic digits, a mixed Arabic/English/number paragraph (a parenthesised English
phrase, a version number, an email address, a date), a mixed-script title, and a two-column table with
right-aligned Arabic cells.

## Observed (verified facts)

- The file renders. The page was rasterised with `pdftoppm` and looked at.
- Letters are joined (shaped), not isolated; paragraphs run right to left with the full stop at the left end;
  English and numbers inside Arabic lines stay left-to-right in the right place; the table columns and cell
  text follow RTL alignment.
- `pdftotext` extracts the text in logical order with Unicode bidi markers around runs. Extraction cannot
  prove shaping is right (it reads characters, not glyphs); only the rasterised page does.
- Only a PDF written for the first time by this library was inspected. No browser, Acrobat or phone viewer was
  tried.

## Not verified

- **A person who reads Arabic has not checked the page.** I can see joined letters and plausible order; I am not
  a substitute for a native reader on ligatures, diacritic placement, digit choice or punctuation direction.
  This blocks marking UX-001 as proven.
- Other viewers (iOS Preview, Android, Acrobat, Chrome) and **copy-paste / search of Arabic text in them**.
- Long documents: page breaks inside RTL paragraphs, repeating table headers, lists, headings, code blocks,
  images, bold/italic runs mid-paragraph.
- Performance and memory for the 10 MB cap; behaviour on a hostile or enormous input.
- Font licence: Cairo is under the SIL Open Font License; bundling it in the backend image needs the licence
  file shipped with it (check, do not assume).
- ReportLab + arabic-reshaper + python-bidi and WeasyPrint were **not** tried; `arabic-reshaper` and
  `python-bidi` were installed in the scratch environment but unused.

## Why fpdf2 first

It installs from wheels (the image and lockfile flow stay as they are), shapes through HarfBuzz rather than a
reshaping workaround, and has tables and RTL support. Its weak spots to test next: rich text (Markdown-ish
input from an agent), and how it handles font fallback when a document holds a script Cairo lacks.

## Next, in order

1. Have the owner (or another Arabic reader) look at the rendered fixture and say what is wrong.
2. Extend fixtures: long RTL paragraph across pages, a list, a heading, bold in mid-sentence, a code block, a long
   table crossing a page, a character Cairo lacks.
3. Only then propose the dependency (hashes via the lock header's `uv pip compile` command, both lockfiles) and
   the font file under the backend, in its own change.

## Update, 2026-12-11 (WP3 built)

The renderer was built on this spike (`aura_core/adapters/pdf_renderer.py`). One thing the spike got wrong by omission:
"`pdftotext` extracts the text in logical order" was true of the letters it checked but not of every word. **With Cairo's
`rlig` feature on, pdfium (Chrome) and poppler read ligature glyphs back in the wrong order**: "المشروع" came out as
"المرشوع", "تجريبي" as "تجرييب", "على" as "عىل". `pypdf` reads them correctly, so a check through `pypdf` alone would miss it. The renderer turns
`rlig` off; every test word then extracts correctly in pypdf, pdfium and poppler, and the page looks the same to me.
Still **not verified by a person who reads Arabic**, and still untried in Acrobat, iOS Preview and Android viewers.
