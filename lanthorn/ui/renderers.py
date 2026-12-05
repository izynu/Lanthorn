"""Rich renderables: tool panels, diffs, code, and the banner."""

from __future__ import annotations

import re

from rich.console import Group, RenderableType
from rich.panel import Panel
from rich.padding import Padding
from rich.syntax import Syntax
from rich.cells import cell_len
from rich.text import Text

from ..theme import TOOL_ICONS, Palette
from . import gradient
from .markdown import markdown_line, markdown_text

# ---------------------------------------------------------------------------
# Language detection for syntax highlighting
# ---------------------------------------------------------------------------
_EXT_LANG = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "tsx", ".jsx": "jsx",
    ".json": "json", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml",
    ".sh": "bash", ".bash": "bash", ".zsh": "bash", ".fish": "bash",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cc": "cpp",
    ".rs": "rust", ".go": "go", ".rb": "ruby", ".php": "php",
    ".html": "html", ".htm": "html", ".css": "css", ".scss": "scss",
    ".xml": "xml", ".sql": "sql", ".md": "markdown", ".java": "java",
    ".kt": "kotlin", ".swift": "swift", ".lua": "lua", ".pl": "perl",
    ".ini": "ini", ".cfg": "ini", ".conf": "ini", ".dockerfile": "docker",
}


def lang_for_path(path: str) -> str:
    name = path.rsplit("/", 1)[-1].lower()
    if name in {"dockerfile", "makefile", "rakefile"}:
        return "docker" if name == "dockerfile" else "make"
    for ext, lang in _EXT_LANG.items():
        if name.endswith(ext):
            return lang
    return "text"


def detect_lang_for_command(cmd: str) -> str:
    first = cmd.strip().split()[0] if cmd.strip() else ""
    mapping = {
        "python": "python", "python3": "python", "pip": "bash", "pytest": "python",
        "node": "javascript", "npm": "bash", "npx": "bash", "yarn": "bash",
        "cargo": "rust", "go": "go", "git": "bash", "docker": "bash",
        "make": "make", "curl": "bash", "nmap": "bash",
    }
    return mapping.get(first, "bash")


# ---------------------------------------------------------------------------
# Syntax highlight theme for the "console" — keeps everything green-tinted.
# ---------------------------------------------------------------------------
def hacker_syntax(code: str, lang: str, palette: Palette, *, line_numbers: bool = True) -> Syntax:
    theme = _mono_theme(palette)
    return Syntax(
        code,
        lang,
        theme=theme,
        line_numbers=line_numbers,
        word_wrap=True,
        background_color=palette.bg,
    )


def _mono_theme(palette: Palette):
    """Reference-design pygments theme: keywords blue, strings green/amber,
    class names amber, comments dim (not monochrome green).

    Reference screenshot shows:
    - Keywords (def, class, import, from, etc.) → blue
    - Strings (single quotes) → green
    - Strings (double quotes) → amber
    - Class names → amber
    - Comments → dim
    - Name.Function → primary (warm white)
    - Numbers → accent
    - Operators → primary
    """
    from pygments.style import Style as PygStyle
    from pygments.token import (
        Comment, Error, Generic, Keyword, Name, Number, Operator, String, Token,
    )

    p, dim, accent, red, amber = (
        palette.primary, palette.dim, palette.accent, palette.red, palette.amber,
    )
    # Blue for keywords - use palette.blue if available, otherwise a blue hex
    blue = getattr(palette, 'blue', '#5ea1ff')

    class Mono(PygStyle):
        background_color = palette.bg
        # Reference: single-quote strings → green (accent), double-quote → amber
        # Keywords → blue, Class names → amber, Comments → dim
        styles = {
            Token: p,
            Comment: dim,
            Keyword: f"bold {blue}",          # blue keywords
            Operator: p,
            Name: p,
            Name.Builtin: accent,
            Name.Function: f"bold {p}",       # function names warm white
            Name.Class: f"bold {amber}",      # class names amber
            Name.Exception: f"bold {amber}",  # exception classes amber
            Name.Decorator: accent,           # decorators accent
            String: f"{palette.accent}",      # default strings → green
            String.Single: f"{palette.accent}",  # single-quote strings → green
            String.Double: f"{amber}",        # double-quote strings → amber
            String.Affix: amber,              # f-string prefix amber
            String.Interpol: p,               # f-string interpolation primary
            Number: accent,
            Generic: p,
            Generic.Deleted: red,
            Generic.Inserted: accent,
            Error: red,
        }

    return Mono


# ---------------------------------------------------------------------------
# Tool panels
# ---------------------------------------------------------------------------
#: How a tool is named in a card's first row. The Claude Code spelling, because
#: it is the one a reader of a coding agent's transcript already knows: a verb
#: with its argument in brackets, not an uppercase tag.
TOOL_VERBS = {
    "read_file": "Read",
    "write_file": "Write",
    "edit_file": "Update",
    "list_dir": "List",
    "glob": "Glob",
    "grep": "Grep",
    "bash": "Bash",
    "web_search": "Search",
    "web_fetch": "Fetch",
    "todo": "Todo",
    "agent": "Agent",
    "task": "Task",
    "generate_image": "Image",
}


def duration(seconds: float) -> str:
    """A span of time as ``MM:SS m`` under an hour, ``HH:MM h`` above it.

    The earlier format was a bare ``1.4s``, which is fine for a tool call and
    useless for a turn that took minutes: the operator had to do the arithmetic
    to know whether they had been waiting 90 seconds or 15. The trailing letter
    states which unit the first field is in, so ``01:30 m`` and ``01:30 h`` are
    never confused with each other.
    """
    total = max(0, int(round(float(seconds or 0))))
    if total >= 3600:
        hours, rem = divmod(total, 3600)
        return f"{hours:02d}:{rem // 60:02d} h"
    return f"{total // 60:02d}:{total % 60:02d} m"


def tool_verb(name: str) -> str:
    """The verb a card's first row shows for *name*."""
    return TOOL_VERBS.get(name, name.replace("_", " ").title())


def _header(name: str, args: dict, palette: Palette, status: str = "",
            max_len: int | None = 200, tag: str = "",
            tag_color: str = "") -> Text:
    """``[ TOOL ]  tag  detail  status``.

    ``tag`` is the agent a hunt call belongs to; it sits directly after the tool
    label so the attribution reads first and the command second.
    """
    icon = TOOL_ICONS.get(name, "▸")
    label = name.upper().replace("_", " ")
    t = Text()
    t.append(f"[ {icon} {label} ]", style=f"bold {palette.primary}")
    if tag:
        t.append("  " + tag, style=f"bold {tag_color or palette.accent}")
    detail = _detail(name, args, max_len=max_len)
    if detail:
        t.append("  " + detail, style=palette.accent)
    if status:
        t.append("  " + status, style=palette.dim)
    return t


def _detail(name: str, args: dict, max_len: int | None = 200) -> str:
    """The one-line gist of a tool call.

    ``max_len`` of None means no truncation at all — used by the hunt panels,
    where a long pipeline has to be readable in full rather than cut off at the
    point the interesting part starts.
    """
    if name == "bash":
        cmd = args.get("command", "")
        if not cmd:
            # No command to show — a bare "$" in a title is noise, and the hunt
            # panels put the command in the body and pass empty args here.
            return ""
        if max_len is None or len(cmd) <= max_len:
            return "$ " + cmd
        return "$ " + cmd[: max_len - 1] + "…"
    if name in {"read_file", "write_file", "edit_file", "list_dir"}:
        return str(args.get("path", ""))
    if name == "glob":
        return f"{args.get('pattern','')} @ {args.get('path','.')}"
    if name == "grep":
        return f"/{args.get('pattern','')}/ @ {args.get('path','.')}"
    if name == "generate_image":
        prompt = str(args.get("prompt", ""))
        if max_len is None or len(prompt) <= max_len:
            return prompt
        return prompt[: max_len - 1] + "…"
    return ""


def tool_call_panel(name: str, args: dict, palette: Palette) -> Group:
    """The card for a tool that has been *requested* but not yet answered."""
    return tool_card(name, args, palette, summary="requested", preview_lines=0)


