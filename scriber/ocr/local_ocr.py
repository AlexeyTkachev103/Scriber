"""Tesseract profiles, script detection and confidence-aware page recognition."""
from collections import Counter, defaultdict
from functools import lru_cache
import os
import platform
import re
from shlex import join
from shutil import which
from statistics import median
from subprocess import PIPE, Popen, SubprocessError, TimeoutExpired, run
from tempfile import TemporaryFile
from time import monotonic

from PIL import ImageOps
import pytesseract

from ..settings import private_tmp
from .ocr_jobs import check_cancelled

LANGUAGES = {
    "eng": "English", "rus": "Russian", "fra": "French", "deu": "German",
    "spa": "Spanish", "ita": "Italian", "por": "Portuguese",
    "chi_sim": "Chinese (Simplified)", "jpn": "Japanese",
}
LAYOUTS = {"auto": 3, "block": 6, "sparse": 11}
ALTERNATE_LAYOUT = {"auto": "block", "block": "auto", "sparse": "auto"}
SCRIPT_LANGUAGES = {
    "Latin": ("eng", "fra", "deu", "spa", "ita", "por"), "Cyrillic": ("rus",),
    "Han": ("chi_sim", "jpn"), "Japanese": ("jpn",),
    "Hiragana": ("jpn",), "Katakana": ("jpn",),
}
CJK = re.compile(r"(?<=[\u3000-\u30ff\u3400-\u9fff]) (?=[\u3000-\u30ff\u3400-\u9fff])")


def data_dir(profile):
    suffix = f"TESSDATA_{profile.upper()}"
    return os.environ.get(f"SCRIBER_{suffix}", os.environ.get(f"SCRIBA_{suffix}", "")).strip()


def _tessdata_args(path):
    if any(ord(char) < 32 or char == '"' for char in path):
        raise ValueError("Invalid Tesseract data directory")
    return ["--tessdata-dir", path] if path else []


@lru_cache(maxsize=8)
def _installed(profile, path, system_path):
    try:
        if profile == "best" and not path:
            return frozenset()
        command = [pytesseract.pytesseract.tesseract_cmd, '--list-langs', *_tessdata_args(path)]
        result = run(command, capture_output=True, encoding='utf-8', errors='replace', timeout=5, check=True)
        return frozenset(code for code in result.stdout.splitlines() if re.fullmatch(r'[a-z_]+', code))
    except (SubprocessError, ValueError, OSError):
        return frozenset()


def installed(profile):
    return _installed(profile, data_dir(profile), os.environ.get("TESSDATA_PREFIX", ""))


def language_codes(language):
    if not language or language == "auto":
        raise ValueError("Choose one or more specific text languages for Tesseract.")
    parts = language.split("+")
    if len(set(parts)) != len(parts) or any(part not in LANGUAGES for part in parts):
        raise ValueError("Unsupported OCR language")
    return parts


def _files(codes):
    return ", ".join(f"`{code}.traineddata`" for code in codes)


def package_help(codes, *, binary_missing):
    """Only recommend the binary and data that this selection is missing."""
    system = platform.system()
    if system == "Linux":
        try:
            info = platform.freedesktop_os_release()
        except OSError:
            info = {}
        family = set((info.get("ID", "") + " " + info.get("ID_LIKE", "")).split())
        if family.intersection({"ubuntu", "debian"}):
            packages = (["tesseract-ocr"] if binary_missing else []) + [f'tesseract-ocr-{code.replace("_", "-")}' for code in codes]
            return f"On the Ubuntu/Debian server, run `{join(['sudo', 'apt', 'install', *packages])}`."
        if family.intersection({"fedora", "rhel"}):
            packages = (["tesseract"] if binary_missing else []) + [f"tesseract-langpack-{code}" for code in codes]
            return f"On the Linux server, run `{join(['sudo', 'dnf', 'install', *packages])}`."
    if system == "Darwin" and binary_missing and set(codes).issubset({"eng"}):
        return "On the server, run `brew install tesseract`."
    if system == "Darwin" and binary_missing:
        base = "On the server, run `brew install tesseract`. "
    elif system == "Windows" and binary_missing:
        base = "On the server, install Tesseract and add the Tesseract folder to PATH. "
    else:
        base = "Install Tesseract with the server's package manager. " if binary_missing else ""
    return (base + (f"Add {_files(codes)} to the server's Tesseract data directory." if codes else "")).strip()


