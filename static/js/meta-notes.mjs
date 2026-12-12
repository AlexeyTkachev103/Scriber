// Remove recognizable service notes from output, never from the editor or OCR results.
const NOTE = /^(?:(?:text )?(?:unreadable|illegible|indecipherable|unclear|obscured|missing|cut off)(?: text)?|(?:words?|line|section) (?:unreadable|illegible|cut off|missing)|(?:unable|impossible) to read(?: text)?|(?:OCR|transcription|translation) (?:note|error):.+|неразборчиво|нечитаемо|текст обрезан|не удалось прочитать)[.!?]?$/iu;
const TOKENS = /`+[^`\r\n]*?`+|\[([^\[\]\r\n]{1,120})\]/gu;
const SPACE = /[ \t]/;

function cleanLine(line) {
  let out = '', cursor = 0;
  for (const match of line.matchAll(TOKENS)) {
    if (!match[1] || !NOTE.test(match[1].trim().replace(/[ \t]+/g, ' '))) continue;
    const start = match.index, end = start + match[0].length;
    if (line[start - 1] === '\\' || line[end] === '(' || line[end] === '[') continue;
    out += line.slice(cursor, start);
    cursor = end;
    if (!out.trim()) out = '';
    if (!out || SPACE.test(out.at(-1) ?? '')) {
      while (SPACE.test(line[cursor] ?? '')) cursor++;
    }
    if (cursor === line.length || /^[.,;:!?)]/.test(line[cursor])) out = out.trimEnd();
  }
  return out + line.slice(cursor);
}

export function hideMeta(text) {
  if (!text.includes('[')) return text;
  const lines = text.split('\n'), result = [];
  const lastMath = lines.findLastIndex(line => line.trim() === '$$');
  const lastCode = lines.findLastIndex(line => line.trim() === '```');
  let fence = '';
  for (const [index, line] of lines.entries()) {
    const trimmed = line.trim();
    // Do not change example code or equation notation in a complete fenced block.
    if (fence) {
      result.push(line);
      if (trimmed === fence) fence = '';
    } else if (trimmed === '$$' ? index < lastMath : index < lastCode && /^```[\w+-]*$/.test(trimmed)) {
      fence = trimmed === '$$' ? '$$' : '```'; result.push(line);
    } else {
      const clean = cleanLine(line);
      if (clean.trim() || !line.trim()) result.push(clean);
    }
  }
  return result.join('\n');
}

export const withoutMeta = page => ({...page, text:hideMeta(page.text)});
