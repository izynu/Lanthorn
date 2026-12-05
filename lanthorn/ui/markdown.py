"""Assistant markdown, rendered as the thing it describes.

A model answers in markdown whether or not anything asked it to: `#` for a
heading, `**` for emphasis, a dash and a space for a bullet, a fenced block for
code, a pipe grid for a table. ``agent_text`` handled exactly one of those —
inline backticks — so everything else reached the transcript as its own source
text. A finding read ``**Asset:**`` where the operator wanted **Asset**, and a
list read ``- item`` down a column of dashes.

This module renders the markdown instead of showing it. The parse is
``markdown-it-py``'s, not a regex of ours, and that is the load-bearing choice:

* A regex that pairs ``**`` sees the asterisks in ``26*26**5*100`` — mask
  syntax, and the sort of thing a pentest answer is full of — and eats them.
  CommonMark resolves emphasis by flanking rules and leaves them alone.
* The same applies to ``**/*.py``: a glob inside backticks must stay a glob,
  and only a parser that knows about code spans can promise that.

``markdown-it-py`` is not a new *install*: rich and textual both require it, so
it is already in every environment that can run Lanthorn. It is nonetheless
listed in ``requirements.txt`` now, because Lanthorn imports it directly and a
transitive dependency it does not declare is one an upstream release can take
away without anything here noticing until import time.

Why not ``rich.markdown.Markdown`` itself: it is a ``__rich_console__``
renderable that only exists while it is being printed. The transcript keeps its
renderables and re-renders them on every resize (``RainRichLog._blocks``), and
the live streaming line needs the text form of a half-arrived answer to hand to
``Static.update``. So this module returns ``rich.text.Text`` — which is what
``agent_text`` always returned, and what ``write_block``, ``set_stream`` and
``agent_line`` already accept.

Two entry points, because the streaming path cannot afford the other one:

``markdown_text(text, palette)``
    A flat ``Text``. Called once per ``text_delta``, so it is the cheap path:
    parse and build, no layout. At 1.4 KB that is ~2 ms, against ~0.08 ms for
    the regex it replaces — the price of reading markdown, and the reason this
    is only wired to the assistant's own prose and not to every line a hunt
    worker emits.

``markdown_renderable(text, palette)``
    The same parse, but fenced code comes back as a ``Syntax`` (highlighted
    with the same theme tool output uses, so code in an answer and code in a
    tool panel read alike) and tables as a real ``rich.table.Table``. A
    ``Group`` when the answer has more than one block. Called once per turn,
    when the answer is finished and handed to the transcript.

A table is a ``Table`` rather than an aligned ``Text`` for one reason: Rich
cannot wrap a ``Text`` cell to the terminal width, so a table with a long cell
would push the transcript sideways on a narrow terminal. ``Table`` wraps.
"""

from __future__ import annotations

import re

from markdown_it import MarkdownIt
from rich.console import Group, RenderableType
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Span, Text

from ..theme import Palette

#: ``commonmark`` for the spec, plus the two extensions a model actually uses.
#: ``table`` is a GitHub extension rather than CommonMark proper, and answers
#: are full of them; ``strikethrough`` costs nothing and a model that writes
#: ``~~retired~~`` means it.
_PARSER = MarkdownIt("commonmark").enable("table").enable("strikethrough")

#: A fence's info string, first word only: ```python title="x" is python.
_INFO_RE = re.compile(r"^\s*([\w+.#-]*)")

#: Rules under a heading. A fixed run rather than the heading's own length:
#: a heading is short and the rule is a separator, not an underline, so it
#: should read the same under every heading on the page.
_RULE_WIDTH = 44