def _tool_body(name: str, args: dict, output: str,
               palette: Palette) -> RenderableType:
    """The body of a finished tool call: bash gets shell highlighting, a read
    gets its file's language, everything else gets the diff/error heuristic."""
    if name == "bash":
        lang = detect_lang_for_command(args.get("command", ""))
        return hacker_syntax(output, lang, palette, line_numbers=False)
    if name == "read_file":
        # A read is shown as the file it read: line numbers down the side, so
        # the body reads as a listing rather than as loose output.
        lang = lang_for_path(args.get("path", ""))
        return hacker_syntax(output, lang, palette, line_numbers=True)
    return render_output_text(output, palette)


def _exit_badge(meta: dict, palette: Palette) -> Text:
    """The right-hand status chip on a bash panel (used by the hunt view)."""
    exit_code = meta.get("exit")
    if meta.get("timeout"):
        return Text(" TIMEOUT ", style=f"bold white on {palette.amber}")
    if exit_code is None:
        return Text(" EXEC ", style=f"bold white on {palette.dim}")
    if exit_code == 0:
        return Text(" EXIT 0 ", style=f"bold black on {palette.accent}")
    return Text(f" EXIT {exit_code} ", style=f"bold white on {palette.red}")


def _result_summary(name: str, args: dict, output: str, meta: dict,
                    is_error: bool) -> str:
    """The card caption for a finished call: what came back, in a few words.

    Derived from the output rather than asked of the tool: the agent's tool
    layer reports an exit code and a diff, and the one number a reader wants
    from a read is how many lines it got.
    """
    meta = meta or {}
    if name == "bash":
        code = meta.get("exit")
        if meta.get("timeout"):
            return "Timed out"
        if code not in (None, 0) or is_error:
            return f"exit {code if code is not None else 'error'}"
        # What a test run says when it passes: ``9 passed (0.31s)``. The last
        # line of a test runner's output is that summary; when the command
        # was not one, the exit status is the honest answer.
        last = next((ln.strip() for ln in reversed(output.splitlines())
                     if ln.strip()), "")
        if re.search(r"\b\d+ passed\b", last):
            # ``9 passed in 0.31s`` reads as the reference's ``9 passed (0.31s)``.
            # Only close the bracket when one was opened: a bare ``12 passed``
            # has no duration to wrap, and appending ")" unconditionally printed
            # "12 passed)" — a stray bracket with no opening one.
            if " in " in last:
                return last.replace(" in ", " (", 1) + ")"
            return last
        return "exit 0"
    if name == "read_file":
        lines = output.count(chr(10)) + (1 if output.strip() else 0)
        return f"Read {lines} lines"
    if name == "list_dir":
        entries = len([ln for ln in output.splitlines() if ln.strip()])
        return f"{entries} entries"
    if name in {"grep", "glob"}:
        hits = len([ln for ln in output.splitlines() if ln.strip()])
        return f"{hits} matches"
    if name in {"write_file", "edit_file"}:
        return "written"
    if name in {"web_fetch", "search_web"}:
        # What came back, not the word "done". The operator's complaint was
        # `└ done` under `● Fetch()` — a caption that says nothing about the
        # call it sits under. A fetch reports its size; a search its hits.
        body = (output or "").strip()
        if is_error or not body:
            return "failed" if is_error else "empty"
        if name == "search_web":
            hits = len([ln for ln in body.splitlines() if ln.strip()])
            return f"{hits} results"
        return f"{len(body):,} bytes"
    if name.startswith(("agent_", "report_", "hunt_")):
        return "sent" if name.endswith(("_send", "_inbox", "_finding")) else "ok"
    if name.startswith("ldxhub_"):
        return name.split("_", 1)[1] + "ed" if not is_error else "failed"
    if is_error:
        return "failed"
    # The last resort says what the call produced in size rather than the
    # contentless "done": a caption under a tool row has to answer "what did
    # this do", and "done" answers nothing.
    body = (output or "").strip()
    return f"{len(body.splitlines())} lines" if body else "no output"


#: The verb OpenCode uses per tool kind in its collapsed activity rows, and the
#: plural noun. Measured from its TUI: a run of tool calls folds to
#: ``+1 command, 1 thought`` — a count, not the output.
_COLLAPSED_VERBS: dict[str, str] = {
    "bash": "command",
    "run_shell": "command",
    "read_file": "read",
    "list_files": "read",
    "grep": "read",
    "search_web": "search",
    "web_fetch": "fetch",
    "write_file": "write",
    "edit_file": "edit",
}


def live_state_row(text: str, palette: Palette, *, glow: float | None = None,
                   warn: bool = False) -> Text:
    """One transcript row: ``⠋ Thinking ↑ 2.9K ↓ 207``.

    This is the live state drawn as part of the chat rather than as chrome over
    it. It is the newest line of the transcript and is rewritten in place as
    the work moves, so it reads as "what is happening now" in the same column
    as everything that already happened.

    Dim on purpose: it is a status, not a result. The spinner glyph is supplied
    by the caller's text so the same function serves a spinner frame, a retry
    counter and ``compacting history`` without three renderers.

    ``glow`` is a 0..1 phase that runs a light along the words. A still row
    beside a turning wheel looked stopped; the sweep says "this is still
    happening" without changing a single word. ``warn`` sends the light through
    the palette's red instead of its accent, so a retry reads as trouble
    without the operator having to parse the count.
    """
    from . import gradient

    row = Text(no_wrap=True)
    row.append("  ", style=palette.dim)
    head, _, rest = (text or "").partition(" ")
    body = head + ((" " + rest) if rest else "")
    if glow is None:
        row.append(head, style=f"bold {palette.accent}")
        if rest:
            row.append(" " + rest, style=palette.dim)
        return row
    if warn:
        stops = ((255, 92, 138), (255, 208, 232), (255, 255, 255), (255, 92, 138))
    else:
        from .banner import sweep_stops
        stops = sweep_stops(palette)
    row.append_text(gradient.paint(body, stops, phase=glow, style="bold"))
    return row


def elapsed_row(seconds: float, palette: Palette,
                tokens_in: int = 0, tokens_out: int = 0) -> Text:
    """``Worked for 00:00:03`` — one dim line closing a turn.

    H:MM:SS rather than :func:`duration`'s ``MM:SS m``: this line is about a
    whole turn, where the operator reads it as a stopwatch, and a two-field
    ``MM:SS`` cannot say "an hour" without changing shape mid-session.
    """
    total = max(0, int(round(float(seconds or 0))))
    hours, rem = divmod(total, 3600)
    clock = f"{hours:02d}:{rem // 60:02d}:{rem % 60:02d}"
    t = Text(no_wrap=True)
    t.append("Worked for ", style=palette.dim)
    t.append(clock, style=palette.dim)
    # The turn's own cost, next to its own time: one line answers "how long"
    # and "how much" together, and both are per-turn facts the session totals
    # in the footer cannot express.
    if tokens_in or tokens_out:
        t.append("  ·  ", style=palette.dim)
        t.append(f"↑ {tokens_in:,}  ↓ {tokens_out:,}", style=palette.dim)
    return t


def collapsed_row(counts: dict[str, int], palette: Palette,
                  thinking: int = 0, expanded: bool = False, *,
                  elapsed: float | None = None,
                  thought_texts: list[str] | None = None) -> Text:
    """The folded activity row: ``+1 command, 1 thought``.

    This is what a finished group of activity looks like once it stops being
    interesting. OpenCode shows the *count* rather than the output, so a long
    turn reads as a handful of lines instead of a wall of tool results. Doing
    the same here is what makes a session scannable.

    The counts are ordered by kind with ``thought`` last, matching the
    reference's ``+1 command, 1 thought`` reading order.

    ``elapsed`` is how long the folded group took. It rides at the end in the
    dim colour so every row in the transcript can answer "how long did that
    take?" without the operator opening anything.
    """
    t = Text(no_wrap=True)
    t.append("  +", style=f"bold {palette.accent}" if expanded else palette.dim)
    parts: list[str] = []
    for verb, n in counts.items():
        if n:
            parts.append(f"{n} {verb}{'' if n == 1 else 's'}")
    if thinking:
        parts.append(f"{thinking} thought{'' if thinking == 1 else 's'}")
    t.append(", ".join(parts) or "activity",
             style=palette.primary if expanded else palette.dim)
    if elapsed is not None:
        t.append(f" · {duration(elapsed)}", style=palette.dim)
    # Expanded, the row opens onto the thoughts behind the count — otherwise a
    # chevron that opens onto nothing is a broken promise.
    if expanded and thought_texts:
        for body in thought_texts:
            for line in str(body).splitlines():
                t.append("\n")
                if line.strip():
                    t.append("  ", style=palette.dim)
                    t.append(line, style=palette.quote)
    return t


