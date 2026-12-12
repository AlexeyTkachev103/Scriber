"""Optional cleanup and structure instructions for OCR results."""
import re

ELEMENT_RULES = {
    "headings": "Use # for the title, ## for section headings, and [header] or [footer] for running page headers or footers.",
    "tables": "Use one pipe-delimited line per table row, including empty cells: | cell | cell |. Use a divider row only below a real header row.",
    "formulas": "Put each displayed equation on its own line as $$ formula $$ and preserve its symbols. Do not solve it.",
    "lists": "Use - or numbered markers for lists, > for quotes, and [caption] or [footnote] for notes.",
}


def selected_elements(value, engine):
    if not value:
        return ()
    items = value.split(",")
    if any(item not in ELEMENT_RULES for item in items):
        raise ValueError("Unsupported OCR recognition element")
    if engine == "local" and set(items) != {"headings"}:
        raise ValueError("Tesseract can only suggest headings; use a vision engine to recognize other elements.")
    return tuple(item for item in ELEMENT_RULES if item in items)


def structure_instructions(elements):
    if not elements:
        return ""
    return ("\nMark only the selected kinds of structure. Keep other content as plain text. "
            "Keep paragraphs separated by blank lines. Do not wrap the transcript in a code fence. "
            + " ".join(ELEMENT_RULES[item] for item in elements))


ENDING = re.compile(r"(?<![^\W\d_])(?<![-‐])([^\W\d_]+(?:[-‐][^\W\d_]+)*)([-‐\u00ad])[ \t]*$")
STARTING = re.compile(r"[ \t]*([^\W\d_]+(?:[-‐][^\W\d_]+)*)")
NON_PROSE = re.compile(r"^(?:#|\||\$\$|>|\[\w+\]\s|[-*•]\s|\d{1,4}[.)]\s|```)")


def utf16_width(text):
    # Offsets address the browser textarea's UTF-16 indices, not Python code points.
    return len(text.encode("utf-16-le", errors="surrogatepass")) // 2


def join_wrapped_words(text):
    """Join adjacent prose lines at a word break; identify uncertain visible hyphens."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    prose = []
    fence = None
    for line in lines:
        syntax = line.strip()
        if fence:
            prose.append(False)
            if syntax.startswith(fence):
                fence = None
        else:
            prose.append(bool(syntax and not NON_PROSE.match(syntax)))
            if syntax == "$$" or syntax.startswith("```"):
                fence = "$$" if syntax == "$$" else "```"
    output, changes = [], []
    cursor = 0
    trim = False
    for i, raw in enumerate(lines):
        line = raw.lstrip(" \t") if trim else raw
        end = ENDING.search(line) if i + 1 < len(lines) and prose[i] and prose[i + 1] else None
        start = STARTING.match(lines[i + 1]) if end else None
        trim = bool(start and start[1][0].islower() and (end[2] == "\u00ad" or min(len(end[1]), len(start[1])) >= 2))
        part = line[:end.start(2)] if trim else line + ("\n" if i + 1 < len(lines) else "")
        output.append(part)
        cursor += utf16_width(part)
        if trim and end[2] != "\u00ad":
            changes.append(dict(offset=cursor, left=end[1][-48:], right=start[1][:48], mark=end[2]))
    return "".join(output), changes
