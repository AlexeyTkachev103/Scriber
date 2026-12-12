"""Transcript markup shared by the exporters. HTML is treated as text."""
from bisect import bisect_right
from dataclasses import dataclass
import re

from markdown_it import MarkdownIt

HEADING = re.compile(r"^(#{1,6})[ \t]+(.+)$")
LIST = re.compile(r"^(?:([-*•])|(\d{1,4})[.)]) +(.+)$")
TAG = re.compile(r"^\[(caption|footnote|header|footer)\] +(.+)$", re.I)
DIVIDER = re.compile(r"^:?-{2,}:?$")
FENCE = re.compile(r"^```([\w+-]*)$")
INLINE = MarkdownIt('zero').enable(['emphasis', 'backticks', 'escape'])


@dataclass(frozen=True)
class Inline:
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False


def inline_runs(text, *, structured=False):
    if not structured or not any(marker in text for marker in '*_`\\'):
        yield Inline(text)
        return
    bold, italic = 0, 0
    for token in INLINE.parseInline(text)[0].children:
        if token.type.startswith('strong_'):
            bold += token.nesting
        elif token.type.startswith('em_'):
            italic += token.nesting
        elif token.type in ('text', 'code_inline') and token.content:
            yield Inline(token.content, bold > 0, italic > 0, token.type == 'code_inline')
        elif token.type in ('hardbreak', 'softbreak'):
            yield Inline('\n', bold > 0, italic > 0)


def inline_text(text, *, structured=False):
    return ''.join(run.text for run in inline_runs(text, structured=structured))


@dataclass(frozen=True)
class Block:
    kind: str
    text: str = ""
    rows: tuple = ()
    ordered: bool = False
    marker: str = ""
    level: int = 0
    header: bool = False
    runs: tuple[Inline, ...] | None = None


def blocks(text, *, structured=False, keep_breaks=False):
    joiner = "\n" if keep_breaks else " "
    pending, table, result = [], [], []
    header = False
    lines = text.splitlines()
    if structured:
        nonempty = [i for i, line in enumerate(lines) if line.strip()]
        if len(nonempty) >= 2:
            first, last = nonempty[0], nonempty[-1]
            start = lines[first].strip().lower()
            inner = lines[first + 1:last]
            # Some vision models wrap the whole structured transcript in a bare fence.
            has_structure = any(HEADING.fullmatch(s) or s.startswith(('$$', '|')) for s in map(str.strip, inner))
            if lines[last].strip() == '```' and (start in ('```markdown', '```md') or start == '```' and has_structure):
                lines = inner
    fences = [i for i, line in enumerate(lines) if structured and line.strip() == '```']
    math_fences = [i for i, line in enumerate(lines) if structured and line.strip() == '$$']

    def flush():
        nonlocal header
        if pending:
            result.append(Block("body", joiner.join(pending)))
            pending.clear()
        if table:
            result.append(Block("table", rows=tuple(table), header=header))
            table.clear()
        header = False

    index = 0
    while index < len(lines):
        raw = lines[index]
        line = raw if keep_breaks else raw.strip()
        syntax = line.strip()
        if structured and (FENCE.fullmatch(syntax) or syntax == '$$'):
            math = syntax == '$$'
            ends = math_fences if math else fences
            after = bisect_right(ends, index)
            if after < len(ends):
                end = ends[after]
                flush()
                content = '\n'.join(lines[index + 1:end])
                result.append(Block('formula' if math else 'code', content.strip() if math else content))
                index = end + 1
                continue
        index += 1
        if not syntax:
            flush()
        elif structured and syntax.startswith("|") and syntax.endswith("|") and syntax.count("|") >= 3:
            if pending:
                flush()
            row = tuple(part.strip() for part in syntax[1:-1].split("|"))
            # Very wide rows stay as literal text rather than silently dropping cells.
            if len(row) > 12:
                flush()
                pending.append(line)
            elif all(DIVIDER.fullmatch(cell) for cell in row):
                header = header or (len(table) == 1 and len(table[0]) == len(row))
            else:
                table.append(row)
        elif structured and (match := HEADING.fullmatch(syntax)):
            flush()
            level = len(match[1])
            title = re.sub(r'[ \t]+#+[ \t]*$', '', match[2])
            result.append(Block("title" if level == 1 else "subtitle", title, level=level))
        elif structured and (match := LIST.fullmatch(syntax)):
            flush()
            result.append(Block("list", match[3], ordered=bool(match[2]), marker=(match[2] + ".") if match[2] else "•"))
        elif structured and (match := TAG.fullmatch(syntax)):
            flush()
            tag = match[1].lower()
            result.append(Block("header_footer" if tag in ("header", "footer") else tag, match[2]))
        elif structured and syntax.startswith("> "):
            flush()
            result.append(Block("quote", syntax[2:]))
        elif structured and len(syntax) > 4 and syntax.startswith("$$") and syntax.endswith("$$"):
            flush()
            result.append(Block("formula", syntax[2:-2].strip()))
        else:
            if table:
                flush()
            pending.append(line)
    flush()
    return result


def page_blocks(page, *, keep_breaks=False):
    structured = page.get('structured') is True
    return ((block, structured) for block in blocks(page['text'], structured=structured, keep_breaks=keep_breaks))


def flowing_blocks(pages, *, keep_breaks=False):
    """Merge only adjacent body blocks at source page boundaries, not within a page."""
    pending = []
    separator = Inline('\n' if keep_breaks else ' ')

    def join_body():
        if len(pending) == 1:
            return pending[0]
        # Interpret inline markup inside each source block only, including mixed OCR pages.
        runs = []
        for block, structured in pending:
            if runs:
                runs.append(separator)
            runs.extend(inline_runs(block.text, structured=structured))
        return Block('body', runs=tuple(runs)), False

    for page in pages:
        for index, (block, structured) in enumerate(page_blocks(page, keep_breaks=keep_breaks)):
            if pending and (index or block.kind != 'body'):
                yield join_body()
                pending.clear()
            if block.kind == 'body':
                pending.append((block, structured))
            else:
                yield block, structured
    if pending:
        yield join_body()


def block_sections(pages, *, keep_breaks, flow_pages):
    if flow_pages:
        yield flowing_blocks(pages, keep_breaks=keep_breaks)
    else:
        for page in pages:
            yield page_blocks(page, keep_breaks=keep_breaks)


def _plain_blocks(contents):
    result = []
    previous_list = False
    for block, structured in contents:
        if result:
            result.append("\n" if previous_list and block.kind == "list" else "\n\n")
        if block.kind == "table":
            result.append("\n".join("\t".join(inline_text(cell, structured=structured) for cell in row) for row in block.rows))
        elif block.kind in ('formula', 'code'):
            result.append(block.text)
        else:
            text = (''.join(run.text for run in block.runs) if block.runs is not None
                    else inline_text(block.text, structured=structured))
            result.append(f"{block.marker} {text}" if block.kind == 'list' else text)
        previous_list = block.kind == "list"
    return "".join(result)


def plain_text(page, *, keep_breaks=False):
    return _plain_blocks(page_blocks(page, keep_breaks=keep_breaks))


def flowing_text(pages, *, keep_breaks=False):
    return _plain_blocks(flowing_blocks(pages, keep_breaks=keep_breaks))