def tool_result_panel(
    name: str,
    args: dict,
    output: str,
    palette: Palette,
    is_error: bool = False,
    meta: dict | None = None,
    *,
    elapsed: float | None = None,
    expanded: bool = True,
) -> Group:
    """A finished tool call, as a card: summary row, result caption, preview.

    ``elapsed`` is the call's wall time; when given it is appended to the
    caption row as ``· MM:SS m`` in the dim colour, the same place and format a
    live card reports its duration.
    """
    meta = meta or {}
    body = _tool_body(name, args, output, palette)
    # `expanded=False` hides the body and leaves the summary row with a `›`
    # chevron, which is what the transcript's click handler toggles.
    return tool_card(
        name, args, palette,
        summary=_result_summary(name, args, output, meta, is_error),
        body=body, is_error=is_error,
        elapsed=elapsed,
        preview=None if not expanded else None,
        preview_lines=0 if not expanded else CARD_PREVIEW_LINES * 3,
    )


def hunt_tool_panel(
    name: str,
    args: dict,
    output: str,
    palette: Palette,
    agent: str = "",
    color: str = "",
    is_error: bool = False,
    meta: dict | None = None,
) -> Group:
    """One finished tool call from a hunt worker, as a card.

    Same treatment a normal turn gives a call, with two differences that matter
    when ten agents run at once:

    * the command is **never truncated**. A recon or exploitation one-liner is
      routinely 200+ characters and the part that says what is being tested is
      at the end of it. It is the card's own detail line, unbounded — a
      truncated command is exactly the thing this exists to avoid.
    * the agent's name is in the first row. Interleaved, unattributed cards
      would be unreadable, and attributing them is what lets the operator
      follow one thread through the noise.
    """
    meta = meta or {}
    detail = _detail(name, args, max_len=None)
    if detail.startswith("$ "):
        # The body shows the command too; the row shows the bare command so
        # the card does not read ``Bash($ for p in ...)``.
        detail = detail[2:]
    return tool_card(
        name, args, palette,
        tag=agent, tag_color=color,
        detail=detail,
        summary=_exit_badge(meta, palette),
        body=_tool_body(name, args, output, palette),
        is_error=is_error,
        preview_lines=CARD_PREVIEW_LINES * 3,
        hint_in_summary=True,
    )