# ---------------------------------------------------------------------------
# Inline: emphasis, code, links
# ---------------------------------------------------------------------------
def _inline(children, palette: Palette, *, base: str = "") -> Text:
    """The token stream of one inline run, as styled text.

    Colour and attributes are tracked separately. A *frame* is opened for each
    piece of markup and carries the one attribute it turns on plus the colour
    its text should take, if it has one of its own. A run resolves its colour
    from the innermost frame that names one, and the attributes are laid over
    the finished text as spans at the end. That separation is what lets
    ``**bold with a [link](x) and a `code` span**`` read as a bold-coloured
    sentence whose link stays link-blue and whose code stays code-green — the
    token's own colour wins, and only the bold is inherited.
    """
    t = Text()
    #: Open markup frames, outermost first: ``{"attr", "colour", "start"}``.
    frames: list[dict] = []
    #: ``(start, end, attribute)`` for every closed frame, applied at the end.
    #: Applying attributes *after* the colours is deliberate: an attribute
    #: span carries no colour, so it composes over a colour span instead of
    #: replacing it. A whole-run ``bold <colour>`` span would repaint the link
    #: and code inside it and undo the very distinction this exists to keep.
    attr_spans: list[tuple[int, int, str]] = []
    #: Hrefs of the links currently open, innermost last. The href lives on
    #: ``link_open`` and the closing token carries nothing, so it has to be
    #: held from the open until the close to be emitted after the label.
    hrefs: list[str] = []

    def colour() -> str:
        """The colour of the run at this depth: innermost frame that has one."""
        for frame in reversed(frames):
            if frame["colour"]:
                return frame["colour"]
        return base or palette.primary

    def close_frame() -> None:
        if not frames:
            return
        frame = frames.pop()
        if frame["attr"] and frame["start"] < len(t):
            attr_spans.append((frame["start"], len(t), frame["attr"]))

    for tok in children or []:
        kind = tok.type
        if kind == "text":
            # The run's own colour is the frame's, and its commands, URLs and
            # paths still take their tokens' colours over it — so a URL inside
            # bold prose stays a link and bold prose itself is not one white.
            t.append_text(_colour_inline(tok.content, palette, base=colour()))
        elif kind == "code_inline":
            # Its own style, and deliberately not the inherited colour: a code
            # span inside bold should still read as a code span, and only pick
            # up the bold attribute, which the span over the run adds.
            t.append(tok.content, style=palette.code)
        elif kind in ("strong_open", "em_open", "s_open"):
            frames.append({
                "attr": {"strong_open": "bold", "em_open": "italic",
                         "s_open": "strike"}[kind],
                "colour": _strong_colour(palette) if kind == "strong_open" else "",
                "start": len(t),
            })
        elif kind in ("strong_close", "em_close", "s_close"):
            close_frame()
        elif kind == "link_open":
            # A link gets its own colour, not the accent: the accent is already
            # carrying emphasis and the prompt, and a wall of one colour is
            # exactly what the operator complained about.
            frames.append({"attr": "underline", "colour": palette.link,
                           "start": len(t)})
            hrefs.append(dict(tok.attrs or {}).get("href", ""))
        elif kind == "link_close":
            close_frame()
            # The href is the reason a link is worth having in a pentest
            # report, and it is invisible once the label is all that shows.
            # Read from the *open* — ``link_close`` carries no attrs at all,
            # which is how the first draft of this dropped every target.
            # Any attribute still open around the link (bold, say) reaches the
            # target through that frame's span, which closes after this run.
            href = hrefs.pop() if hrefs else ""
            if href:
                t.append(f" <{href}>", style=palette.link)
        elif kind == "softbreak":
            t.append(" ", style=colour())
        elif kind == "hardbreak":
            t.append("\n", style=colour())
        elif kind == "image":
            # No image protocol here; name it so the operator knows one was
            # there rather than silently dropping it.
            src = dict(tok.attrs or {}).get("src", "")
            alt = "".join(c.content for c in (tok.children or []))
            t.append(f"[image: {alt or src}]", style=palette.dim)
        elif kind == "html_inline":
            t.append(tok.content, style=palette.dim)
    for start, end, attr in attr_spans:
        _merge_attr(t, start, end, attr)
    return t


