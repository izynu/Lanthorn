"""Compress tool output before it re-enters the model's context.

Every retained tool result is re-sent to the model on *every* subsequent turn,
so one `pytest` run or one `ls -R` is paid for again and again. Until now the
only defence was ``_truncate`` at ``max_output_chars`` — a hard cut that drops
the middle, which is often where the traceback was. Compression replaces that
lossy cut with something the model can reason about: progress churn disappears,
repetition collapses to one line plus a count, and anything elided is named
with its exact line range so the model knows to re-run the tool or read a
subrange.

The technique is borrowed from rtk (rtk-ai/rtk): compress what the agent reads
at each tool call, but never drop the signal. The non-negotiables follow from
that:

* Failure lines are never touched. A traceback, a ``FAILED test_x`` line, a
  compiler error or a unified-diff hunk survives byte-for-byte, even when it
  falls inside a region that would otherwise be elided.
* Compression is idempotent. Anything already carrying a marker is returned
  unchanged, so a compressed result can be compressed again at no cost and
  without nesting markers.
* Nothing is dropped silently. Every elision names what went and where.
* Short output is free. Below ``MIN_CHARS`` the string is returned unchanged,
  so the common small tool result pays nothing.
* It never raises. Any internal failure returns the original string; a broken
  compressor must not break the tool that was already working.

Nothing here is tool-specific in the dispatch sense: the tool *name* only
chooses an initial strategy, and the content is sniffed when the name is not
enough (a `bash` call that ran `grep` is still grep output).
"""

from __future__ import annotations

import json
import re

#: Below this many characters a result is already cheap, and the bookkeeping
#: would cost more than the saving. Matches the order of magnitude at which a
#: tool result starts to matter after it is re-sent a few times.
MIN_CHARS = 2_000

#: Every marker this module emits carries this prefix. It doubles as the
#: idempotence guard: an input that already contains it has been compressed
#: once, and compressing it again would only nest markers.
MARKER = "[lanthorn:"

# Line budgets. A head/tail is kept whole on the assumption that errors live at
# both ends: the build announces itself at the top, and the failure summary is
# at the bottom. The middle is where the repetition is.
SHELL_HEAD, SHELL_TAIL = 60, 40
TEXT_HEAD, TEXT_TAIL = 80, 60
SRC_HEAD, SRC_TAIL = 45, 30

#: Search results keep this many hits per file before summarising the rest.
#: Enough to see the shape of every affected file without re-sending a full
#: 500-hit grep on every turn.
SEARCH_PER_FILE = 10

#: A JSON array longer than this is summarised: its first few items survive so
#: the model knows the element shape, and the rest become a counted marker.
JSON_ITEMS, JSON_KEEP = 20, 5

#: A single physical line longer than this is almost never signal in full —
#: minified bundles, base64 blobs, one giant log record. Its head and tail are
#: kept and the middle is counted.
MAX_LINE = 4_000

# ---------------------------------------------------------------------------
# Control sequences
# ---------------------------------------------------------------------------

# CSI sequences (colours, cursor moves), OSC sequences (window titles, hyperlinks)
# and the two-byte Fe escapes. A terminal is not in the loop here: these bytes
# are noise to a model and pure cost to re-send.
_ANSI_RE = re.compile(
    r"\x1b\[[0-9;?]*[ -/]*[@-~]"
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
    r"|\x1b[@-Z\\-_]"
)

#: A redrawn progress bar, not a warning line. Only consulted for lines that
#: already carry a carriage return, so a stray "100%" in a real message is safe.
_PROGRESS_BAR = re.compile(
    r"^\s*\d{1,3}%\s*[\[|]"
    r"|^\s*[\[|][^\n]{3,}[\]|]\s*\d{1,3}%"
)


def strip_ansi(text: str) -> str:
    """Remove terminal control sequences, leaving the text a human would see.

    Public because it is the one part of this module that is unambiguous, and
    callers that only want coloured output cleaned should not have to opt into
    the rest of the compression decisions.
    """
    return _ANSI_RE.sub("", text.replace("\r\n", "\n"))


# ---------------------------------------------------------------------------
# Failure protection
# ---------------------------------------------------------------------------