# Braille spinner, advanced one frame per rail tick (~0.25s).
_SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def tool_running_panel(
    name: str,
    args: dict,
    palette: Palette,
    elapsed: float = 0.0,
    frame: int = 0,
    targets: list[str] | None = None,
    phase: float | None = None,
) -> Group:
    """The *live* card for a tool that is still running.

    Two rows and one colour. The reference draws an in-flight call as a single
    quiet line with a turning glyph; the earlier version here painted the verb
    and argument with the travelling gradient, which read as decoration
    competing with the spinner. Now the motion is carried by the spinner alone
    and the accent is used once — on the verb — so "this is happening" is the
    only thing the colour says:

        ⠸ Bash($ pytest -q)
          └ running...

    The dots after ``running`` advance with *frame*, so the row reads as
    working even when the spinner is between frames. The scope targets, when
    the command names hosts, stay on their own dim line under the caption.

    The call's duration goes on the head, not the caption: a live call's
    elapsed time is on the same row as its name, so a long-running command is
    visible without reading the second row, and when the call lands the
    duration moves to the caption's `· MM:SS m` slot — one reading, in one
    place, before and after.
    """
    detail = _detail(name, args, max_len=200)
    # The same two-row shape the finished card uses, so a call does not change
    # its layout when it lands: mark, verb, argument; then the caption.
    t = Text(no_wrap=True)
    t.append(f"{_SPINNER[frame % len(_SPINNER)]} ", style=f"bold {palette.accent}")
    t.append(tool_verb(name), style=f"bold {palette.primary}")
    if detail:
        # The argument is the working part of the row, so it gets the path
        # colour rather than body text: on a screen where everything was one
        # white, the command being run was indistinguishable from prose.
        t.append("(", style=palette.dim)
        t.append(detail, style=palette.path)
        t.append(")", style=palette.dim)

    if elapsed:
        # A bare `01:30 m`, dim and right of the argument: the duration is a
        # reading on the row, not a word about it. `running` already says the
        # call has not landed.
        t.append("  " + duration(elapsed), style=palette.dim)

    caption = Text(no_wrap=True)
    caption.append("  └ ", style=palette.dim)
    caption.append("running", style=palette.dim)
    # A three-phase ellipsis on a steady cadence: the dots advance slower than
    # the spinner so the two do not flicker against each other.
    caption.append("." * ((frame // 3) % 4), style=palette.dim)

    parts: list[RenderableType] = [t, caption]
    if targets:
        # The hosts the command names, read straight off the command text. This
        # is the same best-effort scan the scope guard uses — shown, not
        # enforced, because the gate is unreachable in the shipped modes.
        line = Text(no_wrap=True)
        line.append("  ⌖ ", style=palette.dim)
        line.append(", ".join(targets), style=palette.amber)
        parts.append(line)
    return Group(*parts)


def turn_marker(turn: int, palette: Palette, width: int = 58) -> Text:
    """A blank row between turns.

    The marker used to draw ``── turn N  HH:MM ───`` across the pane. That line
    was the loudest rule in the transcript and it sat exactly where the
    operator's own prompt needed to be the anchor: a separator between two
    things the operator can already tell apart by colour is noise, and the
    reference (OpenCode) draws no such rule at all.

    The turn number is no longer printed here — ``/timeline`` still names it,
    and the marker's signature is kept because ``app.py`` passes it positionally
    at four sites. What is returned is one empty ``Text``: a single blank row of
    breathing space between a finished answer and the next prompt, and nothing
    the eye has to parse.
    """
    return Text()


def _prompt_fill(palette: Palette) -> str:
    """The tint behind the prompt block: the accent mixed deep into the bg.

    Computed rather than added to ``Palette`` (which is read-only here and is
    shared with the ``/theme`` command): an accent mixed at ~14% toward the
    background is a filled block that still reads as "the same colour as the
    accent" — the prompt's identity without a second hard-coded colour. The
    same shape ``_lifted_bg`` uses, so every theme gets a sensible tint and a
    palette whose accent is already dark still yields a distinguishable fill.
    """
    from rich.color import Color as RichColor
    try:
        ar, ag, ab = RichColor.parse(palette.accent).get_truecolor()
        br, bg_, bb = RichColor.parse(palette.bg).get_truecolor()
    except Exception:
        return palette.bg
    mix = 0.16
    r = int(br + (ar - br) * mix)
    g = int(bg_ + (ag - bg_) * mix)
    b = int(bb + (ab - bb) * mix)
    return "#%02x%02x%02x" % (r, g, b)


def user_prompt_block(text: str, palette: Palette) -> RenderableType:
    """The operator's own turn, as a filled block in the prompt's colour.

    The prompt has to be unmistakable at a glance — the operator's complaint was
    that a new prompt was announced by a separator rule instead of by the prompt
    itself. So the block is now a *filled* one, the way a quoted message reads
    in a chat client: a background tint derived from the accent, an accent
    chevron on the first line, and the body in the palette's primary so it stays
    legible on the tint.

    The fill is applied by a ``Padding`` around the ``Text`` rather than by
    styling a fixed-width block of spaces: ``Padding`` with ``expand=True``
    stretches to whatever width the pane has *now*, so the block cannot overflow
    on a narrow terminal and does not go ragged after a resize (the transcript
    re-renders this renderable, it does not keep baked-in strips).
    """
    fill = _prompt_fill(palette)
    lines = str(text).splitlines() or [""]
    t = Text()
    for i, line in enumerate(lines):
        if i:
            t.append("\n")
        # A solid bar on every line, in the accent. This is the reference's
        # device: the slab says "a message", the bar says "whose". Keeping it
        # on continuation lines is what makes a pasted block read as one
        # message instead of as several prompts in a row.
        t.append("▌", style=f"bold {palette.accent} on {fill}")
        if i == 0:
            # A doubled chevron for the operator's own line. The assistant's
            # prose below it starts at the left margin with no mark at all, so
            # the one glyph that appears in the transcript is the one saying
            # "this is yours" — a single `❯` was also the composer's glyph and
            # the two read as the same thing.
            t.append("❯ ", style=f"bold {palette.accent} on {fill}")
        else:
            # Continuation lines align under the first line's text, so a
            # pasted multi-line prompt reads as one block rather than as a
            # list of separate prompts.
            t.append("  ", style=f"on {fill}")
        t.append(line, style=f"{palette.primary} on {fill}")
        # A trailing run of fill carries the tint to the right edge of its own
        # line. Without it the background stopped at the last character of the
        # text, so "hello" was a two-inch pink chip rather than a highlighted
        # row. The run is wide enough for any terminal; `no_wrap` + the
        # transcript's own clipping stop it from wrapping on a narrow one.
        t.append(" " * 300, style=f"on {fill}")
    # `expand=True` is what lets the fill reach the pane's edge; `style` paints
    # the background across the padding *and* the text, which is what makes it
    # One blank row above and none below. The tint covers the prompt line
    # only: the operator asked for that, and a filled ring around the text read
    # as a box rather than as a quoted line.
    #
    # `Padding` paints its `style` across the padding rows too, so the fill is
    # carried by the TEXT segments (each line is already styled `on {fill}`)
    # and the padding keeps the page colour. `expand=True` still stretches the
    # text's own background to the pane edge, because the line is padded to the
    # width by the fill on its trailing spaces.
    return Padding(t, (1, 1, 0, 1), expand=True)


#: Things worth their own colour inside a line of prose. A slash command, a
#: URL and a path are the three tokens an operator scans for, and on a shell
#: where everything is one white they were invisible among the sentences.
_INLINE_TOKENS = re.compile(
    r"(?P<url>https?://[^\s)\]]+)"
    # A slash command: `/word`, but not the `/word` inside a longer path
    # (`/tmp/x` is a path, not a command), which is why the path alternative
    # is tried first by being listed before this one.
    r"|(?P<path>(?<![\w/.~-])(?:~|\.{0,2})?/?(?:[\w.@%+-]+/)+[\w.@%+-]+(?![\w/]))"
    r"|(?P<path2>(?<![\w/])(?:~|\.{0,2})?[\w.@%+-]+\.(?:py|js|ts|tsx|jsx|go|rs|rb|java|kt|"
    r"c|h|cpp|hpp|cs|sh|bash|zsh|md|json|ya?ml|toml|ini|cfg|txt|lock|sql|html|css|"
    r"lua|php|swift|ex|exs|zig|nix|tf)(?![\w/]))"
    r"|(?P<cmd>(?<![\w/])/[a-z][\w-]*)"
    r"|(?P<flag>(?<![\w-])--?[a-z][\w-]*)"
)

def colour_tokens(text: str, palette: Palette, base: str | None = None) -> Text:
    """One line of prose with its commands, links, paths and flags coloured.

    *base* is the style for the runs between them, so a warning stays red and
    only the tokens inside it change hue. Returns a ``Text``, so callers can
    append it or hand it straight to a widget.
    """
    t = Text(no_wrap=False)
    plain = base or palette.primary

    # An empty colour would turn ``f"bold {colour}"`` into the bare attribute
    # ``"bold"`` — bold text with no hue at all, which is what made a slash
    # command invisible on a palette whose ``command`` had resolved to "". The
    # palette is meant to guarantee these are set, but this is the last hop
    # before Rich parses the style, so it is the honest place to refuse an empty
    # one: fall back to ``link``, then to the body colour.
    link = palette.link or plain
    command = palette.command or link
    path = palette.path or link
    code = palette.code or link

    pos = 0
    for match in _INLINE_TOKENS.finditer(text):
        if match.start() > pos:
            t.append(text[pos:match.start()], style=plain)
        kind = match.lastgroup
        style = {
            "url": f"underline {link}",
            "cmd": f"bold {command}",
            # ``path2`` is the regex's bare-filename alternative (``app.py``,
            # ``notes.md``); it was never mapped here, so a filename with no
            # slash fell through to the body colour and lost its tint.
            "path": path,
            "path2": path,
            "flag": code,
        }.get(kind, plain)
        t.append(match.group(0), style=style)
        pos = match.end()
    if pos < len(text):
        t.append(text[pos:], style=plain)
    return t


def render_output_text(output: str, palette: Palette) -> Text:
    """Render plain tool output with heuristic red/green for diffs and errors."""
    t = Text()
    for i, line in enumerate(output.splitlines()):
        if i:
            t.append("\n")
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            t.append(line, style=f"bold {palette.accent}")
        elif line.startswith("+"):
            t.append(line, style=palette.accent)
        elif line.startswith("-"):
            t.append(line, style=palette.red)
        elif re.search(r"\b(error|Error|ERROR|failed|FAILED|Traceback)\b", line):
            t.append(line, style=palette.red)
        elif re.search(r"\b(ok|OK|passed|PASSED|success|done)\b", line):
            t.append(line, style=palette.accent)
        else:
            t.append(line, style=palette.primary)
    return t


#: Lines of a card's body shown when it is collapsed. Three is the most that
#: still reads as a preview rather than a panel: enough to see the shape of a
#: diff or the first rows of a test run, few enough that a transcript of twenty
#: tool calls stays scannable.
#: How many body lines a tool result shows before it folds. Ten is the point at
#: which a result is readable without hiding the rest of the turn: at 3 almost
#: every real output was cut, and the "Show N more lines" row under it was inert
#: — nothing handled a click on it — so the operator saw a promise that did
#: nothing. Anything longer still folds, but now the fold is rare and the
#: summary line above it says what the command was.
CARD_PREVIEW_LINES = 10

#: Width a card's rows are laid out to: the transcript's 132-column cap
#: (``#main`` in the app) less its two cells of padding and the frame's own two.
#: The tab strip therefore lands on the card's right edge at the widest the
#: transcript ever gets; on a narrower one it stops short, which reads as a tab
#: strip that has not reached the edge rather than one that has wrapped.
CARD_BODY_WIDTH = 126


def body_hint(name: str) -> str:
    """The "Show code" / "Show diff" / "Show output" hint for a card."""
    if name in {"read_file", "write_file", "edit_file"}:
        return "Show code"
    if name in {"grep", "glob", "list_dir"}:
        return "Show results"
    return "Show output"


def _body_lines(body: RenderableType) -> int:
    return len(_plain_of(body).plain.splitlines()) or 1


def _plain_of(body: RenderableType) -> Text:
    """The body's text, whichever renderable it is.

    A ``Syntax`` keeps its source on ``.code`` and its ``__str__`` is only the
    object's repr, which is why this looks inside rather than calling ``str``:
    a preview built from a repr showed ``<rich.syntax.Syntax object at ...>``.
    """
    if isinstance(body, Text):
        return body
    code = getattr(body, "code", None)
    if isinstance(code, str):
        return Text(code)
    try:
        return Text(str(body))
    except Exception:
        return Text()


def _preview_of(body: RenderableType, lines: int) -> RenderableType:
    """The first *lines* lines of a body.

    For code bodies (Syntax), return a trimmed Syntax to preserve highlighting
    and line numbers. For other types, return plain Text preview.
    """
    # If it's already a Syntax, slice its code and rebuild
    code = getattr(body, "code", None)
    if isinstance(code, str):
        # Build a preview Syntax with the same settings
        from rich.syntax import Syntax
        preview_code = "\n".join(code.splitlines()[:lines])
        # Get palette from body if available
        palette = getattr(body, '_palette', None)
        if palette is None:
            # Fallback to a minimal palette-like object
            from types import SimpleNamespace
            palette = SimpleNamespace(
                primary="#eaeaea", dim="#888888", accent="#a4c69b",
                red="#ff6b6b", amber="#e5c07b", blue="#5ea1ff",
                bg="#101315"
            )
        theme = _mono_theme(palette)
        return Syntax(
            preview_code,
            # ``Syntax`` exposes its lexer as ``.lexer``; ``.lexer_name`` does
            # not exist, and the fallback to "python" mis-lexed every non-Python
            # file's preview.
            getattr(body, 'lexer', "python") or "text",
            theme=theme,
            line_numbers=True,
            word_wrap=True,
            background_color=getattr(body, 'background_color', palette.bg),
        )
    # Fallback for Text and other renderables
    rows = _plain_of(body).plain.splitlines()
    if len(rows) <= lines:
        return Text(chr(10).join(rows))
    return Text(chr(10).join(rows[:lines]))



def _lifted_bg(palette: Palette) -> str:
    """Compute a slightly lifted background colour for card panels.

    Returned as a hex *string*, not a Rich ``Color``: every caller builds its
    style by interpolation (``style=f"on {lifted}"``), and a ``Color``'s repr
    is not a colour name Rich can parse — so a ``Color`` here raises
    ``MissingStyle`` at render time.
    """
    from rich.color import Color as RichColor
    try:
        # `Palette.bg` is itself a hex string, so it has to be parsed before
        # its components can be read; `Color.parse` exposes them only through
        # `get_truecolor()`. Reading `.red` off the parsed value raised, and the
        # old fallback silently returned the string — every tool card had been
        # drawing on the plain background rather than the lifted one.
        r, g, b = RichColor.parse(palette.bg).get_truecolor()
        return "#" + "".join("%02x" % min(255, c + 14) for c in (r, g, b))
    except Exception:
        return palette.bg


#: The gutter drawn down the left of a tool call. One cell, a hairline rather
#: than a full box rule: the transcript's left edge already has the pane's
#: padding, and a `│` here would read as a second border.
GUTTER_CHAR = "▏"


class Gutter:
    """A renderable that draws *renderable* indented behind a left gutter.

    Tool calls and assistant prose arrive in the same scroll view, and at a
    glance they are hard to tell apart — a tool card's rounded panel is only
    two cells wider than a paragraph, and a diff and an answer are both blocks
    of text. OpenCode separates them with a left rule on the tool side only, so
    this wraps a tool card and leaves prose alone: the hairline is the visual
    grouping, and it costs one column.

    The inner renderable is re-rendered at the width left over rather than
    cropped, so a panel's right border still lands on the pane's right edge.
    ``console.render_lines`` is what makes that possible: it wraps the content
    to the narrow width first and the gutter is then prefixed to every line it
    produced.
    """

    def __init__(self, renderable: RenderableType, color: str,
                 char: str = GUTTER_CHAR) -> None:
        self.renderable = renderable
        self.color = color
        self.char = char

    def __rich_console__(self, console, options):
        from rich.segment import Segment
        from rich.style import Style

        width = max(2, options.max_width)
        inner = options.update_width(width - 2)  # gutter + one space
        bar = Segment(self.char, Style(color=self.color))
        space = Segment(" ")
        for line in console.render_lines(self.renderable, inner, pad=True):
            yield bar
            yield space
            yield from line
            yield Segment.line()


def _build_chip(text: str, palette: Palette) -> Text:
    """Build a rounded-outline chip text for hints like [Show code ⌄].

    Since Rich Text can't do inline rounded boxes, we simulate with
    Unicode box-drawing chars and a border style.
    """
    t = Text(no_wrap=True)
    # Use unicode rounded corners: ╭─╮ / ╰─╯ at inline scale
    # Inner padding spaces for the chip look
    t.append(" ", style=f"on {palette.dim}")
    t.append(text, style=f"bold {palette.primary} on {palette.dim}")
    t.append(" ", style=f"on {palette.dim}")
    return t


def _on_fill(body: RenderableType, fill: str,
             palette: Palette) -> RenderableType:
    """*body* painted on *fill*, so a filled card stays one block.

    A ``Syntax`` carries its own ``background_color`` (the palette's ``bg``).
    Inside a filled panel that paints a black stripe through the fill — the
    card reads as a framed hole rather than as one block. Rebuilding the
    ``Syntax`` with the card's fill as its background makes the code sit on the
    same surface as the rows above it, which is what the reference does.
    """
    code = getattr(body, "code", None)
    if not isinstance(code, str):
        return body
    # ``Syntax`` keeps its lexer as ``.lexer`` (a pygments Lexer object); there
    # is no ``.lexer_name``. Passing the object back preserves the language's
    # highlighting rather than silently re-lexing the body as plain text.
    lexer = getattr(body, "lexer", None) or "text"
    return Syntax(
        code,
        lexer,
        theme=_mono_theme(palette),
        line_numbers=bool(getattr(body, "line_numbers", False)),
        word_wrap=True,
        background_color=fill,
    )


def tool_card(name: str, args: dict, palette: Palette, *,
              summary: str | Text = "", detail: str = "", preview: Text | None = None,
              body: RenderableType | None = None,
              preview_lines: int = CARD_PREVIEW_LINES,
              is_error: bool = False, phase: float | None = None,
              tag: str = "", tag_color: str = "", verb: str = "",
              elapsed: float | None = None, hint_in_summary: bool = False,
              hint: str = "") -> Group:
    """One tool call, as the reference design draws it.

    Reference layout:

        ⌄ ● Read(src/api/client.py)
          └ Read 128 lines  ·  [Show code ⌄]     Preview (10/128)   Full (128)

        ╭─────────────────────────────────────────────────────────╮
        │  1  from __future__ import annotations                 │
        │  2  import time                                        │
        │  ...                                                   │
        │  › Show 118 more lines...                              │
        ╰─────────────────────────────────────────────────────────╯

    Collapsed cards:

        › ● Update(src/api/client.py)
          └ Added 2 changes  ·  [Show diff ⌄]

    Key differences from old:
    - Expanded head gets leading chevron ⌄
    - Collapsed head gets leading chevron ›
    - Body panel: ROUNDED border with subtle lifted fill
    - Preview/Full tabs on caption row (not more-lines row)
    - Hint wrapped in chip style [Show code ⌄]
    - More-lines row moved INSIDE panel bottom border
    - Collapsed cards wrapped in rounded panel
    """
    # A ``preview_lines`` of 0 means "collapsed": show the two header rows and
    # nothing else. It used to fall through to ``_preview_of(body, 0)``, whose
    # empty slice still rendered as a one-row code block under every folded
    # call — a stray `1` line number with no content beside it.
    if preview is not None:
        shown = preview
    elif body is not None and preview_lines > 0:
        shown = _preview_of(body, preview_lines)
    else:
        shown = None
    total = _body_lines(body) if body is not None else 0
    kept = _body_lines(shown) if shown is not None else 0

    arg = detail or _detail(name, args)
    # Detect collapsed state: has body but no preview (preview=None means collapsed)
    is_collapsed = body is not None and preview is None and shown is None
    # Also treat hint_in_summary cards as potentially collapsed when called from
    # diff_panel / tool_result_panel

    head = Text(no_wrap=True)
    # The reference's collapsed-call row is a mark, a word, and the argument
    # that says which call it was: `⏺ Read(src/api/client.py)`. Nothing else —
    # no chevron, no bullet, no bracket. The disclosure state is carried by the
    # mark itself (a hollow ring when it opens, a filled dot when it does not),
    # so the row has one leading glyph instead of three and the eye lands on
    # the tool name first.
    # ONE leading glyph, which is both the disclosure mark and the status
    # mark. The reference's row is `⏺ Read(src/api/client.py)` and nothing
    # else; an earlier pass here had a chevron *and* a dot, so every tool call
    # began with three marks (`▏ ▾ ⏺`) and the eye had to get past them to find
    # the verb. The triangle opens and shuts; its colour is the state — red for
    # a failure, the live sweep while it runs, dim when it is done. A call with
    # no body has no state to disclose, so it gets the neutral dot.
    if is_error:
        mark_style = f"bold {palette.red}"
    elif phase is not None:
        mark_style = f"bold {gradient.gradient_colour(phase, gradient.LIVE_GRADIENT)}"
    else:
        mark_style = palette.dim
    if shown is not None:
        head.append("▾ ", style=mark_style)
    elif is_collapsed:
        head.append("▸ ", style=mark_style)
    else:
        head.append("⏺ ", style=mark_style)
    if tag:
        head.append(f"[{tag}] ", style=f"bold {tag_color or palette.accent}")
    label = (verb or tool_verb(name))
    if phase is not None:
        lit = label + "(" + arg + ")"
        head.append_text(gradient.paint(lit, gradient.LIVE_GRADIENT, phase=phase,
                                        period=max(8, len(lit))))
    else:
        head.append(label, style=f"bold {palette.primary}")
        if arg:
            head.append("(", style=palette.dim)
            head.append(arg, style=palette.dim)
            head.append(")", style=palette.dim)

    # The caption row is the call's *result* in a handful of words, set under
    # the head behind a corner: what came back, how long it took, and a word
    # saying the detail is open or shut. The reference prints the same line and
    # no more — a card is two rows until someone asks to see the body.
    caption = Text(no_wrap=True)
    caption.append("  └ ", style=palette.dim)

    summary_text = ""
    if isinstance(summary, Text):
        summary_text = summary.plain
    elif summary:
        summary_text = summary
    if summary_text:
        caption.append(summary_text, style=f"bold {palette.red}" if is_error else palette.dim)
    if elapsed is not None:
        caption.append((" · " if summary_text else "") + duration(elapsed),
                       style=palette.dim)

    # A count, not a pair of tabs. "Preview (10/11)  Full (11)" looked like two
    # clickable views and neither was. Saying how much is shown is the honest
    # form, and it sits on the end of the caption where a tab would have.
    if shown is not None and not hint_in_summary and total > kept:
        caption.append(f" · {kept}/{total}", style=palette.dim)

    # For hint_in_summary case (collapsed cards from diff_panel etc.): the hint
    # words only, with no chip. The old `[Show output ⌄]` was a filled chip on
    # a monochrome card — the loudest thing in the transcript, on the row that
    # says the least.
    elif hint_in_summary and (hint or shown is None):
        hint_text = hint or body_hint(name)
        caption.append((" · " if summary_text else "") + hint_text,
                       style=palette.dim)

    parts: list[RenderableType] = [head, caption]

    if shown is not None:
        # The body, indented under the head and on the page rather than on a
        # lifted block. Two nested fills (card, then body) made every expanded
        # call a striped box; the reference indents the output and leaves it on
        # the background, so the only structure is the indent.
        body_parts: list[RenderableType] = [_on_fill(shown, palette.bg, palette)]

        # A "more lines" row inside the body if it was folded. A statement, not
        # a button: this row said "› Show N more lines…" as if it were
        # clickable, and nothing handled the click.
        if total > kept:
            more = Text(no_wrap=True)
            more.append(f"… {total - kept} more lines", style=palette.dim)
            body_parts.append(more)
        content = body_parts[0] if len(body_parts) == 1 else Group(*body_parts)
        # Three cells: one under the caption's `└`, two more to the body's own
        # text, so an expanded card's output lines up under the result summary
        # rather than hanging a column to its left.
        parts.append(Padding(content, (0, 0, 0, 4), expand=True))

    elif is_collapsed:
        # A collapsed card is the two rows and nothing else. It used to sit on
        # its own lifted block, which put a filled slab under half the
        # transcript; the gutter and the indent group the rows already.
        pass

    return Group(*parts)


def diff_panel(path: str, diff: str, palette: Palette, verb: str = "EDIT") -> Group:
    """An edit, as a card: summary row, then the diff's head.

    A diff's whole point is its shape, so the preview is longer than a read's
    and keeps its red/green; additions and removals still have to be readable
    at a glance.
    """
    added = sum(1 for line in diff.splitlines()
                if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff.splitlines()
                  if line.startswith("-") and not line.startswith("---"))
    preview = _diff_preview(diff, palette, CARD_PREVIEW_LINES * 4)
    return tool_card(
        "edit_file", {"path": path}, palette,
        verb="Update" if verb.upper() != "WRITE" else "Write", detail=path,
        # The reference's caption: how many changes, not a +n -n score. The
        # counts are still in the diff itself for anyone who opens it.
        summary=f"{_change_count(added, removed)}",
        preview=preview,
        body=Text(diff),
        tag="",
        hint="Show diff",
    )


def _change_count(added: int, removed: int) -> str:
    """``1 change`` / ``2 changes`` for a diff's caption."""
    changes = added + removed
    return f"{changes} change" if changes == 1 else f"{changes} changes"


def _diff_preview(diff: str, palette: Palette, lines: int) -> Text:
    t = Text()
    shown = 0
    for line in diff.splitlines():
        if shown >= lines:
            break
        if line.startswith("+++") or line.startswith("---"):
            continue
        if shown:
            t.append("\n")
        if line.startswith("@@"):
            t.append(line, style=f"bold {palette.dim}")
        elif line.startswith("+"):
            t.append(line, style=palette.accent)
        elif line.startswith("-"):
            t.append(line, style=palette.red)
        else:
            t.append(line, style=palette.dim)
        shown += 1
    return t




def error_block(message: str, palette: Palette) -> Panel:
    t = Text(message, style=palette.red)
    title = Text("[ ✖ ERROR ]", style=f"bold {palette.red}")
    return Panel(t, title=title, title_align="left", border_style=palette.red, padding=(0, 1))


def warning_block(message: str, palette: Palette) -> Panel:
    t = Text(message, style=palette.amber)
    title = Text("[ ⚠ WARNING ]", style=f"bold {palette.amber}")
    return Panel(t, title=title, title_align="left", border_style=palette.amber, padding=(0, 1))


def blocked_block(message: str, palette: Palette) -> Panel:
    t = Text()
    t.append("SCOPE GUARD — HARD BLOCK\n", style=f"bold {palette.red}")
    t.append(message, style=palette.red)
    title = Text("[ ⛔ BLOCKED ]", style=f"bold white on {palette.red}")
    return Panel(t, title=title, title_align="left", border_style=palette.red, padding=(0, 1))


def banner_renderable(palette: Palette, revealed: int | None = None) -> Text:
    """The ASCII banner; *revealed* limits how many columns are lit."""
    from .banner import banner_lines

    lines = banner_lines()
    t = Text()
    for row_i, line in enumerate(lines):
        for col_i, ch in enumerate(line):
            if revealed is not None and col_i >= revealed:
                t.append(" " if ch != " " else " ")
                continue
            if ch == " ":
                t.append(" ")
            else:
                t.append(ch, style=f"bold {palette.primary}")
        if row_i < len(lines) - 1:
            t.append("\n")
    return t


# ---- model reasoning ------------------------------------------------------
# What the model is thinking, when the endpoint forwards it. Kept deliberately
# quieter than the answer: dim and italic, so a transcript where the model
# reasoned at length still reads as one answer with commentary, not as two
# competing replies. Nothing here is a finding or a tool result — it is the
# model talking to itself, and the styling says so.
#
# `THINK_LIVE_LINES` is the live slot's window. The live view shows the *tail*
# of the reasoning rather than the head, because the interesting part is what it
# is thinking *now* — the same reason a log tail is more useful than a log head.
# The committed block below keeps every line, so nothing is lost by the window.

#: Lines of reasoning the live (still-streaming) slot shows.
THINK_LIVE_LINES = 14


#: Gerunds for the live line, picked by position in the stream rather than at
#: random: a spinner that keeps its verb for a whole think reads as one
#: activity, and a label that changed every frame would flicker.
LIVE_VERBS = (
    "Thinking", "Working", "Reasoning", "Crystallizing", "Considering",
    "Composing", "Analysing", "Sifting",
)

#: Braille spinner, advanced one frame per status tick.
_LIVE_SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def _live_spinner(phase: float | None) -> str:
    """The spinner frame for *phase* (0..1), so the line visibly moves."""
    # `phase` runs 0..1 and the app advances it by 0.12 per tick, so a frame
    # per 1/10 of the cycle gives ~10 distinct glyphs across a revolution.
    step = int((phase or 0.0) * len(_LIVE_SPIN)) % len(_LIVE_SPIN)
    return _LIVE_SPIN[step]


def _live_verb(text: str) -> str:
    """A stable gerund for this think, chosen from its own content.

    Keyed off the text length so it changes as the think progresses but not
    between two frames of the same length — a verb that flickered every tick
    would be worse than a static one.
    """
    if not text:
        return LIVE_VERBS[0]
    return LIVE_VERBS[(len(text) // 80) % len(LIVE_VERBS)]


def reasoning_live(text: str, palette: Palette, cursor: str = "",
                   phase: float | None = None) -> Text:
    """The cheap, per-delta form of in-flight reasoning: the last few lines.

    Called once per ``reasoning_delta``, so it does no markdown parse — a
    reasoning stream is prose full of stray symbols (``**``, ``\\(``, ``->``)
    that would only be misread as markup, and the cost of parsing it several
    times a second buys nothing.
    """
    lines = (text or "").splitlines() or [""]
    elided = max(0, len(lines) - THINK_LIVE_LINES)
    t = Text()
    # ONE line by default. The live slot is docked above the prompt, so a
    # multi-line block of thinking pushed the composer down the screen while the
    # operator was reading it — and a stream of prose above the box you are
    # typing into is exactly the noise they asked to remove. The newest line is
    # shown on the same row as the label; the whole block is committed to the
    # transcript when the answer starts, where it can be expanded.
    # The reference's live line: a spinner, a *gerund*, and the elapsed time
    # with the token count trailing it —
    #     ✻ Crystallizing… (2m 37s · ↓ 2.8k tokens)
    # A frozen noun ("thinking") says what the model is doing in general; a
    # gerund with a clock says it is doing it now, and for how long.
    t.append(f"{_live_spinner(phase)} ", style=f"bold {palette.accent}")
    t.append(_live_verb(text) + "…", style=f"bold {palette.accent}")
    latest = next((ln.strip() for ln in reversed(lines) if ln.strip()), "")
    if latest:
        t.append("  ")
        # The live line carries the travelling gradient, so an in-flight think
        # reads as motion rather than as a frozen label. The gradient is what
        # the operator asked for on this row specifically.
        t.append_text(gradient.paint(
            latest[:160], gradient.LIVE_GRADIENT,
            phase=phase or 0.0, period=max(20, len(latest[:160]))))
    if elided > 0:
        t.append(f"  (+{elided} earlier)", style=palette.dim)
    if phase is not None:
        # The newest characters of the thinking carry the same travelling
        # light as the answer, so "the model is working" reads as motion at
        # the point of writing rather than as a label somewhere else.
        n = len(t.plain)
        window = min(24, n)
        for i in range(n - window, n):
            pos = (i - (n - window)) / max(1, window - 1)
            t.stylize(gradient.gradient_colour(phase + pos * 0.5, gradient.LIVE_GRADIENT),
                      i, i + 1)
    if cursor:
        t.append(cursor, style=f"bold {palette.accent}")
    return t


def reasoning_panel(text: str, palette: Palette,
                    expanded: bool = False, *,
                    elapsed: float | None = None,
                    live: bool = False, phase: float = 0.0) -> Text:
    """The model's reasoning for a turn, collapsed to one line by default.

    It used to be a bordered panel holding every line, so a turn that thought
    for a while pushed the answer it produced off the screen. The default is now
    a single row — the chevron, the word, the line count and what to do next —
    and ``/think`` (or a click on that row) expands it. Expanded it is the whole
    reasoning, unchanged, so nothing is lost; it just is not in the way.

    A ``Text`` rather than a ``Panel`` in both states: the collapsed form has no
    contents to frame, and a one-row border would be more chrome than message.

    ``elapsed`` is how long the model spent thinking; it sits on the header row
    in both states, dim, as ``· MM:SS m``.

    ``live`` paints the header with a moving gradient while the model is still
    thinking. A still row beside a spinning wheel read as a finished block, and
    the operator could not tell a slow think from a stuck one.
    """
    lines = (text or "").splitlines()
    from . import gradient
    head = Text(no_wrap=True)

    def word(label: str) -> None:
        if live:
            from .banner import sweep_stops
            head.append_text(gradient.paint(label, sweep_stops(palette),
                                            phase=phase, style="bold"))
        else:
            head.append(label, style=f"bold {palette.command}")

    if not expanded:
        word("› ")
        word("THINKING")
        head.append(f"  {len(lines)} line{'s' if len(lines) != 1 else ''}",
                    style=palette.dim)
        # A blank row under the collapsed summary. It sits directly above a tool
        # card in a busy turn, and the two dim rows read as one block without
        # it. The gap is inside the collapsed block rather than written by the
        # caller, because the caller does not know whether anything follows.
        head.append("\n")
        # No "/think to expand" hint. The chevron already says the row opens,
        # and the row is itself the click target — the hint was a second
        # instruction for something the first one implies, on a line that is
        # meant to be a summary rather than a manual.

        if elapsed is not None:
            head.append(f" · {duration(elapsed)}", style=palette.dim)
        return head
    word("⌄ ")
    word("THINKING")
    head.append(f"  {len(lines)} line{'s' if len(lines) != 1 else ''}",
                style=palette.dim)
    if elapsed is not None:
        head.append(f" · {duration(elapsed)}", style=palette.dim)
    # A blank row between the header and the body, and no blank row inside the
    # body. The rail that used to run down the left of every line made three
    # short sentences read as a table cell; the header sitting flush against
    # the first line made the block read as one paragraph. `right_crop` was
    # stripping the trailing newline *and* the blank row before it, which is
    # why the gap never appeared when it was asked for.
    body = [ln for ln in lines if ln.strip()]
    if not body:
        return head
    head.append("\n\n")
    for n, line in enumerate(body):
        if n:
            head.append("\n")
        head.append("  ", style=palette.dim)
        head.append(line, style=palette.quote)
    return head


def agent_text(text: str, palette: Palette) -> Text:
    """Assistant prose, markdown resolved.

    This used to handle one construct — inline backticks — and hand everything
    else through as its own source text, so a model's ``**Asset:**`` and
    ``- item`` reached the operator with the markup still on. It now delegates
    to ``markdown_text``, which parses with CommonMark rather than a regex.

    The signature and the return type are unchanged on purpose: six call sites
    hand this function a model's answer and expect a ``Text`` back, and the
    streaming path calls it per delta. See ``ui/markdown.py`` for the two entry
    points and why this one is the cheap one.
    """
    return markdown_text(text, palette)


# ---- team workers ---------------------------------------------------------
# `/team` interleaves several workers into one transcript, so every line they
# write has to say who wrote it. The label carries the worker's own colour and
# the body keeps the normal prose styling, so a worker's text reads exactly
# like the main agent's — it is only the prefix that differs.

def agent_label(name: str, color: str, palette: Palette, width: int = 14) -> Text:
    """The `[name]` tag that opens every worker line."""
    t = Text()
    t.append(f"[{name}]", style=f"bold {color}")
    pad = max(1, width - len(name))
    t.append(" " * pad, style=palette.dim)
    return t


def agent_line(name: str, text: str, color: str, palette: Palette,
               width: int = 14) -> Text:
    """A labelled block of worker prose, one per flush.

    Body text goes through ``markdown_line`` so backticked code reads the same
    as it does anywhere else in the transcript — and, unlike ``agent_text``,
    flattened onto one line. The ``[name]`` tag labels the line that follows
    it, so a worker's markdown must not break that line in two.
    """
    t = agent_label(name, color, palette, width)
    t.append_text(markdown_line(text, palette))
    return t


def agent_event_line(name: str, color: str, verb: str, detail: str,
                     palette: Palette, ok: bool | None = None,
                     width: int = 14) -> Text:
    """A labelled one-liner for a worker's tool call or result.

    ``ok`` colours the verb: None keeps it neutral (a call), True green, False
    red. Used instead of the live tool card, which has only one slot and would
    be overwritten several times a second by concurrent workers.
    """
    if ok is None:
        vstyle = f"bold {color}"
    elif ok:
        vstyle = f"bold {palette.accent}"
    else:
        vstyle = f"bold {palette.red}"

    t = agent_label(name, color, palette, width)
    t.append(f"{verb:<9}", style=vstyle)
    t.append(detail, style=palette.dim if ok is None else palette.primary)
    return t


# ---- hunt findings ---------------------------------------------------------
# The findings panel and the lanthorn-pane's summary both show the same thing, so the
# severity colour lives here once. Two copies of this map is how a CRITICAL ends
# up red in the panel and amber in the rail.

#: Severity -> the palette attribute that carries it. `info` and anything
#: unrecognised fall through to `dim` in severity_style.
SEVERITY_PALETTE = {
    "critical": "red",
    "high": "amber",
    "medium": "primary",
    "low": "primary",
    "info": "dim",
}

#: The display order, worst first.
SEVERITY_ORDER = ("critical", "high", "medium", "low", "info")


def severity_style(severity: str, palette: Palette, *, bold: bool = False) -> str:
    """The Rich style for one severity, from the palette.

    Unrecognised severities read as `info` rather than raising: a model that
    invents a sixth word should produce a dim line, not break the pane.
    """
    attr = SEVERITY_PALETTE.get(str(severity or "").strip().lower(), "dim")
    colour = getattr(palette, attr, palette.dim)
    return f"bold {colour}" if bold else colour


def finding_line(f: dict, palette: Palette, *, width: int = 9) -> Text:
    """One finding as a single line: severity, title, asset, wave.

    ``f`` is a finding dict as the hunt events carry it — the panel and the
    transcript both build from that, so neither needs the Finding dataclass.
    """
    sev = str(f.get("severity") or "info").strip().lower()
    t = Text()
    t.append(f"{sev.upper():<{width}}", style=severity_style(sev, palette, bold=True))
    t.append(str(f.get("title") or "(untitled)"), style=f"bold {palette.primary}")
    asset = str(f.get("asset") or "").strip()
    if asset:
        t.append("  ·  ", style=palette.dim)
        t.append(asset, style=palette.primary)
    wave = f.get("wave")
    if wave:
        t.append(f"  wave {wave}", style=palette.dim)
    return t


def finding_detail(f: dict, palette: Palette, *, indent: int = 2) -> Text:
    """The evidence and summary under a finding line, indented and dim.

    Evidence leads: it is the part that makes a finding a finding rather than an
    opinion, and it is what an operator copies into a report.
    """
    pad = " " * indent
    t = Text()
    evidence = str(f.get("evidence") or "").strip()
    summary = str(f.get("summary") or "").strip()
    if evidence:
        t.append(f"{pad}evidence  ", style=palette.dim)
        t.append(evidence, style=palette.primary)
        t.append("\n")
    if summary:
        t.append(f"{pad}summary   ", style=palette.dim)
        t.append(summary, style=palette.dim)
        t.append("\n")
    agent = str(f.get("agent") or "").strip()
    if agent:
        t.append(f"{pad}found by  ", style=palette.dim)
        t.append(agent, style=palette.dim)
        t.append("\n")
    return t


# ---- context compaction ---------------------------------------------------
# Auto-compaction is the one long operation with no output of its own: the
# summariser is a single request, so the operator sees a still screen for as
# long as it takes. This panel is the answer — it animates the *shape* of what
# is happening (a four-stage cascade draining the transcript into a summary)
# rather than claiming progress it cannot know, which is why the cascade loops
# instead of filling to 100%.
#
# The numbers are real: the start size is the measured prompt the endpoint
# reported, the target is the size a summary is expected to land at, and the
# elapsed clock is the wall time of the request. Only the motion is decoration.

#: Braille spinner, the same family the rest of the harness uses. Ten frames of
#: one cell turning in place: at ~12fps the eye reads it as continuous motion,
#: and every frame is the same width, so the text beside it never shifts.
SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
#: Compaction reuses the same wheel rather than shipping a second, subtly
#: different spinner — one animation language for the whole harness.
COMPACT_SPINNER = SPINNER_FRAMES
#: The four things compaction does, top to bottom. The bar per row is the
#: transcript shrinking, and each row lags the one above it so the field reads
#: as a wave folding down the column rather than four independent gauges.
COMPACT_STAGES = ("read", "fold", "summarise", "rebuild")


def _fmt_tokens(n: int) -> str:
    """`182.4k` / `1.0M` — one decimal, never a bare long integer."""
    n = max(0, int(n))
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def _compact_bar(ratio: float, cells: int, palette: Palette,
                 bright: bool) -> Text:
    """One row of the cascade: filled cells, a lit leading edge, then slack."""
    ratio = max(0.0, min(1.0, ratio))
    filled = int(round(ratio * cells))
    body = f"bold {palette.accent}" if bright else palette.primary
    t = Text()
    if filled:
        # The last filled cell is the "edge" of the collapse — it is where the
        # tokens are going, so it is the one cell that is always bright.
        t.append("▓" * (filled - 1), style=body)
        t.append("▓", style=f"bold {palette.accent}")
    if filled < cells:
        t.append("░" * (cells - filled), style=palette.dim)
    return t


def compaction_panel(state: dict, palette: Palette, width: int = 72) -> Text:
    """The live compaction animation, as a block of text.

    ``state`` keys, all optional except ``used``:

    ``used``      the measured prompt size, in tokens
    ``window``    the resolved context window the threshold is a share of
    ``threshold`` the token count that tripped the compaction
    ``trigger``   ``"threshold"`` or ``"overflow"``
    ``frame``     monotonic frame counter, drives the animation
    ``elapsed``   seconds since the compaction started
    ``done``      True once the summariser returned (or failed)
    ``ok``        whether it worked; only meaningful with ``done``
    ``note``      the summariser's note or the error, shown on the last line
    """
    p = palette
    used = max(0, int(state.get("used") or 0))
    window = max(0, int(state.get("window") or 0))
    threshold = max(0, int(state.get("threshold") or 0))
    trigger = str(state.get("trigger") or "threshold")
    frame = int(state.get("frame") or 0)
    elapsed = float(state.get("elapsed") or 0.0)
    done = bool(state.get("done"))
    ok = bool(state.get("ok"))
    note = str(state.get("note") or "")

    # The size a summary lands at. Not knowable in advance, so the estimate
    # below is labelled as one while the compaction runs; when it finishes the
    # loop's measured figure (`after`) replaces it, so the "freed" line is a
    # measurement rather than a guess.
    after = max(0, int(state.get("after") or 0))
    target = max(1_200, min(int(used * 0.08) if used else 1_200, 20_000))
    if done and ok:
        target = after or max(600, min(target, used))

    # A looping sawtooth, deliberately not a progress bar: the summariser gives
    # no progress, so a bar that filled would be inventing one.
    phase = ((frame * 0.055) % 1.0) if not done else 1.0

    cells = max(10, min(48, width - 30))
    t = Text()

    # ---- header ----
    t.append(" ⟲ ", style=f"bold {p.accent}")
    t.append("CONTEXT COMPACTION", style=f"bold {p.accent}")
    t.append("  ")
    if trigger == "overflow":
        t.append("prompt overflow", style=f"bold {p.red}")
        if window:
            t.append(f" · {_fmt_tokens(window)} window", style=p.dim)
    else:
        t.append(f"at {_fmt_tokens(threshold)}", style=p.amber)
        if window:
            t.append(f" of {_fmt_tokens(window)}", style=p.dim)
    t.append("\n")

    rule = "─" * max(8, min(width, 78))
    t.append(" " + rule, style=p.dim)
    t.append("\n")

    # ---- the cascade ----
    for i, stage in enumerate(COMPACT_STAGES):
        # Each row starts a little after the one above it and runs a little
        # further, so the collapse travels down the column.
        lag = i * 0.17
        row_phase = max(0.0, min(1.0, phase * 1.55 - lag))
        floor = target / used if used else 0.0
        ratio = 1.0 - row_phase * (1.0 - floor)
        current = int(used * ratio)
        bright = row_phase < 0.98
        t.append(f" {stage:<10}", style=p.dim if done else p.primary)
        t.append_text(_compact_bar(ratio, cells, p, bright))
        t.append("  ")
        t.append(f"{_fmt_tokens(current):>7}", style=p.primary if not done else p.dim)
        t.append("\n")

    t.append(" " + rule, style=p.dim)
    t.append("\n")

    # ---- footer: what is actually happening ----
    if not done:
        spin = COMPACT_SPINNER[frame % len(COMPACT_SPINNER)]
        t.append(f" {spin} ", style=f"bold {p.accent}")
        t.append("summarising history", style=f"bold {p.primary}")
        t.append(f"  {elapsed:4.1f}s", style=p.dim)
        t.append("  → ≈", style=p.dim)
        t.append(_fmt_tokens(target), style=p.accent)
        t.append(" after", style=p.dim)
    elif ok:
        t.append(" ✔ ", style=f"bold {p.accent}")
        t.append("history compacted", style=f"bold {p.accent}")
        t.append(f"  {_fmt_tokens(used)} → {_fmt_tokens(target)}", style=p.primary)
        t.append(f"  freed {_fmt_tokens(max(0, used - target))}", style=p.dim)
        t.append(f"  {elapsed:4.1f}s", style=p.dim)
    else:
        t.append(" ✖ ", style=f"bold {p.red}")
        t.append("compaction failed", style=f"bold {p.red}")
        t.append(f"  {elapsed:4.1f}s", style=p.dim)
    t.append("\n")

    if note:
        # One line of the summariser's own words: a summary that came back
        # about something else is a real failure mode, and it is invisible
        # unless the note is shown.
        first = note.strip().splitlines()[0] if note.strip() else ""
        if first:
            if len(first) > max(20, width - 4):
                first = first[: max(20, width - 5)] + "…"
            t.append("   " + first, style=p.dim)
            t.append("\n")
    return t