def _merge_attr(t: Text, start: int, end: int, attr: str) -> None:
    """Lay *attr* over ``t`` between *start* and *end*, merging with colour.

    The attribute is folded into the spans already there rather than added as
    a second, overlapping one: ``bold`` over a link becomes one
    ``bold underline #7aa2f7`` span. Both forms paint the same, but one span
    that carries the colour *and* the weight is what a reader of the finished
    ``Text`` — a test among them — can assert on, and it is what makes
    "a link inside bold keeps its colour" checkable rather than implied.
    """
    merged: list[Span] = []
    covered: list[tuple[int, int]] = []
    for span in t.spans:
        lo, hi = max(span.start, start), min(span.end, end)
        if lo >= hi:
            merged.append(span)
            continue
        style = _stack_style(attr, str(span.style))
        if span.start < lo:
            merged.append(Span(span.start, lo, span.style))
        merged.append(Span(lo, hi, style))
        if hi < span.end:
            merged.append(Span(hi, span.end, span.style))
        covered.append((lo, hi))
    # Ranges inside the attribute's run that no span already covers still need
    # the attribute, or a bold run over unstyled prose would lose its weight.
    gaps = [(start, end)]
    for lo, hi in sorted(covered):
        nxt: list[tuple[int, int]] = []
        for a, b in gaps:
            if hi <= a or lo >= b:
                nxt.append((a, b))
                continue
            if a < lo:
                nxt.append((a, lo))
            if hi < b:
                nxt.append((hi, b))
        gaps = nxt
    for a, b in gaps:
        if a < b:
            merged.append(Span(a, b, attr))
    t.spans[:] = sorted(merged, key=lambda s: (s.start, s.end))


def _stack_style(attr: str, style: str) -> str:
    """*style* with *attr* added, and not added twice.

    ``f"{attr} {style}"`` was enough until ``link_open`` and ``strong_open``
    both claimed ``underline``/``bold``; a run under both then read
    ``bold underline underline #7aa2f7``. Parsing still gave the right colour,
    but a duplicated word in a span is a defect the first reader will trip on.
    """
    words = style.split()
    if attr in words:
        return style
    return f"{attr} {style}" if style else attr


def _strong_colour(palette: Palette) -> str:
    """The colour bold prose itself takes.

    ``accent`` where it is a colour of its own; on a palette where accent *is*
    the body colour (``plain``, the default) that would leave bold text the
    same white as the prose around it, so it falls back to the path tone —
    the same reasoning ``Palette.__post_init__`` uses to stop `/command` from
    disappearing into `plain`'s prose.
    """
    if palette.accent.lower() != palette.primary.lower():
        return palette.accent
    return palette.path



# ---------------------------------------------------------------------------
# Blocks
# ---------------------------------------------------------------------------
def _colour_inline(text: str, palette: Palette, *, base: str | None = None) -> "Text":
    """One run of prose with its commands, links and paths tinted.

    *base* is the colour of the prose between the tokens, so a link or a path
    inside a bold run keeps its own hue and the rest of the run keeps bold's.
    Imported lazily from ``renderers`` to avoid a cycle: renderers already asks
    markdown for the block renderer, so the dependency only ever runs one way.
    """
    from .renderers import colour_tokens

    return colour_tokens(text, palette, base=base)