def setup_state(language, profile, detect=False):
    """Explain local setup without installing anything or changing the selection."""
    codes = language_codes(language)
    binary_missing = not which(pytesseract.pytesseract.tesseract_cmd)
    available = installed(profile) if not binary_missing else ()
    missing = [code for code in codes if code not in available]
    need_osd = detect and (binary_missing or script_directory() is None)
    problems = ["Tesseract is not installed or is not on PATH."] if binary_missing else []
    if missing:
        problems.append("Missing OCR data: " + ", ".join(LANGUAGES[code] for code in missing) + ".")
    if not missing and not need_osd and not binary_missing:
        return dict(ready=True, message="Tesseract has data for the selected languages.")
    custom = profile == "best" or bool(data_dir(profile))
    packages = ([] if custom else missing.copy()) + (["osd"] if need_osd else [])
    if packages or binary_missing:
        problems.append(package_help(packages, binary_missing=binary_missing))
    if missing and custom:
        if profile == "best":
            problems.append(f"Download {_files(missing)} from tessdata_best and set `SCRIBER_TESSDATA_BEST` to their folder.")
        else:
            problems.append(f"Add {_files(missing)} to the folder configured by `SCRIBER_TESSDATA_FAST`.")
    if need_osd:
        problems.append("Writing-system detection uses OSD data. Until that is installed, OCR uses your selected languages.")
    problems.append("Restart Scriber after changing the setup.")
    return dict(ready=not (missing or binary_missing), message=" ".join(problems))


def check_test_settings(language, profile, detect=False):
    status = setup_state(language, profile, detect)
    if not status["ready"]:
        raise RuntimeError(status["message"])
    return status["message"] if detect and script_directory() is None else ""


def choose_languages(language, available):
    parts = language_codes(language)
    missing = [LANGUAGES[part] for part in parts if part not in available]
    if missing:
        raise ValueError("Install OCR language data for " + ", ".join(missing) + " in the selected profile")
    return parts


def script_directory():
    # OSD can be installed system-wide even when both recognition models are custom.
    candidates = [(profile, data_dir(profile)) for profile in ("fast", "best")] + [("fast", "")]
    for profile, path in candidates:
        if "osd" in _installed(profile, path, os.environ.get("TESSDATA_PREFIX", "")):
            return path
    return None


def _tesseract_output(image, language, directory, psm, output, timeout, cancel):
    """Keep the image in a private temporary file and read results from stdout."""
    deadline = monotonic() + timeout
    check_cancelled(cancel)
    cmd = [pytesseract.pytesseract.tesseract_cmd, 'stdin', 'stdout', '-l', language, '--psm', str(psm),
           *_tessdata_args(directory)]
    if output == 'tsv':
        cmd += ['-c', 'tessedit_create_tsv=1']
    # A seekable temporary input prevents blocking on a full stdin pipe while polling the child.
    with TemporaryFile(dir=private_tmp()) as raw:
        image.save(raw, 'PPM')
        raw.seek(0)
        check_cancelled(cancel)
        if deadline <= monotonic():
            raise RuntimeError('Tesseract timeout')
        try:
            proc = Popen(cmd, stdin=raw, stdout=PIPE, stderr=PIPE)
        except FileNotFoundError as error:
            raise pytesseract.TesseractNotFoundError() from error
        with proc:
            try:
                while True:
                    check_cancelled(cancel)
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise RuntimeError('Tesseract timeout')
                    try:
                        stdout, stderr = proc.communicate(timeout=min(.1, remaining))
                        break
                    except TimeoutExpired:
                        continue
                check_cancelled(cancel)
                if proc.returncode:
                    raise pytesseract.TesseractError(proc.returncode, stderr.decode('utf-8', errors='replace'))
            finally:
                if proc.poll() is None:
                    proc.kill()
    text = stdout.decode('utf-8')
    if output == 'tsv':
        return pytesseract.pytesseract.file_to_dict(text, '\t', -1) or {'text': []}
    return pytesseract.pytesseract.osd_to_dict(text)


def _detect(image, selected, available, timeout, cancel=None):
    path = script_directory()
    if path is None:
        return selected, "Script data unavailable; used selected languages."
    try:
        info = _tesseract_output(image, 'osd', path, 0, 'osd', min(8, timeout), cancel)
        candidates = SCRIPT_LANGUAGES.get(info.get("script"), ())
        if float(info.get("script_conf", 0)) >= 8 and candidates:
            matched = [code for code in selected if code in candidates]
            count = 2 if info["script"] == "Han" else 1
            detected = matched or [code for code in candidates if code in available][:count]
            # Never remove a language explicitly requested for a mixed-script page.
            if detected and len(selected) == 1:
                return detected, f"Detected {info['script']} script; used {' + '.join(detected)}."
        return selected, "Used selected languages (script estimate was inconclusive or languages were mixed)."
    except (RuntimeError, ValueError, OSError):
        return selected, "Could not detect the script; used selected languages."


def summarize(data):
    """Group recognized words in Tesseract's reading order, retaining the line geometry."""
    groups = defaultdict(list)
    for i, word in enumerate(data["text"]):
        confidence = float(data["conf"][i])
        if not word.strip() or confidence < 0:
            continue
        keys = ("block_num", "par_num", "line_num")
        group = tuple(int(data[k][i]) for k in keys)
        rectangle = tuple(int(data[k][i]) for k in ("left", "top", "width", "height"))
        groups[group].append((word.strip(), confidence, *rectangle))
    lines = []
    paragraphs = defaultdict(list)
    scores = []
    for group, words in groups.items():
        text = CJK.sub("", " ".join(w[0] for w in words))
        paragraphs[group[:2]].append(text)
        scores.extend(w[1] for w in words)
        lines.append({"text": text, "left": min(w[2] for w in words), "top": min(w[3] for w in words),
                      "right": max(w[2] + w[4] for w in words), "height": max(w[5] for w in words)})
    return "\n\n".join("\n".join(lines) for lines in paragraphs.values()), lines, scores, len(paragraphs)