#: Lines matching this are never elided, collapsed or otherwise rewritten.
#: The list is deliberately literal: these are the spellings the tools this
#: harness drives actually emit. Erring towards keeping a line is safe — it
#: costs tokens, not correctness — so a few broad forms (any ``FooError``) are
#: included alongside the exact tokens.
_FAILURE_RE = re.compile(
    r"Traceback \(most recent call last\)"
    r'|^\s*File "[^"]*", line \d+'
    r"|\bFAILED\b"
    r"|\bERROR\b"
    r"|^\s*E\s{2,}\S"
    # pytest's own pointers into the failing test: the `>` line is the
    # statement that raised and the `___ test_name ___` banner names the test.
    # They carry no "error" token, so a regex keyed on failure words would
    # elide precisely the context that makes the AssertionError readable.
    r"|^>\s"
    r"|^_+ .* _+$"
    r"|^-{10,} .* -{10,}$"
    r"|\berror:"
    r"|^error\[E\d+\]"
    r"|\bAssertionError\b"
    r"|\b[A-Z]\w*Error\b"
    r"|^\s*panic:"
    r"|error TS\d+"
    r"|^FAIL\b"
    r"|undefined reference to"
    r"|collect2: error"
    r"|ld returned \d+ exit status"
    r"|fatal error:"
    r"|Segmentation fault"
    r"|core dumped"
)

#: The lines that open a unified diff. Once one is seen, the +/- body that
#: follows is kept whole: a diff is exactly the thing a model must not have
#: silently reassembled, and a hunk picked apart mid-body is worse than none.
_DIFF_START = re.compile(r"^(?:diff --git |--- |\+\+\+ |@@ |Index: )")


def _protected_flags(lines: list[str]) -> list[bool]:
    """Mark every line that must survive unmodified.

    Diffs are handled as a state machine rather than a per-line regex: a
    removed line in a diff starts with ``-`` and looks like nothing special on
    its own, and it is precisely the line whose loss changes the meaning of the
    patch.
    """
    flags: list[bool] = []
    in_diff = False
    for line in lines:
        if _DIFF_START.match(line):
            in_diff = True
            flags.append(True)
            continue
        if in_diff:
            if line.startswith(("+", "-", " ", "\\")):
                flags.append(True)
                continue
            if not line.strip():
                # A blank line ends the hunk but is harmless to keep.
                flags.append(True)
                in_diff = False
                continue
            in_diff = False
        flags.append(bool(_FAILURE_RE.search(line)))
    return flags


def _is_marker(line: str) -> bool:
    return MARKER in line


# ---------------------------------------------------------------------------
# Shared line machinery
# ---------------------------------------------------------------------------

def _drop_progress(lines: list[str]) -> list[tuple[int, str]]:
    """Collapse carriage-return redraws and drop progress bars.

    A line ending in ``\\r`` is a redraw of the same terminal row; only the last
    segment was ever visible. Keeping the final state is both smaller and more
    truthful than keeping the whole animation. Bars that are clearly bars are
    dropped outright, because a build log's value is in its warnings and its
    exit, not its percentage.

    Numbering is carried alongside the text so that any later elision marker
    still names the line the operator would find in a fresh run of the command.
    """
    out: list[tuple[int, str]] = []
    for num, line in enumerate(lines, 1):
        if "\r" in line:
            tail = line.rsplit("\r", 1)[-1]
            if not tail.strip():
                continue
            if _PROGRESS_BAR.match(tail) or _PROGRESS_BAR.match(line):
                continue
            out.append((num, tail))
            continue
        if _PROGRESS_BAR.match(line) and not _FAILURE_RE.search(line):
            continue
        out.append((num, line))
    return out