def _heading(level: int, body: Text, palette: Palette) -> Text:
    """A heading, sized and coloured by level.

    Three distinct colours rather than one accent for the lot: a page of h1,
    h2 and h3 all in the same hue gave the operator no way to tell the
    outline's depth at a glance. Each is a palette field, never a hex, and each
    level skips a colour a shallower one already took, so the three stay three
    colours on every theme.
    """
    t = Text()
    # The body arrives already coloured by ``_inline`` with this heading's hue
    # as its base, so a link or code span inside the heading kept its own
    # colour on the way in. Uppercasing sets ``.plain`` and leaves the spans
    # where they are; ``str(body).upper()`` as one run would have thrown them
    # away, which is why a link in a heading used to lose its colour.
    title = body.copy()
    if level == 1:
        title.plain = title.plain.upper()
    # Bold is an attribute laid over the finished colours, so a link or code
    # span inside the heading keeps its hue and only gains the weight.
    title.stylize("bold", 0, len(title.plain))

    if level == 1:
        t.append_text(title)
        t.append("\n")
        t.append("─" * _RULE_WIDTH, style=palette.dim)
    elif level == 2:
        t.append_text(title)
        t.append("\n")
        t.append("─" * _RULE_WIDTH, style=palette.dim)
    else:
        # h3 and deeper are structure inside a section, not a new section —
        # a marker keeps them findable without competing with the h1/h2 rule.
        t.append("#" * level + " ", style=palette.dim)
        t.append_text(title)
    return t


def _heading_colour(level: int, palette: Palette) -> str:
    """The body colour for a heading *level*, distinct per level.

    Chosen from fields the ``Palette`` already carries and each level skips a
    colour a shallower level already took, so h1/h2/h3 are always three
    different colours on every theme — not three names for two, which is what
    happened where a theme sets accent to the link blue.

    On the default ``plain`` palette accent *is* the body colour, so an
    accent-coloured h1 was the same white as the prose around it — the very
    complaint this answers. There the first slot falls through to amber, which
    keeps h1 warm.

    ``link`` is tried late, after the path and amber tones: a heading in the
    link blue would swallow any link inside it, and a heading is the one place
    a link must still read as a link.
    """
    first = palette.accent
    if first.lower() == palette.primary.lower():
        first = palette.amber
    candidates = [first, palette.path, palette.amber,
                  palette.command or palette.link, palette.link, palette.quote]
    chosen: list[str] = []
    for candidate in candidates:
        low = candidate.lower()
        if low not in (c.lower() for c in chosen):
            chosen.append(candidate)
    # A palette with fewer distinct fields than the level asked for reuses its
    # deepest one rather than failing; every shipped palette has at least three.
    return chosen[min(level, len(chosen)) - 1]


def _quote(body: Text, palette: Palette) -> Text:
    """A blockquote: a bar down the left, the same bar the transcript uses."""
    t = Text()
    for n, line in enumerate(body.split("\n")):
        if n:
            t.append("\n")
        t.append("▌ ", style=palette.dim)
        t.append_text(line)
    return t


def _mono_theme(palette: Palette):
    """The syntax theme ``renderers.hacker_syntax`` uses, for fenced code.

    Duplicated deliberately rather than imported: ``renderers`` imports this
    module, so importing back would be a cycle. The two must stay in step —
    a fenced block in an answer and a tool's output should read the same.
    """
    from pygments.style import Style as PygStyle
    from pygments.token import (
        Comment, Error, Generic, Keyword, Name, Number, Operator, String, Token,
    )

    p, dim, accent, red, amber = (
        palette.primary, palette.dim, palette.accent, palette.red, palette.amber,
    )

    class Mono(PygStyle):
        background_color = palette.bg
        styles = {
            Token: p,
            Comment: dim,
            Keyword: f"bold {accent}",
            Operator: p,
            Name: p,
            Name.Builtin: accent,
            Name.Function: f"bold {p}",
            Name.Class: f"bold {accent}",
            String: amber,
            Number: accent,
            Generic: p,
            Generic.Deleted: red,
            Generic.Inserted: accent,
            Error: red,
        }

    return Mono


