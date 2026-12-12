"""Bounded format presets and merging of multiple page estimates."""
from collections import Counter
from math import isfinite
from statistics import median

KINDS = {
    "title": "Title", "subtitle": "Heading", "body": "Body text", "list": "Lists",
    "table": "Tables", "formula": "Formulas", "caption": "Captions",
    "header_footer": "Headers and footers", "footnote": "Footnotes", "quote": "Quotes",
}
PAGE_OPTIONS = {
    "page_size": ["A4", "Letter"], "orientation": ["portrait", "landscape"],
    "margins": ["normal", "narrow", "wide"], "columns": [1, 2, 3],
    "column_gap": ["medium", "small", "large"],
}
STEP = ["none", "small", "medium", "large"]
STYLE_OPTIONS = {
    "font_category": ["sans", "serif", "mono"], "align": ["left", "center", "right", "justify"],
    "line_spacing": ["single", "1.15", "1.5", "double"],
    "first_line_indent": STEP, "space_before": STEP, "space_after": STEP,
}
TOGGLES = ["bold", "italic", "underline", "caps"]
PAGE_SIZES = {"A4": (595.28, 841.89), "Letter": (612, 792)}
MARGINS = {"narrow": 36, "normal": 48, "wide": 72}
GAPS = {"small": 12, "medium": 24, "large": 36}
SPACING = dict(zip(STEP, (0, .35, .7, 1.25)))
INDENT = dict(zip(STEP, (0, 1, 2, 3)))
LEADING = {"single": 1., "1.15": 1.15, "1.5": 1.5, "double": 2.}
DEFAULT_OVERRIDES = {
    "title": dict(size_ratio=1.65, bold=True, align="center", space_after="medium"),
    "subtitle": dict(size_ratio=1.25, bold=True, space_before="medium"),
    "quote": dict(italic=True, first_line_indent="small"),
    "formula": dict(font_category="mono", align="center"),
    "caption": dict(italic=True, size_ratio=.9, align="center"),
    "footnote": dict(size_ratio=.85), "header_footer": dict(size_ratio=.85, align="center"),
    "table": dict(size_ratio=.9),
}


def number(value, default, minimum, maximum):
    if isinstance(value, bool):
        return default
    try:
        val = float(value)
        return max(minimum, min(maximum, val)) if isfinite(val) else default
    except (ValueError, TypeError, OverflowError):
        return default


def obj(value):
    return value if isinstance(value, dict) else {}


def filtered(value, choices, default=None):
    return next((choice for choice in choices if str(value).strip().lower() == str(choice).lower()), default)


def normalize(data=None, *, fill=True):
    """Normalize only known values. A partial estimate keeps unspecified fields absent."""
    data = obj(data)
    pages = obj(data.get("page"))
    page = {}
    for key, choices in PAGE_OPTIONS.items():
        value = filtered(pages.get(key), choices, choices[0] if fill else None)
        if value is not None:
            page[key] = value
    styles = {}
    supplied = obj(data.get("styles"))
    for kind in KINDS:
        raw = obj(supplied.get(kind))
        defaults = DEFAULT_OVERRIDES.get(kind, {}) if fill else {}
        style = {}
        for key, choices in STYLE_OPTIONS.items():
            fallback = defaults.get(key, "small" if key == "space_after" else choices[0]) if fill else None
            value = filtered(raw.get(key), choices, fallback)
            if value is not None:
                style[key] = value
        for key in TOGGLES:
            if isinstance(raw.get(key), bool):
                style[key] = raw[key]
            elif fill:
                style[key] = defaults.get(key, False)
        ratio = number(raw.get("size_ratio"), defaults.get("size_ratio", 1.) if fill else None, .5, 3.)
        if ratio is not None:
            style["size_ratio"] = ratio
        if style:
            styles[kind] = style
    counts = obj(data.get("counts"))
    confidence = obj(data.get("confidence"))
    tables = data.get("tables")
    tables = tables[:100] if isinstance(tables, list) else []
    source = data.get("source")
    out = {"page": page, "styles": styles, "source": source[:80] if isinstance(source, str) else "Default",
           "counts": {key: int(number(counts[key], 0, 0, 100000)) for key in [*KINDS, "body_lines"] if key in counts},
           "confidence": {key: confidence[key] for key in ["page", *KINDS]
                          if confidence.get(key) in ("low", "medium", "high")},
           "tables": [[int(number(row, 1, 1, 10000)), int(number(col, 1, 1, 100))]
                      for item in tables if isinstance(item, list) and len(item) == 2 for row, col in [item]]}
    size = number(data.get("base_size"), 11. if fill else None, 6., 24.)
    if size is not None:
        out["base_size"] = size
    return out


def consensus(estimates, *, sum_counts=True, fill=True):
    samples = [normalize(item, fill=False) for item in estimates]

    def vote(values):
        if not values:
            return None
        if all(type(value) in (float, int) for value in values):
            return median(values)
        return Counter(values).most_common(1)[0][0]

    def merge(items, keys, numeric=()):
        result = {}
        for key in keys:
            values = [item[key] for item in items if key in item]
            if values:
                result[key] = (sum(values) if sum_counts else round(median(values))) if key in numeric else vote(values)
        return result

    page = merge([item["page"] for item in samples], PAGE_OPTIONS)
    if "columns" in page:
        page["columns"] = Counter(item["page"]["columns"] for item in samples
                                  if "columns" in item["page"]).most_common(1)[0][0]
    result = {"page": page, "styles": {kind: merge([item["styles"].get(kind, {}) for item in samples],
                    [*STYLE_OPTIONS, *TOGGLES, "size_ratio"]) for kind in KINDS},
              "counts": merge([item["counts"] for item in samples], [*KINDS, "body_lines"], [*KINDS, "body_lines"]),
              "confidence": merge([item["confidence"] for item in samples], ["page", *KINDS]),
              "tables": ([table for item in samples for table in item["tables"]] if sum_counts else
                         next((item["tables"] for item in samples if item["tables"]), [])),
              "source": (f"Combined scan ({len(samples)} pages)" if sum_counts else
                         samples[0]["source"] if samples else "Default")}
    return normalize(result, fill=fill)


def geometry(preset):
    page = preset["page"]
    width, height = PAGE_SIZES[page["page_size"]]
    if page["orientation"] == "landscape":
        width, height = height, width
    return width, height, MARGINS[page["margins"]], page["columns"], GAPS[page["column_gap"]]