def recognize(image, *, language, profile, layout, detect, enhance, timeout, retry_layout=True, cancel=None):
    check_cancelled(cancel)
    if profile not in {"fast", "best"} or layout not in LAYOUTS:
        raise ValueError("Unsupported OCR profile or page layout")
    available = installed(profile)
    selected = choose_languages(language, available)
    deadline = monotonic() + timeout
    with ImageOps.grayscale(image) as gray:
        with (ImageOps.autocontrast(gray, cutoff=1) if enhance else gray.copy()) as prepared:
            if profile == "best" and enhance and max(prepared.size) < 1600:
                scale = min(2, 1600 / max(prepared.size))
                with prepared.resize(tuple(round(x * scale) for x in prepared.size)) as replacement:
                    return _recognize(replacement, selected, available, profile, layout, detect, deadline, retry_layout, cancel)
            return _recognize(prepared, selected, available, profile, layout, detect, deadline, retry_layout, cancel)


def _recognize(image, selected, available, profile, layout, detect, deadline, retry_layout, cancel):
    if detect and deadline > monotonic():
        selected, note = _detect(image, selected, available, deadline - monotonic(), cancel)
    else:
        note = ''
    directory = data_dir(profile)

    def run(psm):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise RuntimeError("Tesseract timeout")
        data = _tesseract_output(image, '+'.join(selected), directory, psm, 'tsv', remaining, cancel)
        text, lines, scores, paragraphs = summarize(data)
        return dict(text=text, lines=lines, confidence=sum(scores) / len(scores) if scores else 0,
                    paragraphs=paragraphs, size=image.size, note=note)

    primary = run(LAYOUTS[layout])
    if retry_layout and primary["confidence"] < 50 and deadline > monotonic():
        try:
            other = run(LAYOUTS[ALTERNATE_LAYOUT[layout]])
        except RuntimeError as exc:
            if not primary["text"] or "timeout" not in str(exc).lower():
                raise
        else:
            if other["confidence"] > primary["confidence"]:
                other["note"] = (note + " Used alternate page layout.").strip()
                return other
    return primary


def mark_headings(result):
    """Suggest headings using line height, without changing Tesseract's reading order."""
    lines = result["lines"]
    if len(lines) < 3:
        return result["text"]
    typical = median(line["height"] for line in lines)
    cutoff = result["size"][1] * .35
    marked = set(i for i, line in enumerate(lines) if line["top"] < cutoff and line["height"] >= typical * 1.4)
    output, index = [], 0
    for text in result["text"].split("\n"):
        if text:
            if index in marked:
                text = "## " + text
            index += 1
        output.append(text)
    return "\n".join(output)


def estimate_layout(result):
    """Estimate formatting from line sizes and positions; classifications are heuristic."""
    width, height = result["size"]
    lines = result["lines"]
    counts = Counter(body=result["paragraphs"], body_lines=len(lines))
    styles = {}
    if lines:
        typical = median(line["height"] for line in lines)
        for line in lines:
            if line["top"] < height * .35 and line["height"] >= typical * 1.4:
                counts["title" if line["height"] >= typical * 1.65 else "subtitle"] += 1
            if re.match(r"(?:[•*-]|\d{1,3}[.)])\s", line["text"]):
                counts["list"] += 1
        for key in ("title", "subtitle"):
            eligible = [line for line in lines if line["height"] >= typical * (1.65 if key == "title" else 1.4)]
            if counts[key] and eligible:
                ratio = median(line["height"] for line in eligible) / max(typical, 1)
                styles[key] = {"size_ratio": round(min(ratio, 3), 2)}
    wide_left = [line for line in lines if line["left"] < width * .35 and line["right"] < width * .53
                 and line["right"] - line["left"] > width * .13]
    wide_right = [line for line in lines if line["left"] > width * .48
                  and line["right"] - line["left"] > width * .13]
    columns = 1
    if len(wide_left) >= 3 and len(wide_right) >= 3:
        left_ys, right_ys = ([line["top"] for line in group] for group in (wide_left, wide_right))
        if min(max(left_ys), max(right_ys)) > max(min(left_ys), min(right_ys)):
            columns = 2
    return {"source": "Tesseract estimate", "page": {"orientation": "landscape" if width > height else "portrait",
            "columns": columns}, "counts": dict(counts), "styles": styles,
            "confidence": {"page": "low", **{key: "low" for key, n in counts.items() if n and key != "body_lines"}}}