def _code_block(code: str, info: str, palette: Palette, *, rich: bool):
    """A fenced block: highlighted as code, or flattened to plain text."""
    lang = (_INFO_RE.match(info or "").group(1) or "text")
    code = code.rstrip("\n")
    if rich:
        # Syntax, not a Panel: the answer is prose, and boxing every snippet
        # would bury it. Same highlight theme as a tool panel either way.
        return Syntax(code, lang, theme=_mono_theme(palette), line_numbers=False,
                      word_wrap=True, background_color=palette.bg)
    t = Text()
    for n, line in enumerate(code.split("\n")):
        if n:
            t.append("\n")
        t.append(line, style=palette.primary)
    return t


def _table(header: list[Text], rows: list[list[Text]], palette: Palette,
           *, rich: bool):
    """A pipe table. A real ``Table`` when it is going to be printed.

    ``Table`` is the only one of the two that wraps a cell to the width it is
    given; an aligned ``Text`` would overflow the pane on a narrow terminal.
    """
    if not rich:
        t = Text()
        for n, cell in enumerate(header):
            if n:
                t.append("  ", style=palette.dim)
            t.append(str(cell), style=f"bold {palette.accent}")
        for row in rows:
            t.append("\n")
            for n, cell in enumerate(row):
                if n:
                    t.append("  ", style=palette.dim)
                t.append(str(cell), style=palette.primary)
        return t

    tbl = Table(
        box=None,
        show_header=bool(header),
        header_style=f"bold {palette.accent}",
        border_style=palette.dim,
        pad_edge=False,
        padding=(0, 1),
        show_edge=False,
    )
    for cell in header:
        tbl.add_column(cell)
    width = len(header) or 1
    for row in rows:
        # Ragged rows are legal markdown and common in a streamed answer; pad
        # and trim so ``add_row`` is never handed the wrong arity.
        cells = (row + [Text("")] * width)[:width]
        tbl.add_row(*cells)
    return tbl


