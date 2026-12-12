# Choosing recognition options

Pick the language printed on the page under **This scan**, then choose your OCR engine in **App settings**. The scan settings stay open below the photos and apply to the batch. English is the starting choice; add a second language only if it appears in the source. **Automatic (AI)** is a hint-free option for supported vision engines. Ollama Cloud in Scriber supports English, Russian, or both. Switching engines does not clear your language choices.

## Start with the page layout

These pictures illustrate input types, not OCR output or measured accuracy.

| Example | Use this Tesseract layout |
| --- | --- |
| ![Page with a heading and two columns](../static/examples/full-page.svg) | **Full page / columns:** start here for a book page, article, or any page that combines headings and columns. |
| ![Single cropped paragraph](../static/examples/single-block.svg) | **Single block / crop:** pick this for an excerpt, one regular column, or a tight crop around one block of print. |
| ![Separated text on a label](../static/examples/scattered-text.svg) | **Scattered text / labels:** useful for short, isolated text such as packaging, signs, or labels. Review the order manually. |

**Try another layout if confidence is low** is on by default for Tesseract. It can run a second pass and keep the result with higher OCR confidence. It may add time, and higher confidence is not a guarantee of correct text. Turn it off when you've chosen a good layout and want predictable one-pass processing.

## Compare print quality and contrast

![Clear print compared with smaller, worn print](../static/examples/print-detail.svg)

- **Standard (quicker):** use the installed standard data first, especially for sharp, evenly lit print.
- **Best language models (slower):** try this on small, unusual, or difficult print if Standard misses words. Download just the selected language files from [tessdata_best](https://github.com/tesseract-ocr/tessdata_best) into a separate folder. Set `SCRIBER_TESSDATA_BEST` in `private/.env` to its absolute path and restart. Compare the result on a representative page before using it for a whole book.
- **Improve photo contrast:** try this on gray paper or faded print. Switch it off if thin strokes disappear or a clean scan reads better without it. It adjusts the OCR input, not your original preview or the page image used in searchable PDF.

![Identical text shown faded on gray and clearer on white](../static/examples/photo-contrast.svg)

**For a photographed book:** split a two-page spread into two images, trim dark borders without clipping text, and rotate or retake a skewed or blurred page. A clearer photo often helps more than another recognition pass. Review line order, punctuation, and numbers before copying.

**Keep original line breaks** is a copy and export setting, not an OCR quality option. Leave it off when you want book paragraphs to flow as prose; turn it on for verse, line-by-line transcription, or preserving intentional line endings. Go to **This scan → Photo and text → See examples** for side-by-side screenshots of what each checkbox changes.

## Review wrapped words and document structure

Use **Load example** beside the file picker to add three English garden pages without starting OCR. After transcribing, compare **Copy all text** with **Flow text across pages** off and on. With **Keep original line breaks** off, the end of page 2 and the start of page 3 read as one sentence: “To compare the two beds, measure both from the inside edge of the frame.” Under **Document output**, the live preview shows the selected page or the combined transcript when flow is on.

[Download the Russian example scan](../static/examples/structure-demo.png) and choose **Russian** under **This scan**. The first paragraph has both a normal word split (`под-` / `готовку`) and a compound split (`научно-` / `технический`). It also contains an inline hyphen in `психолого-педагогическую`.

1. Enable **Join words split at line ends** and transcribe. Scriber removes likely printing hyphens between adjacent prose lines, but cannot always tell them from real hyphens. **Preview** lists the visible hyphens that were removed. Choose **Keep hyphen** for `научно-технический`; leave `подготовку` joined. Inline hyphens are not removed. The rule applies only to newly transcribed OCR pages, not to selectable PDF text.
2. Under **Photo and text → Identify document elements**, select **Headings and page headers**, **Tables**, **Formulas**, or **Lists and notes** before transcribing with a vision engine. **See examples** shows what plain and structured text look like. Tesseract uses size and position to suggest headings; use a vision engine for running headers, tables, formulas, or lists. Detection is not guaranteed. Verify numbers, table cells, and symbols against the source.
3. Open **Preview** and select a marker such as **Table 1** or **Formula 1** to jump to that fragment. Tables display as cells, and formulas such as `x^2 + y^2 = r^2` are typeset in the browser without an internet connection. If a formula can’t be rendered, Preview shows its source text. Click **Preview** again to edit. **Text PDF** typesets common formulas, and **Word** saves them as editable equations. Unsupported formulas fall back to their source text without `$$` markers. Copy, TXT, and PDFs with original photos use clean plain text.

## Try and reuse a document preset

1. In **Document output**, choose **Scan format** to estimate layout from your page images, or try a preset: **Book page** for one column of serif text, **Two-column article** for a compact layout, or **Wide-margin notes** for larger type and extra room. Both approaches change the preview and Word/Text PDF formatting, not the transcript.
2. Adjust **Page layout** or **Text styles**. **Column gap** only applies to two or three columns. The ruler in the preview marks the space between columns and does not appear in exports.
3. Use **Save preset** to download your edited layout as JSON. Use **Load preset** to reopen that file, or **Reset styles** to return to the default layout.