def _elide_long_lines(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Trim the middle of a single pathological line, and say how much went."""
    out: list[tuple[int, str]] = []
    for num, line in lines:
        if len(line) <= MAX_LINE:
            out.append((num, line))
            continue
        keep_head = MAX_LINE // 2
        keep_tail = MAX_LINE // 4
        dropped = len(line) - keep_head - keep_tail
        out.append((
            num,
            f"{line[:keep_head]}… {MARKER} elided {dropped} chars in this line] …"
            f"{line[-keep_tail:]}",
        ))
    return out


#: A dropped run shorter than this is kept rather than elided. A marker costs
#: roughly forty characters; keeping six short lines costs less than the
#: marker by the time the model has read it, and it avoids the stutter of
#: "elided 2 lines / elided 1 line" wherever a few protected failure lines
#: break up the middle.
SMALL_GAP = 8


def _keep_mask(
    n: int, protected: list[bool], head: int, tail: int
) -> list[bool]:
    """Which lines survive the head/tail cut. Protected lines always do."""
    if n <= head + tail:
        return [True] * n
    keep = [True] * n
    for i in range(head, n - tail):
        keep[i] = False
    for i, flag in enumerate(protected):
        if flag:
            keep[i] = True
    # Fill short gaps: eliding one or two lines around a kept failure line
    # produces more marker than content, and the marker itself is the cost.
    i = 0
    while i < n:
        if keep[i]:
            i += 1
            continue
        j = i
        while j < n and not keep[j]:
            j += 1
        if j - i < SMALL_GAP:
            for k in range(i, j):
                keep[k] = True
        i = j
    return keep


def _plural(count: int) -> str:
    return "line" if count == 1 else "lines"


def _emit_numbered(
    lines: list[tuple[int, str]], keep: list[bool]
) -> list[tuple[int, str]]:
    """Emit kept lines, replacing each dropped run with a counted range marker."""
    out: list[tuple[int, str]] = []
    n = len(lines)
    i = 0
    while i < n:
        if keep[i]:
            out.append(lines[i])
            i += 1
            continue
        j = i
        while j < n and not keep[j]:
            j += 1
        out.append((
            lines[i][0],
            f"… {MARKER} elided {j - i} {_plural(j - i)}, lines "
            f"{lines[i][0]}-{lines[j - 1][0]}] …",
        ))
        i = j
    return out


def _collapse_identical(
    lines: list[tuple[int, str]], protected: list[bool]
) -> list[tuple[int, str]]:
    """Collapse a run of identical consecutive lines into one plus a count.

    Runs shorter than three are left alone: two identical lines are ordinary
    output, and a marker would cost more than the duplicate. Collapsing happens
    before the head/tail cut so the cut reasons about the reduced text; the
    original line numbers are carried through, so the elision marker that
    follows still names real lines rather than positions in a rewritten list.
    """
    out: list[tuple[int, str]] = []
    n = len(lines)
    i = 0
    while i < n:
        j = i + 1
        collapsible = (
            not protected[i] and not _is_marker(lines[i][1]) and bool(lines[i][1].strip())
        )
        if collapsible:
            while j < n and lines[j][1] == lines[i][1] and not protected[j]:
                j += 1
        run = j - i
        out.append(lines[i])
        if run >= 3:
            out.append((lines[i][0], f"… {MARKER} {run - 1} identical lines omitted]"))
        else:
            out.extend(lines[i + 1:j])
        i = j
    return out


def _collapse_blanks(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Keep at most one blank line in a row.

    Blank lines carry no text, so no marker is owed for them; they are
    separators, and one separator separates exactly as well as nine.
    """
    out: list[tuple[int, str]] = []
    blank_run = 0
    for num, line in lines:
        if line.strip():
            blank_run = 0
            out.append((num, line))
            continue
        blank_run += 1
        if blank_run == 1:
            out.append((num, ""))
    return out


def _compress_lines(text: str, head: int, tail: int, drop_progress: bool) -> str:
    """The general strategy: churn out, repetition out, head and tail kept.

    Order is deliberate. Redraws and bars go first because they were never
    visible text. Repetition goes next, so the head/tail cut sees the real
    length of the output rather than a run of identical lines. The cut comes
    last, and only it names line ranges — everything before it preserves the
    original numbering, so those ranges are honest.
    """
    lines = text.split("\n")
    numbered = (
        _drop_progress(lines)
        if drop_progress
        else list(enumerate(lines, 1))
    )
    numbered = _elide_long_lines(numbered)
    numbered = _collapse_identical(
        numbered, _protected_flags([ln for _, ln in numbered])
    )
    plain = [ln for _, ln in numbered]
    keep = _keep_mask(len(numbered), _protected_flags(plain), head, tail)
    numbered = _emit_numbered(numbered, keep)
    numbered = _collapse_blanks(numbered)
    return "\n".join(ln for _, ln in numbered)


# ---------------------------------------------------------------------------
# Source files
# ---------------------------------------------------------------------------

#: Structure-signalling lines: the declarations that say what is in a file.
#: A model reading a long file mostly needs the map, not every body line, and
#: it can ask for a subrange once it knows where to look.
_STRUCT_RE = re.compile(
    r"^(?:import\s|from\s+\S+\s+import\b|class\s+\w|def\s+\w|async\s+def\s+\w"
    r"|@\w|export\s|public\s|private\s|protected\s|static\s|interface\s+\w"
    r"|type\s+\w|enum\s+\w|func\s|package\s|namespace\s|struct\s+\w|impl\b"
    r"|use\s|mod\s|#include|contract\s|module\s|require\(|describe\(|it\("
    r"|test\(|const\s|let\s|var\s|fn\s|pub\s|template\b|if\s+__name__"
    r"|[A-Za-z_][\w ]{0,60}:\s*$)"
)

#: `read_file` renders a line-number gutter; the declaration test must look
#: past it or every line would be judged by its number.
_GUTTER = re.compile(r"^(\s*)(\d+)(\s*│\s*)(.*)$")


def _strip_gutter(line: str) -> str:
    m = _GUTTER.match(line)
    return m.group(4) if m else line


def _is_structural(line: str) -> bool:
    """Whether a line signals structure rather than body.

    Indentation is stripped before the test: a method inside a class is as much
    a declaration as a top-level function, and judging by column zero would
    count only the first one in a file.
    """
    return bool(_STRUCT_RE.match(_strip_gutter(line).lstrip()))


def _compress_source(text: str) -> str | None:
    """Keep the map of a source file, elide long untouched bodies.

    Returns ``None`` when so much of the file is declarations that there is
    nothing worth eliding; the caller then falls back to the general strategy
    rather than pretending a marker helped.
    """
    lines = text.split("\n")
    if len(lines) < 4 * (SRC_HEAD + SRC_TAIL):
        return None
    protected = _protected_flags(lines)
    numbered: list[tuple[int, str]] = []
    keep: list[bool] = []
    structural = [_is_structural(ln) for ln in lines]
    n = len(lines)
    for i, line in enumerate(lines):
        m = _GUTTER.match(line)
        numbered.append((int(m.group(2)) if m else i + 1, line))
        keep.append(
            i < SRC_HEAD
            or i >= n - SRC_TAIL
            or protected[i]
            or structural[i]
        )
    if sum(keep) > 0.85 * n:
        return None
    numbered = _emit_numbered(numbered, keep)
    numbered = _collapse_identical(
        numbered, _protected_flags([ln for _, ln in numbered])
    )
    numbered = _collapse_blanks(numbered)
    return "\n".join(ln for _, ln in numbered)


# ---------------------------------------------------------------------------
# Search results
# ---------------------------------------------------------------------------

#: `path:line:content`, the shape of grep, ripgrep and every compiler that
#: quotes a location. The validator rejects lines whose "path" has a space in
#: it, which is what keeps pytest's `E   assert ...` detail lines from being
#: mistaken for hits.
_SEARCH_LINE = re.compile(r"^(?P<file>\S.*?):(?P<line>\d+):(?P<rest>.*)$")


def _search_hit(line: str) -> re.Match | None:
    m = _SEARCH_LINE.match(line)
    if not m:
        return None
    path = m.group("file")
    if " " in path or ("/" not in path and "." not in path):
        return None
    return m


def _looks_searchy(text: str) -> bool:
    sample = text.split("\n")[:400]
    considered = [ln for ln in sample if ln.strip()]
    if not considered:
        return False
    hits = sum(1 for ln in considered if _search_hit(ln))
    return hits >= 5 and hits >= 0.5 * len(considered)


def _compress_search(text: str) -> str | None:
    """Keep the first hits per file, count the rest once.

    Per file rather than globally, because the distribution is the finding: a
    file with 400 matches is a different problem from 400 files with one, and
    a global cap of N would hide the second case entirely.
    """
    lines = text.split("\n")
    protected = _protected_flags(lines)
    seen: dict[str, int] = {}
    kept: list[tuple[int, str]] = []
    remaining = 0
    files_remaining: set[str] = set()
    for i, line in enumerate(lines):
        m = _search_hit(line)
        if m is None:
            kept.append((i + 1, line))
            continue
        path = m.group("file")
        count = seen.get(path, 0)
        seen[path] = count + 1
        if protected[i] or count < SEARCH_PER_FILE:
            kept.append((i + 1, line))
        else:
            remaining += 1
            files_remaining.add(path)
    if not remaining:
        return None
    kept = _collapse_blanks(kept)
    kept.append((
        len(lines),
        f"… {MARKER} {remaining} more matches in {len(files_remaining)} files]",
    ))
    return "\n".join(ln for _, ln in kept)


# ---------------------------------------------------------------------------
# JSON / data
# ---------------------------------------------------------------------------

def _parse_json(text: str):
    probe = text.strip()
    if not probe or probe[0] not in "[{":
        return None
    try:
        return json.loads(probe)
    except (ValueError, RecursionError):
        return None


def _keys_note(items: list) -> str:
    """The keys of the summarised items, so the elided shape is still legible."""
    keys: list[str] = []
    for item in items:
        if isinstance(item, dict):
            for key in item:
                if key not in keys:
                    keys.append(key)
        if len(keys) >= 8:
            break
    return ("keys: " + ", ".join(keys[:8])) if keys else "no dict keys"


def _compress_json(text: str) -> str | None:
    """Summarise arrays the model does not need element by element."""
    obj = _parse_json(text)
    if obj is None:
        return None

    def walk(value, depth: int = 0):
        if depth > 12:
            return value
        if isinstance(value, list):
            if len(value) > JSON_ITEMS:
                head = [walk(v, depth + 1) for v in value[:JSON_KEEP]]
                head.append(
                    f"… {MARKER} {len(value) - JSON_KEEP} more items "
                    f"({_keys_note(value)})]"
                )
                return head
            return [walk(v, depth + 1) for v in value]
        if isinstance(value, dict):
            return {k: walk(v, depth + 1) for k, v in value.items()}
        return value

    try:
        rendered = json.dumps(walk(obj), indent=2, ensure_ascii=False)
    except (TypeError, ValueError, RecursionError):
        return None
    return rendered if len(rendered) < len(text) else None


# ---------------------------------------------------------------------------
# Strategy selection
# ---------------------------------------------------------------------------

_TEXT_TOOLS = {"web_fetch", "search_web", "read_url", "fetch_url"}
_LINE_TOOLS = {"glob", "list_dir"}


#: Declarations that are unambiguous on their own. Used only to decide whether
#: a blob *is* source; the broader ``_STRUCT_RE`` above decides which lines of
#: a file that already is source must survive.
_STRONG_SRC = re.compile(
    r"^(?:import\s|from\s+\S+\s+import\b|class\s+\w|def\s+\w|async\s+def\s"
    r"|func\s+\w|fn\s+\w|package\s+\w|#include\s|public\s|private\s|protected\s"
    r"|struct\s+\w|impl\b|interface\s+\w|export\s+(?:default|const|function|class)"
    r"|namespace\s+\w|module\s+\w)"
)


#: A test or build log can quote `def` and `class` lines from a traceback,
#: which is enough to fool a declaration-only test. These are the shapes that
#: identify a log, and they win over declarations: the cost of treating a log
#: as source is that its failure lines get elided as "body", which is the one
#: thing compression must never do.
_LOG_SHAPE = re.compile(
    r"^=+ .* =+$"
    r"|^\s*collected \d+ item"
    r"|\bPASSED\b|\bSKIPPED\b|\bXFAIL\b"
    r"|^\s*-{10,} .* -{10,}$"
    r"|^\s*\d{4}-\d\d-\d\d[ T]\d\d:\d\d"
    r"|^\s*(?:DEBUG|INFO|WARNING|CRITICAL)\b"
)


def _looks_loggy(text: str) -> bool:
    lines = [ln for ln in text.split("\n") if ln.strip()]
    if not lines:
        return False
    shaped = sum(1 for ln in lines if _LOG_SHAPE.search(ln))
    return shaped >= 3 and shaped >= 0.01 * len(lines)


def _looks_sourcey(text: str) -> bool:
    """Whether a blob is source rather than log or prose.

    The test counts *top-level* declarations, not merely the words: a
    traceback excerpt containing ``    def test_case_0():`` is not a module,
    and reading it as one would elide the failure lines around it. Indented
    declarations are skipped here even though they survive *within* a file
    already known to be source.

    A log shape short-circuits first, because a pytest summary carries enough
    declaration-looking lines to pass the count on its own.
    """
    if _looks_loggy(text):
        return False
    lines = [ln for ln in text.split("\n") if ln.strip()]
    if len(lines) < 40:
        return False
    strong = 0
    structural = 0
    for ln in lines:
        body = _strip_gutter(ln)
        if body[:1] in (" ", "\t"):
            continue
        if _STRONG_SRC.match(body):
            strong += 1
        if _is_structural(ln):
            structural += 1
    return strong >= 3 and structural >= 3


def _choose(name: str, text: str) -> str:
    key = (name or "").lower()
    if key == "grep":
        return "search" if _looks_searchy(text) else "lines"
    if key in _LINE_TOOLS:
        return "lines"
    if key == "read_file":
        if _parse_json(text) is not None:
            return "json"
        return "source" if _looks_sourcey(text) else "text"
    if key in _TEXT_TOOLS:
        return "text"
    # bash, MCP tools and anything unknown: the name says nothing reliable
    # about the shape, so the content decides.
    if _parse_json(text) is not None:
        return "json"
    if _looks_searchy(text):
        return "search"
    if _looks_sourcey(text):
        return "source"
    return "shell"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def compress_tool_output(name: str, output: str, cfg=None) -> tuple[str, dict]:
    """Compress one tool result. Returns ``(text, stats)`` and never raises.

    ``stats`` always has ``original_chars``, ``final_chars``, ``saved_chars``
    and ``mode``. ``mode`` names the strategy that actually ran, or the reason
    nothing did — ``short`` (below the threshold), ``disabled`` (the config
    switch is off), ``already`` (already compressed), ``passthrough`` (no
    strategy produced a saving) or ``error`` (an internal failure, original
    returned).
    """
    original = output if isinstance(output, str) else str(output)
    stats: dict = {
        "original_chars": len(original),
        "final_chars": len(original),
        "saved_chars": 0,
        "mode": "none",
    }
    try:
        if cfg is not None and not getattr(cfg, "compress_output", True):
            stats["mode"] = "disabled"
            return original, stats
        if not isinstance(output, str):
            stats["mode"] = "short"
            return original, stats

        # ANSI comes off BEFORE the size gate, not after it. Escape codes are
        # pure cost — the model cannot read them, and a short result was
        # previously returned untouched with its colour intact, which is the
        # one case where the cheapest improvement was skipped. A run of 50
        # coloured lines is 850 chars: under MIN_CHARS, so it used to skip.
        text = strip_ansi(original)
        if len(text) != len(original):
            stats.update(final_chars=len(text), saved_chars=len(original) - len(text))

        if len(original) <= MIN_CHARS:
            if text != original:
                stats["mode"] = "ansi"
                return text, stats
            stats["mode"] = "short"
            return original, stats
        if MARKER in original:
            # Compressing twice must be a no-op: markers are counted text, and
            # re-eliding around them would nest ranges that no longer refer to
            # the original file.
            stats["mode"] = "already"
            return original, stats

        mode = _choose(name, original)

        if mode == "json":
            result = _compress_json(text)
            if result is None:
                mode = "text"
                result = _compress_lines(text, TEXT_HEAD, TEXT_TAIL, True)
        elif mode == "search":
            result = _compress_search(text)
            if result is None:
                mode = "lines"
                result = _compress_lines(text, SHELL_HEAD, SHELL_TAIL, True)
        elif mode == "source":
            result = _compress_source(text)
            if result is None:
                mode = "text"
                result = _compress_lines(text, TEXT_HEAD, TEXT_TAIL, True)
        elif mode == "text":
            result = _compress_lines(text, TEXT_HEAD, TEXT_TAIL, False)
        elif mode == "lines":
            result = _compress_lines(text, SHELL_HEAD, SHELL_TAIL, True)
        else:
            mode = "shell"
            result = _compress_lines(text, SHELL_HEAD, SHELL_TAIL, True)

        if result is None:
            result = text
        if len(result) >= len(original):
            # The strategy found nothing worth eliding. ANSI stripping alone
            # may still have paid, and that is worth reporting honestly.
            if text != original:
                stats.update(
                    original_chars=len(original),
                    final_chars=len(text),
                    saved_chars=len(original) - len(text),
                    mode="ansi",
                )
                return text, stats
            stats["mode"] = "passthrough"
            return original, stats

        stats.update(
            original_chars=len(original),
            final_chars=len(result),
            saved_chars=len(original) - len(result),
            mode=mode,
        )
        return result, stats
    except Exception:  # noqa: BLE001 - a broken compressor must not break a tool
        stats.update(
            original_chars=len(original),
            final_chars=len(original),
            saved_chars=0,
            mode="error",
        )
        return original, stats