def _parse(text: str, palette: Palette, *, rich: bool) -> list:
    """The token stream, as a list of renderables — one per block."""
    blocks: list = []
    #: Open lists. Each frame collects ``(marker, body)`` so the list is
    #: assembled once, at its close, when its depth is finally known.
    lists: list[dict] = []
    #: >0 while inside a list item, so the item's own paragraph is captured
    #: into the list rather than also emitted as a standalone block.
    item_depth = 0
    quote_depth = 0

    def quoted(body: Text) -> Text:
        return _quote(body, palette) if quote_depth else body

    tokens = _PARSER.parse(text)
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        kind = tok.type

        if kind == "heading_open":
            level = int(tok.tag[1:])
            # The heading's own colour is the base its prose is built in, so a
            # link or code span inside it resolves against the heading rather
            # than against body white — and keeps its own hue over it.
            body = _inline(tokens[i + 1].children, palette,
                           base=_heading_colour(level, palette))
            blocks.append(_heading(level, body, palette))
            i += 3
            continue

        if kind == "hr":
            blocks.append(Text("─" * _RULE_WIDTH, style=palette.dim))
            i += 1
            continue

        if kind in ("fence", "code_block"):
            blocks.append(_code_block(tok.content, tok.info, palette, rich=rich))
            i += 1
            continue

        if kind == "blockquote_open":
            quote_depth += 1
            i += 1
            continue

        if kind == "blockquote_close":
            quote_depth -= 1
            i += 1
            continue

        if kind in ("bullet_list_open", "ordered_list_open"):
            lists.append({
                "ordered": kind.startswith("ordered"),
                "n": int(dict(tok.attrs or {}).get("start", 1) or 1),
                "items": [],
            })
            i += 1
            continue

        if kind in ("bullet_list_close", "ordered_list_close"):
            frame = lists.pop()
            depth = len(lists)
            body = Text()
            for n, (marker, item) in enumerate(frame["items"]):
                if n:
                    body.append("\n")
                body.append("  " * depth, style=palette.dim)
                body.append(marker, style=f"bold {palette.bullet}")
                body.append_text(item)
            if lists:
                # A nested list belongs to the item it sits under. Emitting it
                # as its own block would strand it above the parent list, which
                # is what the first draft of this did.
                if lists[-1]["items"]:
                    parent = lists[-1]["items"][-1][1]
                    for line in body.split("\n"):
                        parent.append("\n")
                        parent.append_text(line)
            else:
                blocks.append(quoted(body))
            i += 1
            continue

        if kind == "list_item_open":
            item_depth += 1
            i += 1
            continue

        if kind == "list_item_close":
            item_depth -= 1
            i += 1
            continue

        if kind == "table_open":
            header: list[Text] = []
            rows: list[list[Text]] = []
            row: list[Text] = []
            in_head = False
            j = i + 1
            while j < len(tokens) and tokens[j].type != "table_close":
                inner = tokens[j].type
                if inner == "thead_open":
                    in_head = True
                elif inner == "thead_close":
                    in_head = False
                elif inner == "inline":
                    cell = _inline(tokens[j].children, palette)
                    if in_head:
                        header.append(cell)
                    else:
                        row.append(cell)
                elif inner == "tr_close" and not in_head:
                    rows.append(row)
                    row = []
                j += 1
            if row:
                rows.append(row)
            blocks.append(_table(header, rows, palette, rich=rich))
            i = j + 1
            continue

        if kind == "inline":
            if item_depth:
                # Inside a list item: capture it as the item's text. The list
                # frame is what emits it, at list close.
                if lists:
                    frame = lists[-1]
                    marker = "• " if not frame["ordered"] else f"{frame['n']}. "
                    if frame["ordered"]:
                        frame["n"] += 1
                    frame["items"].append(
                        (marker, _inline(tok.children, palette)))
                i += 1
                continue
            blocks.append(quoted(_inline(tok.children, palette)))
            i += 1
            continue

        i += 1

    return blocks


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
def markdown_text(text: str, palette: Palette) -> Text:
    """Assistant prose as a flat ``Text``, markdown resolved.

    The streaming path: called on every delta, so it stops at the ``Text`` and
    never builds a ``Table`` or a ``Syntax``.
    """
    blocks = _parse(text, palette, rich=False)
    if not blocks:
        return Text()
    if len(blocks) == 1:
        return blocks[0]
    out = Text()
    for n, block in enumerate(blocks):
        if n:
            out.append("\n\n")
        out.append_text(block)
    return out


def markdown_renderable(text: str, palette: Palette) -> RenderableType:
    """Assistant prose for the transcript: tables and code included.

    Returns a ``Text`` for the common case — most answers are one block — and a
    ``Group`` when the answer has more than one, so a ``Table`` or a ``Syntax``
    can sit between the prose rather than being flattened into it.
    """
    blocks = _parse(text, palette, rich=True)
    if not blocks:
        return Text()
    if len(blocks) == 1:
        return blocks[0]
    out: list[RenderableType] = []
    for n, block in enumerate(blocks):
        if n:
            out.append(Text(""))
        out.append(block)
    return Group(*out)


def markdown_line(text: str, palette: Palette) -> Text:
    """Markdown flattened onto *one* line, for a prefixed worker line.

    ``agent_line`` puts a ``[name]`` tag in front of a worker's prose, and a
    tag only means anything if the text it labels starts where the tag ends.
    A multi-line renderable there would put the tag on its own line and the
    body under it. Blank lines collapse and line breaks become separators, so
    a worker's markdown reads as the one-line brief it is.
    """
    t = markdown_text(text, palette)
    out = Text()
    written = 0
    for line in t.split("\n"):
        if not str(line).strip():
            # Blank lines collapse rather than becoming a gap. A worker's
            # markdown is a brief, not a document, and an empty line here
            # would be a break the tag above it does not label.
            continue
        if written:
            out.append("  ", style=palette.dim)
        out.append_text(line)
        written += 1
    return out
