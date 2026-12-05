"""Layout widgets: header, chat pane, status bar."""

from __future__ import annotations

import time

from rich.cells import cell_len, get_character_cell_size
from rich.console import Group
from rich.text import Text
from textual import events
from textual.containers import Vertical
from textual.events import Click, MouseDown, MouseMove, MouseUp
from textual.expand_tabs import expand_tabs_inline
from textual.geometry import Offset, clamp
from textual.message import Message
from textual.widgets._input import Selection
from textual.widgets import Input, Static

from . import gradient

from ..theme import Palette
from .rain import RainRichLog

#: A pasted line break is drawn as this glyph. The field is one row tall, so a
#: real ``\n`` in the strip would push the rows below it down the screen; the
#: glyph is one cell wide and keeps the value's character indices 1:1 with the
#: cells they paint into, which is what the cursor and selection math assume.
NEWLINE_GLYPH = "↵"


class PromptInput(Input):
    """The prompt field — a one-row :class:`~textual.widgets.Input` that keeps a
    whole paste.

    Textual's stock ``Input._on_paste`` does ``event.text.splitlines()[0]``: it
    keeps only the *first line* of a paste and silently discards the rest. Any
    prompt copied with a line break in it — a multi-line instruction, a stack
    trace, pasted docs — therefore arrived truncated to its first line.

    This subclass keeps the entire paste. Line endings are normalised to
    ``\\n`` (some terminals bracket-paste CRLF) and stored as real newlines so
    the model receives the text as written; only the *display* folds them to
    :data:`NEWLINE_GLYPH`, because a raw newline inside a one-row field would
    corrupt every row beneath it.
    """

    #: The gutter mark on a normal prompt line. The reference's composer puts
    #: a plain ``>`` in the left gutter for a line the operator is typing, and
    #: a different mark for a line that continues or attaches to it. The field
    #: here is one row tall, so every line it draws is a user line; ``>`` is
    #: therefore the mark, and the same shape the reference leads with.
    PROMPT = "❯ "
    #: The glyph while the field is in shell mode. Same two-cell width as
    #: :data:`PROMPT`, so every cursor and scroll offset the stock ``Input``
    #: computes stays correct — see ``render_line`` for why that matters.
    SHELL_PROMPT = "! "
    PROMPT_WIDTH = len(PROMPT)

    #: One ``(start, end, lines)`` per long paste: the span of the value the
    #: display folds into ``[ Pasted N lines ]``. Ranges rather than a single
    #: tail, so a second paste or a paste mid-sentence badges only what was
    #: actually pasted. The value itself is never modified.
    _pasted_ranges: list[tuple[int, int, int]] = []

    #: True when the field is collecting a shell command rather than a prompt.
    #: The app sets it on the ``!`` trigger and clears it on Esc or submit; it
    #: only changes how the field is drawn (glyph, colour).
    shell_mode: bool = False

    #: True when the session is in a mode that runs unattended; the glyph then
    #: sweeps in the mode's purple. Set by the app on boot and on /mode.
    special_mode: bool = False
    #: Position of the glyph's ramp, advanced by the app's fast tick.
    glyph_phase: float = 0.0

    DEFAULT_CSS = """
    PromptInput {
        border: none;
        background: transparent;
        /* Four rows, the last four the value needs. A one-row field folded a
           multi-line prompt into `↵` marks on a single line, which is not a
           prompt you can read back before sending. The app overrides this on
           a short terminal (two rows) via an inline height; this stays the
           comfortable-height default. */
        height: 4;
        /* One cell, so the prompt glyph lands on the same column as the
           header's mark and the transcript's prompt bar — column two. The rest
           of the inset is the shell's own one-column padding, which the dock
           and #main both apply; a second cell here put the composer's glyph
           two columns right of the header and the transcript. */
        padding: 0 1;
        scrollbar-size-horizontal: 0;
    }
    """

    #: The value as wrapped rows is drawn by ``render_lines`` below. There is
    #: deliberately no ``render_line``: the stock one draws a single line and
    #: folds newlines, and leaving it in place meant a caller could bypass the
    #: multi-line renderer and get the old one-row behaviour back.
    def _shell_colour(self):
        """The palette's warning colour, or the accent if the app has none."""
        try:
            return self.app.palette.amber  # type: ignore[attr-defined]
        except Exception:
            return self.accent

    def _line_background(self):
        """The field's resolved background, as a ``rich.color.Color``.

        Textual and Rich both have a ``Color``; ``Style`` only accepts Rich's,
        and the field's own background is already resolved by the time a line
        is drawn, so it is taken from there rather than re-parsed from a
        string — the session background can be the terminal's own, which has
        no name.
        """
        from rich.color import Color as RichColor

        bg = self.styles.background
        if bg is None:
            return None
        # A transparent background means "whatever is behind me", and painting
        # the glyph's cells with the resolved triple of `transparent` paints
        # them black — a two-cell black bar on a terminal whose page is not
        # black, which is exactly what the palette's `bg` detection exists to
        # avoid. `None` here makes the glyph inherit the surface instead.
        if getattr(bg, "a", 1.0) == 0:
            return None
        return RichColor.from_triplet(bg.rich_color.triplet)

    @property
    def content_width(self) -> int:
        """The value's width, less the cells the glyph occupies.

        ``Input`` renders the value to this width and crops to
        ``scrollable_content_region``, so narrowing it here is what keeps the
        caret on screen when the value is longer than the field: the stock
        width would let the caret sit two cells past the visible edge.
        """
        return max(0, super().content_width - self.PROMPT_WIDTH)

    def render_lines(self, crop):
        """Draw the field's rows: the value wrapped, newest rows at the bottom.

        Four rows, and when the prompt needs more than four the *last* four are
        shown — the operator is typing at the end, so the end is what has to be
        on screen. A raw newline starts a new row and a long line wraps, so
        nothing is folded into a glyph or continued off the right edge.

        The glyph (`>` or `!`) is drawn on the first visible row only, and the
        rows after it are indented by the same two cells, so the block reads as
        one prompt rather than as four separate ones.

        A multi-line paste is drawn as a ONE-ROW badge — ``[ Pasted 42 lines ]``
        — instead of its content. The value is kept in full and is what gets
        submitted; only the display collapses, because a pasted brief was
        spending eight rows of the composer and pushing the transcript off the
        screen. Typing after the paste keeps the badge and shows the typed text
        beside it, so the composer never grows to fit a document.
        """
        from rich.segment import Segment
        from rich.style import Style as RichStyle
        from textual.strip import Strip

        width = max(1, crop.width)
        fill = self.styles.padding.left
        # Two cells are reserved for the glyph on every row, so wrapped
        # continuation lines line up under the text of the first one.
        text_width = max(1, width - fill - self.PROMPT_WIDTH)

        rows = self._wrapped_rows(text_width)
        total = len(rows)
        # The widget's laid-out row count, not the crop's: the compositor asks
        # for one row at a time, so the crop height is always 1. `size` can lag
        # the region by a frame, and the region is what is actually on screen.
        rows_tall = self.region.height or self.size.height or 4
        visible = min(rows_tall, total)
        # Bottom-anchored: the newest rows win.
        rows = rows[max(0, total - visible):]

        bg = self._line_background()
        glyph = self.SHELL_PROMPT if self.shell_mode else self.PROMPT
        if self.shell_mode:
            colours = [self._shell_colour()] * len(glyph)
        elif self.special_mode:
            colours = gradient.ramp(gradient.AUTO_GRADIENT, len(glyph),
                                    phase=self.glyph_phase)
        else:
            colours = [self.accent or ""] * len(glyph)
        glyph_segments = [Segment(ch, RichStyle(color=col, bgcolor=bg))
                          for ch, col in zip(glyph, colours)]

        out = []
        for i, row in enumerate(rows):
            segments: list[Segment] = [Segment(" " * fill, self.visual_style.rich_style)]
            if i == 0:
                segments.extend(glyph_segments)
            else:
                segments.append(Segment(" " * self.PROMPT_WIDTH, RichStyle(bgcolor=bg)))
            segments.extend(row)
            line = Strip(segments).crop(0, width)
            out.append(line.extend_cell_length(width, self.visual_style.rich_style))
        return out

    def _layout(self) -> tuple[list[list], int, int]:
        """The wrapped rows, how many are scrolled off the top, and the width.

        The composer shows the LAST rows — the operator types at the end — so a
        click's y is an index into the visible window, not into the whole list.
        Every row here still contributes its characters to the value's offsets,
        including the ones scrolled away; the hidden count is the translation
        between the two, computed once instead of in each caller.
        """
        width = max(1, self.size.width - self.styles.padding.left - self.PROMPT_WIDTH)
        rows = self._wrapped_rows(width)
        rows_tall = self.region.height or self.size.height or 4
        hidden = max(0, len(rows) - rows_tall)
        return rows, hidden, width

    def _cell_positions(self, width: int) -> list[tuple[int, int, int]]:
        """``(row, col, value_index)`` for every rendered cell.

        The single source the caret, the click mapping and the selection share.
        Wrapping is computed here once, over the same cell list the renderer
        draws, so a badge that occupies one cell-run cannot make the caret's
        row disagree with the rows on screen.
        """
        out: list[tuple[int, int, int]] = []
        row = 0
        col = 0
        for char, index, _badge in self._cells():
            if char == "\n":
                row += 1
                col = 0
                continue
            w = get_character_cell_size(char)
            if col + w > width:
                row += 1
                col = 0
            out.append((row, col, index))
            col += w
        return out

    def _index_from_offset(self, offset: Offset) -> int:
        """Map a click at *offset* (widget cells) to a character index.

        The stock mapping adds the x to ``scroll_x`` and walks the value as if
        it were one line, so every click on a wrapped second or third row
        resolved to a character on the first row — which is why selecting text
        across lines looked broken and why the caret jumped to the wrong end.
        Here the y picks the row and the x picks the cell within it.

        A click past the end of the text lands at the end of the value rather
        than back at the caret's previous position.
        """
        _rows, hidden, width = self._layout()
        visible = max(1, len(_rows) - hidden)
        target_row = hidden + max(0, min(visible - 1, offset.y))
        target_col = max(0, offset.x - self.styles.padding.left - self.PROMPT_WIDTH)

        best = len(self.value)
        for row, col, index in self._cell_positions(width):
            if row < target_row:
                continue
            if row > target_row:
                break
            if col >= target_col:
                return index
        for row, col, index in self._cell_positions(width):
            if row == target_row:
                best = index
        return best

    async def _on_mouse_down(self, event: events.MouseDown) -> None:
        """Place the caret where the pointer is, on whichever row it is on."""
        self._pause_blink(visible=True)
        offset = event.get_content_offset_capture(self)
        self.selection = Selection.cursor(self._index_from_offset(offset))
        self._selecting = True
        self.capture_mouse()

    async def _on_mouse_move(self, event: events.MouseMove) -> None:
        """Drag a selection across rows, not just along the first one."""
        if not self._selecting:
            return
        offset = event.get_content_offset_capture(self)
        start, _ = self.selection
        self.selection = Selection(start, self._index_from_offset(offset))

    def _badge_label(self, lines: int, number: int = 1) -> str:
        """``[Pasted text #1 +74 lines]`` — which paste, and how much it holds.

        The count is the number of lines *beyond the first*, so "+74 lines"
        reads the way a collapsed diff does: the operator sees how much is
        hidden rather than a total they have to subtract from.
        """
        extra = max(0, lines - 1)
        if not extra:
            return f"[Pasted text #{number}]"
        return f"[Pasted text #{number} +{extra} {'line' if extra == 1 else 'lines'}]"

    def _cells(self) -> list[tuple[str, int, bool]]:
        """The value as ``(char, value_index, is_badge)``, one per cell.

        Every character of a long paste maps to the first character of its
        badge and the rest are dropped from the display, so the whole badge
        occupies one cell-run and the cursor cannot land inside it. The index
        is the character's own position in the value: rows get wrapped and
        pastes get folded, but a character's offset never changes, which is
        what keeps the caret and the click mapping honest across both.

        Newlines survive as real ``"\\n"`` cells because they break rows; a
        newline inside a badge is folded away with the rest of the paste.
        """
        spans = self._badge_spans()
        # One entry per paste, in the order they arrived: (start, end, lines).
        # The badge's number is its position in this list, which is what tells
        # two pastes apart when both are folded.
        pastes = sorted(getattr(self, "_pasted_ranges", []), key=lambda r: r[0])
        lines_for = {s_i: (n, idx + 1)
                     for idx, (s_i, _e, n) in enumerate(pastes)}
        cells: list[tuple[str, int, bool]] = []
        at = 0
        for start_i, end_i in spans:
            while at < start_i:
                cells.append((self.value[at], at, False))
                at += 1
            lines, number = lines_for.get(start_i, (1, 1))
            label = self._badge_label(lines, number)
            for offset, char in enumerate(label):
                cells.append((char, start_i + min(offset, end_i - start_i - 1), True))
            at = end_i
        while at < len(self.value):
            cells.append((self.value[at], at, False))
            at += 1
        return cells

    def _wrapped_rows(self, width: int) -> list[list]:
        """The value as rows of segments, wrapped at *width* cells.

        The cursor and the selection are applied here rather than in the stock
        renderer: it draws a single line and its stylisation indices are
        character offsets, which stop matching the moment the text is split
        across rows. Working from the plain value keeps the two independent.

        A long paste is folded to a one-line badge in place, so what was typed
        before and after it stays where it is and the composer never grows to
        fit a document. The fold is display-only: the value keeps every word.
        """
        from rich.segment import Segment
        from rich.style import Style as RichStyle

        cursor_style = self.get_component_rich_style("input--cursor")
        placeholder_style = self.get_component_rich_style("input--placeholder")
        badge_style = placeholder_style + RichStyle(bgcolor=self._line_background())

        if not self.value:
            text = self.placeholder or ""
            rows: list[list] = []
            first = text[:width]
            rest = text[width:]
            # The caret is a block over the FIRST CELL of the hint, not a
            # replacement for the whole row. `row[0] = Segment(first[0], ...)`
            # replaced the segment with a one-character one, so focusing the
            # field left the placeholder rendering as the single letter "T".
            row = []
            if self.has_focus and self._cursor_visible and first:
                row.append(Segment(first[0], placeholder_style + cursor_style))
                if len(first) > 1:
                    row.append(Segment(first[1:], placeholder_style))
            elif self.has_focus and self._cursor_visible:
                row.append(Segment(" ", cursor_style))
            else:
                row.append(Segment(first, placeholder_style))
            rows.append(row)
            while rest:
                rows.append([Segment(rest[:width], placeholder_style)])
                rest = rest[width:]
            return rows

        cells = self._cells()
        selection = sorted(self.selection) if (
            self.has_focus and not self.selection.is_empty) else None
        base = self.visual_style.rich_style

        rows = []
        line: list[Segment] = []
        used = 0

        def unit_style(start_i: int, end_i: int) -> object:
            if any(start_i <= s_i < end_i for s_i, e_i in spans):
                return badge_style
            if selection and selection[0] <= start_i < selection[1]:
                return base + cursor_style
            return base

        for char, index, badge in cells:
            if char == "\n":
                rows.append(line)
                line, used = [], 0
                continue
            w = get_character_cell_size(char)
            if used + w > width:
                rows.append(line)
                line, used = [], 0
            if badge:
                style = badge_style
            elif selection and selection[0] <= index < selection[1]:
                style = base + cursor_style
            else:
                style = base
            line.append(Segment(char, style))
            used += w
        rows.append(line)

        # The caret: a block over the character it is on, or a space after the
        # last one. Positioned by character index, which is why the wrap above
        # keeps the index alongside the segment.
        if self.has_focus and self._cursor_visible:
            row_i, col = self._cursor_row_col(width)
            if row_i < len(rows):
                row = rows[row_i]
                if col < len(row):
                    seg = row[col]
                    row[col] = Segment(seg.text, seg.style + cursor_style)
                else:
                    row.append(Segment(" ", cursor_style))
        return rows

    def _cursor_row_col(self, width: int) -> tuple[int, int]:
        """Where the caret sits: the position of the cell holding it.

        The caret is placed from the same cell list the text is drawn from, so
        a folded paste cannot shift it. Landing past the last cell of the value
        puts it one column after the final character, which is what typing
        before anything else looks like.
        """
        positions = self._cell_positions(width)
        if not positions:
            return 0, 0
        index = self.cursor_position
        for row, col, cell_index in positions:
            if cell_index >= index:
                return row, col
        row, col, _ = positions[-1]
        return row, col + 1

    @property
    def accent(self):
        """The session palette's accent, for the prompt glyph."""
        try:
            return self.app.palette.accent  # type: ignore[attr-defined]
        except Exception:
            return None

    async def _on_key(self, event: events.Key) -> None:
        """Let the app take an armed leader second key before typing does.

        Normally the App's own ``on_event`` has already caught the chord, so by
        the time a key reaches here the app is not armed and this is a no-op.
        It is kept anyway because a printable key is the one case an ``Input``
        consumes entirely — and this hook runs *before* :meth:`Input._on_key`
        inserts the character, so if the app is somehow still armed (a focus
        race on the frame the chord fired), the ``t`` in ``ctrl+x then t`` is
        not typed into the prompt.

        An app without leader keys, or an unarmed one, falls straight through
        to the stock handler: Textual runs every matching MRO handler in turn,
        so *not* calling ``super()`` is what lets ``Input._on_key`` do the
        typing. When the chord is taken, ``leader_key`` has already called
        ``prevent_default``, which is what stops ``Input._on_key`` from then
        inserting the character as well.
        """
        app = self.app
        leader = getattr(app, "leader_key", None)
        if callable(leader) and getattr(app, "_leader_until", 0.0):
            leader(event)

    #: A paste longer than this becomes a badge. Lines were the only trigger
    #: before, so a 200-word pasted paragraph with no newline filled the
    #: composer and pushed the transcript off the screen anyway. Words are what
    #: the length actually is for a prose paste, and lines catch the other
    #: shape — a stack trace, a block of code.
    BADGE_WORDS = 20
    BADGE_LINES = 2

    @classmethod
    def _needs_badge(cls, text: str) -> bool:
        return len(text.split()) > cls.BADGE_WORDS or text.count("\n") + 1 > cls.BADGE_LINES

    def _on_paste(self, event: events.Paste) -> None:
        """Insert the full pasted text, and badge it when it is long.

        ``prevent_default`` is what suppresses the base handler — Textual
        dispatches *every* matching handler along the MRO, so stopping the
        event alone would still let ``Input._on_paste`` truncate it after us.

        The pace is the point: a paste over :data:`BADGE_WORDS` words or
        :data:`BADGE_LINES` lines is held in full but drawn as
        ``[ Pasted 42 lines ]``, because a pasted brief is the normal way to
        start a task and drawing it spent the composer's rows and pushed the
        transcript off the screen. The value is untouched — only the *display*
        collapses — so sending the prompt submits every word.

        The badge range is recorded as ``(start, end)`` offsets into the value,
        not as "everything from the cursor onwards". Two pastes, or a paste in
        the middle of a typed prompt, would otherwise badge text that was typed
        by hand.
        """
        if not event.text:
            return
        text = event.text.replace("\r\n", "\n").replace("\r", "\n")
        selection = self.selection
        if selection.is_empty:
            start = end = self.cursor_position
        else:
            start, end = sorted(selection)
        if selection.is_empty:
            self.insert_text_at_cursor(text)
        else:
            self.replace(text, start, end)
        if self._needs_badge(text):
            lines = text.count("\n") + 1
            self._pasted_ranges.append((start, start + len(text), lines))
        event.prevent_default()
        event.stop()

    def _badge_spans(self) -> list[tuple[int, int]]:
        """The recorded badge ranges, merged only where they truly overlap.

        Two pastes back to back are adjacent, not overlapping: the second one
        starts exactly where the first ends. Merging on ``start <= end`` fused
        them into a single badge, so pasting a snippet after a brief showed one
        count for two pastes and the second one's number never appeared. Only a
        genuine overlap (``start < end``) is one region; touching ranges are
        two, and each keeps its own number.
        """
        spans: list[tuple[int, int]] = []
        for start, end, _lines in sorted(getattr(self, "_pasted_ranges", []),
                                         key=lambda r: r[0]):
            start = max(0, min(start, len(self.value)))
            end = max(0, min(end, len(self.value)))
            if end <= start:
                continue
            if spans and start < spans[-1][1]:
                spans[-1] = (spans[-1][0], max(spans[-1][1], end))
            else:
                spans.append((start, end))
        return spans

    def replace(self, text: str, start: int, end: int) -> None:
        """Normalise line endings before the value is written.

        Every path into the value funnels through here — typing, ``insert``,
        and the Ctrl+V ``action_paste`` (which calls ``replace`` directly and
        so never sees ``_on_paste``). Normalising once here means no stray
        ``\\r`` can reach the strip from any of them.
        """
        super().replace(text.replace("\r\n", "\n").replace("\r", "\n"), start, end)

    @property
    def _value(self) -> Text:
        """The value as rendered — newlines shown as a one-cell glyph."""
        if self.password:
            return Text("•" * len(self.value), no_wrap=True, overflow="ignore", end="")
        # Newlines are real rows now: the field is four rows tall and wraps,
        # so folding them to a glyph would put the whole prompt on one line
        # again — the exact thing the four rows exist to avoid.
        text = Text(self.value, no_wrap=False, overflow="ignore", end="")
        if self.highlighter is not None:
            text = self.highlighter(text)
        return text

    def _position_to_cell(self, position: int) -> int:
        """Index → cell offset, counting a newline as the glyph's one cell."""
        return cell_len(expand_tabs_inline(self.value[:position].replace("\n", " "), 4))

    def _cell_offset_to_index(self, offset: int) -> int:
        """Cell offset → index, the inverse of :meth:`_position_to_cell`."""
        cell_offset = 0
        scroll_x, _ = self.scroll_offset
        offset += scroll_x
        for index, char in enumerate(self.value):
            width = 1 if char == "\n" else get_character_cell_size(char)
            if cell_offset <= offset < (cell_offset + width):
                return index
            cell_offset += width
        return clamp(offset, 0, len(self.value))


#: Characters of a streaming answer that carry the moving light. Long enough to
#: read as a highlight travelling through the text, short enough that the
#: already-written part of a long answer is not all lit.
STREAM_LIGHT = 24


def _light_stream_tail(body: Text, phase: float) -> None:
    """Light the newest ``STREAM_LIGHT`` characters of a streaming answer.

    The ramp travels *backwards* through the window (newest character darkest,
    older ones brighter) so the light appears to flow toward the text already
    written, following the words out of the model — the direction reading
    moves. A gradient that flowed the other way would pull the eye to the end
    of the line and fight the cursor sitting there.
    """
    n = len(body.plain)
    window = min(STREAM_LIGHT, n)
    if window <= 0:
        return
    start = n - window
    for i in range(start, n):
        pos = (i - start) / max(1, window - 1)
        col = gradient.gradient_colour(phase + (1.0 - pos) * 0.5, gradient.LIVE_GRADIENT)
        body.stylize(col, i, i + 1)


class JumpToLatest(Static):
    """A one-row affordance shown only while the transcript is scrolled up.

    The reference puts "Jump to latest" under the transcript when the reader has
    left the newest line. It is not permanent chrome: it exists for exactly the
    interval in which the newest message is off-screen, then goes away.

    It is a *flow* row, not a ``dock: bottom`` one. Textual pins every
    bottom-docked child to the same edge rather than stacking them (verified on
    8.2.8: the tool card at y=13 and the streaming line at y=14 overlap on row
    14), so a docked row would land on the live card. Sitting in the pane's flow
    directly after the 1fr transcript puts it on the pane's bottom row above the
    docked live band, which is where it reads, without overlapping anything.

    Visibility is a CSS class (``drifting``), not a mount/unmount: adding and
    removing a child forces the pane to re-lay every slot. ``display`` is a
    layout-only change, so the transcript simply loses its last row while the
    affordance is up and regains it the moment the reader is back at the end.
    """

    #: A click here jumps the transcript. It must not also start a text
    #: drag-selection: a mouse-down on a selectable widget arms Textual's
    #: selection, and a mouse-up at the same cell then clears it and emits
    #: TextSelected — which the app copies. Declining selection makes the row a
    #: plain target, so a press is only ever a press.
    ALLOW_SELECT = False

    DEFAULT_CSS = """
    JumpToLatest {
        display: none;
        height: 1;
        padding: 0 1;
        background: transparent;
        content-align: right middle;
    }
    JumpToLatest.drifting {
        display: block;
    }
    """

    class Pressed(Message):
        """The row was clicked."""

    def __init__(self, palette: Palette, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette

    def render(self) -> Text:
        """``Jump to latest`` with the key hint beside it, right-aligned.

        Two styles, not one: the words are the affordance and the key is the
        shortcut for it, so the key is dim. ``no_wrap`` keeps the row one line
        on a narrow terminal; the words are short enough to fit at 80 columns
        even inside the pane's inset.
        """
        hint = Text(justify="right", no_wrap=True)
        hint.append("Jump to latest", style=f"bold {self.palette.primary}")
        hint.append("  ctrl+g", style=self.palette.dim)
        return hint

    def on_click(self, event: Click) -> None:
        # Left button only. A right-click on the row is not a request to jump,
        # and the transcript's own selection gestures must not be swallowed:
        # the message stops here and the pane does the scrolling.
        if event.button != 1:
            return
        event.stop()
        self.post_message(self.Pressed())

    def apply_palette(self, palette: Palette) -> None:
        self.palette = palette
        self.refresh()


class ChatPane(Vertical):
    """Scrollable transcript plus the live streaming line."""

    DEFAULT_CSS = """
    /* One scroll view: the transcript. The pane holds it, the live slots and
       nothing else, and does not scroll itself (`overflow: hidden`) — a pane
       that scrolled would carry a second scroll offset over the first, and a
       child that overflows a scroll view is pushed below the scroll area and
       never painted. */
    ChatPane {
        width: 1fr;
        height: 1fr;
        overflow: hidden;
    }
    /* Undocked children in the pane's own flow, top to bottom: the transcript
       takes the rest, and the live block (the answer being written, the tool
       card in flight) sits under it, above the prompt. */
    ChatPane #transcript {
        height: 1fr;
        background: transparent;
        scrollbar-size-vertical: 1;
        scrollbar-color: $secondary;
        scrollbar-background: transparent;
    }
    /* ONE docked band for every in-flight slot, and the transcript fills what
       it leaves.

       One container rather than five `dock: bottom` children: Textual's dock
       arranger (`_arrange_dock_widgets`) pins every bottom-docked child to the
       SAME edge and only grows `dock_spacing.bottom` to the tallest of them.
       Measured on 8.2.8 with the card, the reasoning and the answer all live:
       all three were given row 25, and the card — last in the DOM — painted
       over the answer, which is why in-flight thinking never appeared. Inside
       a Vertical these are normal flow, so they stack in reading order instead
       of hiding each other.

       `max-height: 60%` resolves against the pane (a definite height), which
       keeps a long answer from eating the transcript. `overflow-y: hidden`
       makes the band clip at that cap instead of growing into the transcript.
       Either way the composer lives in `#bottom-dock`, outside this pane, so
       it cannot be pushed by anything in here. */
    ChatPane #live {
        /* NOT docked. A docked child is pinned to the pane's edge, so the live
           band sat at the bottom of the chat whatever was above it — one row
           off the prompt box, which is exactly the placement the operator
           wanted gone. As an undocked flow child it sits directly under the
           transcript and moves with the conversation: it reads as the next
           line of the chat, not as chrome.
           `height: auto` with a cap so a long tool card cannot push the
           transcript out of view; the card itself is clipped, not the pane. */
        height: auto;
        max-height: 60%;
        overflow-y: hidden;
        padding: 0;
        background: transparent;
    }
    /* The reasoning and the tool card carry the same hairline the transcript
       already draws down the left of its tool blocks (see Gutter), so the
       in-flight block reads as the transcript's own next line rather than as
       a separate band above the box. `vkey` is Textual's built-in "▏" edge,
       and `$secondary` is the palette's dim. The border costs one column and
       `padding-left: 1` restores the two-cell indent the committed blocks
       have, so a line does not shift sideways when it lands in the
       transcript. */
    ChatPane #live-strip {
        /* One row, at the head of the live band. Hidden while idle: it holds a
           state word and token counts, and with nothing running there is no
           state to report. Shown from the moment a turn starts. */
        height: 1;
        background: transparent;
    }
    ChatPane #live-strip.hidden {
        display: none;
    }
    ChatPane #thought {
        height: auto;
        max-height: 2;
        border-left: vkey $secondary;
        padding: 0 0 0 1;
        background: transparent;
    }
    ChatPane #thought.hidden {
        display: none;
    }
    ChatPane #card {
        height: auto;
        max-height: 4;
        border-left: vkey $secondary;
        padding: 0 0 0 1;
        background: transparent;
    }
    ChatPane #card.hidden {
        display: none;
    }
    /* The answer slot sits at the transcript's own measure — no left indent —
       so it aligns with the prose it is about to become and does not jump
       sideways when the turn commits it to the log. */
    ChatPane #stream {
        height: auto;
        max-height: 12;
        padding: 0;
        background: transparent;
    }
    ChatPane #stream.hidden {
        display: none;
    }
    /* The compaction animation. Nine rows is the whole panel (header, rule,
       four cascade rows, rule, footer) — anything more and it would push the
       transcript it is describing off the screen. */
    ChatPane #compact {
        height: auto;
        max-height: 10;
        padding: 0 1;
        background: transparent;
    }
    ChatPane #compact.hidden {
        display: none;
    }
    ChatPane #spinner {
        height: auto;
        padding: 0 1;
        background: transparent;
    }
    ChatPane #spinner.hidden {
        display: none;
    }
    /* The jump affordance is a flow row after the transcript (see
       JumpToLatest). Its own DEFAULT_CSS hides it; the pane only has to own
       its width and keep it out of the docked band. */
    ChatPane JumpToLatest {
        width: 100%;
    }
    """

    class TranscriptClicked(Message):
        """A clickable transcript row was clicked.

        Re-emitted by the pane after the row's own callback has run, so the app
        can react without reaching into the log. ``line`` is the absolute index
        into the transcript's rendered lines. Handle it in the app as
        ``on_chat_pane_transcript_clicked``.
        """

        def __init__(self, line: int) -> None:
            super().__init__()
            self.line = line

    def __init__(self, palette: Palette, rain: bool = True, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        #: The live state line, mounted inside this pane rather than in the
        #: dock. Set during compose; the app reaches it through the pane.
        self._live_strip: ActivityStrip | None = None
        #: True while a live state row occupies the transcript's last block.
        #: The transcript row the live status occupies, so the next frame
        #: rewrites that row instead of appending another one.
        self._live_line: int | None = None
        self.rain_on = rain
        self._cursor_on = True
        #: The tool call currently in flight, or None. Set by card_begin and
        #: cleared by card_finish — this is the whole card lifecycle.
        self._card: dict | None = None
        #: Live compaction animation state, or None when nothing is compacting.
        self._compact: dict | None = None
        #: The reasoning text in the live slot, kept so the status tick can
        #: repaint its spinner and gradient without new text arriving.
        self._reason_text: str = ""
        #: Which transcript block the live reasoning occupies, so the next
        #: delta rewrites that row instead of appending a new one.
        self._reason_line: int | None = None
        #: Which transcript block the streaming answer occupies. Same reason as
        #: `_reason_line`: the answer is a chat block, not a band above the box.
        self._stream_line: int | None = None
        #: The row the most recent tool card drew into, kept after the card
        #: closes so the finished panel can replace it.
        self._last_card_line: int | None = None

    def compose(self):
        # min_width=1 because RichLog's default of 78 clamps the render width
        # *up* to 78 even when the pane is narrower, which overflows the pane
        # and switches on the horizontal scrollbar. With it lowered, `shrink`
        # does its job and panels fit whatever width they are given — including
        # writes deferred until the size is known.
        yield RainRichLog(self.palette, rain_on=self.rain_on, id="transcript",
                          markup=False, wrap=True, highlight=False, auto_scroll=True,
                          min_width=1)
        # Directly after the transcript in the flow, so a displayed row takes
        # the pane's bottom row and the transcript gives it up — above the
        # docked live band, never over it. Hidden by default (see the widget).
        yield JumpToLatest(self.palette, id="jump-latest")
        # Everything in flight lives in ONE bottom-docked Vertical, in the order
        # it arrives and reads: the tool card, the reasoning, then the answer
        # nearest the prompt where the reading eye ends. They are flow children
        # of this band rather than siblings docked to the pane, because a
        # second `dock: bottom` child is not stacked under the first — Textual
        # pins them to the same rows (see the CSS above). Mounted here and
        # hidden by class, so a slot appearing or emptying never remounts the
        # band and never re-lays the transcript.
        with Vertical(id="live"):
            # No state widget here. The live state is written INTO the
            # transcript by `ChatPane.live_state` as its newest row, so it
            # scrolls with the chat instead of being pinned to a pane edge.
            # The card first: it is the outermost thing happening — a tool is
            # running, and the answer is what comes after it.
            card = Static(id="card", classes="hidden")
            yield card
            # Then the reasoning, then the answer under it.
            thought = Static(id="thought", classes="hidden")
            yield thought
            stream = Static(id="stream", classes="hidden")
            yield stream
        # The compaction animation owns its own slot rather than borrowing the
        # tool card: the card is a tool's lifecycle, and a compaction that
        # overwrote a running tool's panel (or vice versa) would be a lie about
        # which of the two is happening. It is docked separately because a
        # compaction and a turn are mutually exclusive, so it can never need to
        # stack with the band.
        compact = Static(id="compact", classes="hidden")
        yield compact
        # A slot for a line that changes several times a second. It cannot be
        # the transcript: RichLog is append-only, so each frame would add a new
        # line rather than replace the old one, and a spinner that scrolls the
        # pane is worse than none. `#stream` and `#thought` are already spoken
        # for by in-flight answer and reasoning, so this gets its own.
        spinner = Static(id="spinner", classes="hidden")
        yield spinner

    # ---- transcript -------------------------------------------------------
    def on_rain_rich_log_drift_changed(self, event: RainRichLog.DriftChanged) -> None:
        """Show or hide the jump row as the reader leaves the newest line.

        Stopped here: the pane owns the affordance, and nothing above it needs
        to know the transcript scrolled.
        """
        event.stop()
        self.set_drifted(event.drift)

    def on_jump_to_latest_pressed(self, event: JumpToLatest.Pressed) -> None:
        """A click on the jump row scrolls the transcript back to the end."""
        event.stop()
        self.jump_to_latest()

    def on_rain_rich_log_transcript_clicked(
        self, event: RainRichLog.TranscriptClicked
    ) -> None:
        """Carry a transcript row click up to the app.

        The row's own callback has already fired inside the log; this only
        relays the news. Stopped at the pane so the message is not also
        delivered to every ancestor, and re-posted as the pane's own
        :class:`TranscriptClicked`, which the app handles.
        """
        event.stop()
        self.post_message(self.TranscriptClicked(event.line))

    def set_drifted(self, drifted: bool) -> None:
        """Toggle the jump row. Idempotent — classes only update on a change."""
        try:
            row = self.query_one("#jump-latest", JumpToLatest)
        except Exception:  # noqa: BLE001 - a paint callback can outlive the pane
            return
        row.set_class(bool(drifted), "drifting")

    def jump_to_latest(self) -> None:
        """Scroll the transcript to the newest line and retire the affordance."""
        try:
            log = self.query_one("#transcript", RainRichLog)
        except Exception:  # noqa: BLE001 - a paint callback can outlive the pane
            return
        log.jump_to_latest()
        # The log announces the change through DriftChanged, but state it here
        # too: a jump issued while the pane is not yet laid out (or from a
        # test before a message pump turn) should still leave the row hidden.
        self.set_drifted(False)

    def replace_last(self, renderable) -> None:
        """Rewrite the transcript's last block in place (a retry status row)."""
        log = self.query_one("#transcript", RainRichLog)
        log.replace_last(renderable, expand=True)

    def write_block(self, renderable) -> int:
        """Append a block and return the line index of its first row.

        The return value is what a caller passes to
        ``RainRichLog.register_clickable`` to make that row respond to a
        click; it is -1 when the write was deferred (no size yet), which must
        not be registered. Existing callers that ignore the return value are
        unaffected.
        """
        log = self.query_one("#transcript", RainRichLog)
        # `expand` fills the pane's content width, so a panel always fits the
        # width the pane has *now*. RichLog bakes that width into the strip at
        # write time, so an explicit `width=` here would pin the block to the
        # width it was written at and leave it ragged after a resize —
        # RainRichLog re-renders its blocks from the renderable, which is only
        # possible if the width is not baked in up front.
        # No blank separator. Every block used to be followed by an empty line,
        # so a turn of six tool calls and four paragraphs left ten blank rows
        # between them — the "too much spacing" complaint. The blocks carry
        # their own leading space where it is wanted (a card has a caption row,
        # a paragraph reads fine flush), so the separator was pure loss.
        return log.write_line(renderable, expand=True)

    def write_tool_block(self, renderable) -> int:
        """Write a *tool call* — as opposed to prose — behind a left gutter.

        OpenCode groups the transcript by kind: assistant text runs the full
        measure, and tool calls sit behind a hairline down the left edge so a
        long session reads as "what I said" against "what it ran" without
        having to parse each block. The gutter is applied here rather than in
        every renderer so there is one place that decides it, and so the
        reasoning/answer slots and the system lines stay unruled.

        Returns the first row of the block, which is what a click handler
        registers against.
        """
        from .renderers import Gutter

        log = self.query_one("#transcript", RainRichLog)
        return log.write_line(Gutter(renderable, self.palette.dim), expand=True)

    def replace_tool_block(self, line: int, renderable) -> int:
        """Swap a tool row for its finished panel, gutter and all.

        The counterpart to :meth:`write_tool_block` for the case where the row
        already exists: a running card is drawn into the transcript, so the
        result replaces it in place instead of being appended underneath.
        """
        from .renderers import Gutter

        log = self.query_one("#transcript", RainRichLog)
        return log.replace_line(line, Gutter(renderable, self.palette.dim))

    def set_rain(self, active: bool) -> None:
        self.rain_on = active
        self.query_one("#transcript", RainRichLog).set_rain(active)

    def apply_palette(self, palette: Palette) -> None:
        self.palette = palette
        log = self.query_one("#transcript", RainRichLog)
        log.palette = palette
        log._canvas.palette = palette
        log.refresh()
        try:
            self.query_one("#jump-latest", JumpToLatest).apply_palette(palette)
        except Exception:  # noqa: BLE001 - not mounted yet
            pass

    def clear(self) -> None:
        self.query_one("#transcript", RainRichLog).clear()
        # An empty transcript cannot be scrolled away from its end, so the jump
        # row goes with the lines it was there to reach.
        self.set_drifted(False)
        self.clear_stream()
        self.clear_reasoning()
        self.card_finish()
        self.compact_finish()

    # ---- live tool card ---------------------------------------------------
    def card_begin(self, name: str, args: dict, targets: list[str] | None = None) -> None:
        """Open the live card for a tool that just started.

        Only one card exists at a time: a tool call flushes the previous card
        first, so the slot always belongs to the newest call.
        """
        self._card = {
            "name": name,
            "args": args or {},
            "targets": targets or [],
            "started": time.monotonic(),
            "frame": 0,
        }
        self.card_tick()

    def card_tick(self) -> None:
        """Repaint the running card — spinner frame and elapsed clock.

        In the TRANSCRIPT, not in the band above the composer. The card used to
        be a docked slot, so a running tool appeared above the prompt box and
        then jumped into the scrollback when it finished — the same flash the
        answer had. It is now a transcript block from the moment the tool
        starts, rewritten in place on every frame, so what you watch running is
        the row that stays.

        `replace_line` costs a rebuild of the log, which is why the frame is
        counted here rather than derived: the animation must be purely additive
        so it stays smooth whatever else repaints.
        """
        if self._card is None:
            return
        from .renderers import tool_running_panel

        c = self._card
        block = tool_running_panel(
            c["name"], c["args"], self.palette,
            elapsed=time.monotonic() - c["started"],
            frame=c["frame"],
            targets=c["targets"],
            phase=self.phase,
        )
        log = self.query_one("#transcript", RainRichLog)
        if c.get("line") is None:
            # A blank row above the card. Tool blocks are written flush, so two
            # calls in a row ran together and read as one card with two
            # results — the "see here is no gap" report. The gap lives in the
            # card's own block so it travels with the row when the result
            # replaces it.
            self.write_block(Text(""))
            c["line"] = self.write_block(block)
        else:
            # `patch_line`, not `replace_line`: this runs twelve times a second
            # and the full rebuild cleared the whole transcript each time,
            # which is what made live work glitch and the view jump.
            moved = log.patch_line(c["line"], block)
            if moved is not None and moved >= 0:
                c["line"] = moved
        c["frame"] += 1

    def card_finish(self) -> None:
        """Stop the card being live. The row it drew stays where it is.

        The old slot was emptied here because the finished panel was written
        separately into the transcript — the result was a row that appeared
        above the composer and then a second row in the log. The card now draws
        into the log from the start, so closing it must not erase anything: the
        caller's finished panel replaces the row the running card occupies (see
        ``card_line``), and if it writes a fresh block instead, the live row
        stays as the record of that call.
        """
        self._last_card_line = (self._card or {}).get("line")
        self._card = None
        try:
            w = self.query_one("#card", Static)
        except Exception:
            return
        w.update("")
        w.add_class("hidden")

    @property
    def card_line(self) -> int | None:
        """Which transcript row the running card occupies, or None.

        The app reads this when a tool finishes so the result can replace the
        row the spinner was on rather than being appended under it.
        """
        return (self._card or {}).get("line") if self._card else self._last_card_line

    @property
    def card_active(self) -> bool:
        return self._card is not None

    # ---- live compaction animation ---------------------------------------
    #: Seconds the finished panel stays up before it closes. Long enough to
    #: read "freed 167.8k", short enough not to sit in the way of the answer
    #: that follows it.
    COMPACT_LINGER = 1.6

    def compact_begin(self, used: int, window: int = 0, threshold: int = 0,
                      trigger: str = "threshold") -> None:
        """Start the animation for a compaction that just began."""
        self._compact = {
            "used": max(0, int(used)),
            "window": max(0, int(window)),
            "threshold": max(0, int(threshold)),
            "trigger": trigger,
            "started": time.monotonic(),
            "frame": 0,
            "done": False,
            "ok": False,
            "note": "",
            "after": 0,
            "done_at": 0.0,
        }
        self.compact_tick()

    def compact_end(self, ok: bool, note: str = "", used: int | None = None,
                    after: int | None = None) -> None:
        """Stop the animation and show the outcome.

        The panel is not hidden here: the last frame is the one that says what
        happened and how much was freed, so it lingers for ``COMPACT_LINGER``
        while the caller carries on with the turn.
        """
        c = self._compact
        if c is None:
            return
        c["done"] = True
        c["ok"] = bool(ok)
        c["note"] = note or ""
        c["done_at"] = time.monotonic()
        if used is not None:
            c["used"] = max(0, int(used))
        if after is not None:
            c["after"] = max(0, int(after))
        self.compact_tick()

    def compact_tick(self) -> bool:
        """Advance one animation frame. Returns False once the panel has closed.

        The caller drives this from a fast timer; returning False is the signal
        to stop that timer, so the animation cannot outlive its compaction and
        leave a timer painting a widget that is gone.
        """
        c = self._compact
        if c is None:
            return False
        if c["done"] and time.monotonic() - c["done_at"] > self.COMPACT_LINGER:
            self.compact_finish()
            return False
        # Safety net: an aborted turn can drop the `compacted` event entirely, and
        # a spinner that never stops is worse than no spinner. Fifteen minutes is
        # far past any real summary and still finite.
        if not c["done"] and time.monotonic() - c["started"] > 900:
            self.compact_finish()
            return False
        try:
            w = self.query_one("#compact", Static)
        except Exception:
            return False
        from .renderers import compaction_panel

        width = 72
        try:
            width = self.content_size.width or 72
        except Exception:  # noqa: BLE001 - not mounted yet
            pass
        w.remove_class("hidden")
        w.update(compaction_panel({
            "used": c["used"],
            "window": c["window"],
            "threshold": c["threshold"],
            "trigger": c["trigger"],
            "frame": c["frame"],
            "elapsed": (c["done_at"] or time.monotonic()) - c["started"]
            if c["done"] else time.monotonic() - c["started"],
            "done": c["done"],
            "ok": c["ok"],
            "note": c["note"],
            "after": c["after"],
        }, self.palette, width=width))
        c["frame"] += 1
        return True

    def compact_finish(self) -> None:
        """Close and clear the compaction slot."""
        self._compact = None
        try:
            w = self.query_one("#compact", Static)
        except Exception:
            return
        w.update("")
        w.add_class("hidden")

    @property
    def compact_active(self) -> bool:
        return self._compact is not None

    # ---- live streaming line ---------------------------------------------
    # These are called from the 0.55s cursor timer and from the streaming
    # handler, either of which can fire in the gap between the app tearing
    # down and the pane unmounting. Tolerate a missing child, like
    # card_finish does, rather than raising NoMatches out of a paint tick.
    def _stream_widget(self) -> Static | None:
        try:
            return self.query_one("#stream", Static)
        except Exception:
            return None

    #: Position of the gradient ramp on live text, 0..1. Advanced by the app's
    #: fast tick so the light travels at a steady speed however often deltas
    #: arrive; set_stream and set_reasoning only read it.
    phase: float = 0.0

    def set_stream(self, text: str) -> None:
        """Show the answer as it arrives, in the chat itself.

        This used to draw into a `#stream` slot docked in the band above the
        composer, and `_flush_stream` cleared that slot at the end of the turn
        and re-wrote the text into the transcript. Two consequences, one the
        operator reported: the answer appeared above the prompt box while it
        was arriving and then jumped into the scrollback, and the live row that
        was supposed to move looked like it was appearing and being erased
        there. On a tall answer the jump was most of the screen.

        Now the answer is the transcript's newest block from the first delta.
        `replace_line` rewrites that one block in place, so it grows downward
        exactly where it will stay; the commit is a no-op because the finished
        markdown already occupies the row the live text was on.
        """
        from .markdown import markdown_text

        block = markdown_text(text, self.palette).copy()
        _light_stream_tail(block, self.phase)
        cursor = "▊" if self._cursor_on else " "
        block.append(cursor, style=(
            f"bold {gradient.gradient_colour(self.phase, gradient.LIVE_GRADIENT)}"))
        log = self.query_one("#transcript", RainRichLog)
        if self._stream_line is None:
            # One blank row above the answer. Everything else in the transcript
            # is flush, which reads correctly for cards and system lines, but
            # the answer is the block that has to look like a reply to the
            # prompt above it rather than the tail of it.
            self.write_block(Text(""))
            first = self.write_block(block)
            if first is not None and first >= 0:
                self._stream_line = first
        else:
            # `patch_line`: the answer is the last block and only grows, which
            # is the one shape the splice can handle — and this runs on every
            # token, so the full rebuild it replaced was the reason the text
            # appeared to teleport and the reason scrolling during a turn
            # fought back.
            moved = log.patch_line(self._stream_line, block)
            if moved >= 0:
                self._stream_line = moved

    @property
    def stream_line(self) -> int | None:
        """Which transcript row the live answer occupies, or None.

        The app reads this at commit time: the answer has already been drawn
        where it belongs, so the commit only needs to replace that one block
        with the fully rendered markdown (tables and highlighted code) rather
        than write the text a second time.
        """
        return self._stream_line

    def clear_stream(self) -> None:
        """Stop the answer being live. The block stays where it was drawn."""
        self._stream_line = None
        w = self._stream_widget()
        if w is None:
            return
        w.update("")
        w.add_class("hidden")

    # ---- transient status spinner ----------------------------------------
    # Tolerant of a missing child for the same reason the stream slot is: the
    # timer that drives this can fire in the gap between the app tearing down
    # and the pane unmounting.
    def _spinner_widget(self) -> Static | None:
        try:
            return self.query_one("#spinner", Static)
        except Exception:
            return None

    def set_spinner(self, text: str) -> None:
        """Show a transient status line. An empty *text* hides the slot."""
        w = self._spinner_widget()
        if w is None:
            return
        if not text:
            w.update("")
            w.add_class("hidden")
            return
        w.remove_class("hidden")
        w.update(Text(text, style=f"bold {self.palette.accent}"))

    def clear_spinner(self) -> None:
        self.set_spinner("")

    # ---- live reasoning line ---------------------------------------------
    def _thought_widget(self) -> Static | None:
        try:
            return self.query_one("#thought", Static)
        except Exception:
            return None

    # ---- live state row ---------------------------------------------------
    #
    # The state word belongs IN the chat, as a row of it. Docking a strip to
    # the pane's edge — top or bottom — pinned it to one row above the prompt
    # box whatever was happening, which is the placement the operator asked to
    # be rid of three times. So the row is a real transcript block: written when
    # a turn starts, rewritten in place as the work moves (thinking → running a
    # tool → retrying → compacting), and removed when the turn ends. It scrolls
    # with the conversation because it *is* the conversation's newest line.
    #
    # `replace_last` is the primitive for that: the log is append-only, and it
    # rebuilds from `_blocks` minus the last entry, which is the same path a
    # resize reflow takes.

    def live_state(self, text: str, *, phase: float = 0.0,
                   warn: bool = False) -> None:
        """Show *text* as the chat's newest row, replacing the previous one.

        The row is tracked by its own line index rather than by "the last
        block". `replace_last` pops whatever was written last — which stopped
        being this row as soon as the reasoning block started going into the
        transcript too, so the status line ate the THINKING header and the
        reasoning was re-appended below it. Two headers, one thought, and the
        duplicate the operator reported.
        """
        from .renderers import live_state_row
        block = live_state_row(text, self.palette, glow=phase, warn=warn)
        log = self.query_one("#transcript", RainRichLog)
        if self._live_line is None:
            first = self.write_block(block)
            if first is not None and first >= 0:
                self._live_line = first
        else:
            moved = log.patch_line(self._live_line, block)
            self._live_line = moved if moved >= 0 else self._live_line

    def live_state_done(self) -> None:
        """Drop the live row: the turn is over and the transcript speaks for it."""
        line = self._live_line
        self._live_line = None
        if line is None:
            return
        try:
            self.query_one("#transcript", RainRichLog).replace_line(line, "")
            self.query_one("#transcript", RainRichLog).remove_block(line)
        except Exception:
            pass

    #: One gradient step per animation tick. Fast enough that the light reads
    #: as travelling rather than blinking; the same clock the cursor uses.
    GLOW_STEP = 0.05

    def set_reasoning(self, text: str) -> None:
        """Draw the in-flight reasoning as the transcript's own newest block.

        Not a slot docked over the composer. The reasoning used to live in a
        band above the prompt box, which put the one thing the operator was
        watching furthest from where they were looking, and made the turn read
        as chrome rather than as the conversation. It is now the next block in
        the chat, rewritten in place as deltas arrive, so it sits under the
        prompt that caused it and above the answer it produces.

        The glow advances on the animation clock while the text stands still,
        so a slow think is visibly alive rather than a frozen frame.

        The block is rebuilt each time, which reflows the transcript — that
        cost is why `_reason_key` exists: an identical text with an identical
        phase is skipped, so the common case (a delta that changed nothing)
        does no work.
        """
        self._reason_text = text
        w = self._thought_widget()
        if w is not None:
            # The old docked slot stays mounted and hidden; unwiring its three
            # callers is a bigger change than leaving a no-op surface.
            w.add_class("hidden")
            w.update("")
        log = self.query_one("#transcript", RainRichLog)
        if not text.strip():
            self.clear_reasoning()
            return
        # One blank row between the prompt and the reasoning. The prompt block
        # is filled and the thinking header is flush, which made them read as
        # one object; the gap separates "what I asked" from "what it thought".
        if self._reason_line is None:
            self.write_block(Text(""))
        from .renderers import reasoning_panel
        block = reasoning_panel(text, self.palette, expanded=True,
                                live=True, phase=self.phase)
        if self._reason_line is None:
            first = self.write_block(block)
            if first is not None and first >= 0:
                self._reason_line = first
        else:
            moved = log.patch_line(self._reason_line, block)
            self._reason_line = moved if moved >= 0 else self._reason_line

    def tick_live(self) -> None:
        """Advance the glow so a silent think still shows motion."""
        if not self._reason_text:
            return
        self.phase = (self.phase + self.GLOW_STEP) % 1.0
        self.set_reasoning(self._reason_text)

    @property
    def reason_line(self) -> int | None:
        """Which transcript row the live reasoning occupies, or None.

        Read at commit time so the finished panel replaces that block rather
        than being written beside it.
        """
        return self._reason_line

    def clear_reasoning(self) -> None:
        self._reason_text = ""
        self._reason_line = None
        w = self._thought_widget()
        if w is not None:
            w.update("")
            w.add_class("hidden")

    def flash_cursor(self) -> None:
        self._cursor_on = not self._cursor_on
        # Advance the live-text gradient on the same 0.55s clock the cursor
        # blinks on. One timer for both keeps the light and the caret in step,
        # and the app only has to repaint the slot once per tick.
        self.phase = (self.phase + 0.12) % 1.0


class SessionTabs(Static):
    """The session tab strip, under the title row.

    Reference shows a row of open sessions with a trailing ``+``: each tab is a
    title, the active one is marked, and the last cell is the affordance for a
    new one. This is a *display* of the sessions that exist on disk — switching
    is still ``/load``, because a tab that loaded a session without the rest of
    the switch (client rebuild, transcript replay) would be a half-switch, and
    the reference's own tabs are backed by processes this harness does not have.

    Hidden entirely when there are no sessions, so a fresh install does not
    carry an empty strip.
    """

    DEFAULT_CSS = """
    SessionTabs {
        height: 1;
        width: 100%;
        background: $background;
        color: $text;
        display: none;
    }
    SessionTabs.has-tabs { display: block; }
    """

    def __init__(self, palette: Palette, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        self.titles: list[str] = []
        self.active: int = -1

    def set_tabs(self, titles: list[str], active: int = -1) -> None:
        self.titles = titles[:8]
        self.active = active
        # Toggle the class explicitly in both directions. `set_class(cond,
        # name)` reads as "add when true", and when the widget is still
        # un-laid-out a stale `display: none` makes its box 0x0 — the strip
        # then renders its text but occupies no rows, so it never appears.
        if self.titles:
            self.add_class("has-tabs")
        else:
            self.remove_class("has-tabs")
        self.refresh(layout=True)

    def render(self) -> Text:
        p = self.palette
        t = Text(no_wrap=True)
        if not self.titles:
            return t
        width = self.size.width or 100
        # One trailing cell for the "+" affordance, so it never overflows.
        budget = width - 4
        used = 0
        for i, title in enumerate(self.titles):
            label = _fit_label(title, 18)
            cell = len(label) + 2
            if used + cell > budget:
                break
            used += cell
            style = (f"bold {p.accent}" if i == self.active else p.dim)
            t.append(" " if i == 0 else "  ", style=p.dim)
            t.append(label, style=style)
        t.append("   +", style=p.dim)
        return t


def _fit_label(text: str, width: int) -> str:
    """*text* clipped to *width* cells with an ellipsis when it had to be cut."""
    text = (text or "").strip()
    if len(text) <= width:
        return text
    return text[: width - 1] + "…" if width > 1 else "…"


def _compact_count(n: int) -> str:
    """A token count in the reference's short form: ``7.6K``, ``1.2M``, ``950``.

    The gauge in the rail has its own ``_fmt_k`` (``7.6k``, lower case, no dot
    after a whole number). This is the footer's spelling — the reference writes
    the context share as `~ 7.6K (1%)`, so the unit is capitalised here and the
    two are kept apart rather than moving a shared helper for one caller.
    """
    n = max(0, int(n))
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


class HeaderBar(Static):
    """The top row: the session this shell is, what it is pointed at, and
    whether it is free.

    Two rows, not one: the title row — session name, mode, version and
    directory at the left, the state pill at the right — and under it the
    session strip, which lists the session being typed into and the ones saved
    on disk. It is chrome, so it is quiet: colour only in the pill and the
    active session chip, the two things that change while the shell runs.

    The rule under the strip is a CSS ``border-bottom``, not a third rendered
    row. The box is three rows and the border takes one, leaving a two-row
    content box; the rule is part of the border so it costs no content row.
    The earlier version drew the rule as a third row *and* kept the border, so
    the strip was the fourth thing placed in a two-row box and Textual clipped
    it — the tab strip had data and nowhere to draw it.

    The directory is shed first when the row is too narrow for all of it: the
    model is what the session is doing the work with, and the name is what the
    shell is. If the row still does not fit, the middle drops entirely and the
    pill keeps its place at the right edge, because "busy" or "ready" is the
    fact that must never be scrolled off.
    """

    DEFAULT_CSS = """
    HeaderBar {
        /* One row, not two. The session strip was a second line under the
           title, and with a rule under that the header cost three rows of a
           thirty-row terminal — a tenth of the screen before the transcript
           started. The session name is already on this row, so the strip was
           repeating it; what it added (the saved list, ``+ new``) is a
           release-the-mouse fact, not something worth a permanent line. */
        /* Two: ONE content row plus the hairline. `height: 1` with a
           `border-bottom` leaves zero content rows, so the title vanished and
           the header was an empty rule — the border counts against the height
           it is given, not on top of it. */
        height: 2;
        padding: 0 1;
        /* The page, not a band. The header used to be a filled slab, and with
           the strip and the footer also filled the screen was three blocks of
           chrome around two lines of transcript. Claude Code's top line is
           bare: a name, a fact or two, a state — no fill, and one hairline
           under it that says where the chrome stops. That hairline is the
           border, and it is all the separation the row needs. */
        background: $background;
        border-bottom: solid $secondary 40%;
    }
    """

    def __init__(self, palette: Palette, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        self.model = ""
        self.cwd = ""
        self.version = ""
        #: The vendor label (e.g. "Numes"), set from the route by the app. Not
        #: the model id: that is on the footer.
        self.provider = ""
        #: The session's name — the working directory's name, or the mode when
        #: there is nothing better. This is the left-hand label; the reference
        #: puts the session's identity first because that is the one fact that
        #: stays fixed for the whole session.
        self.session = ""
        #: The agent/mode label, shown after the session name when there is
        #: room. The mode is what the agent may do, so it is a session fact.
        self.mode = ""
        #: "ready", "busy" or "error" — the state pill at the right.
        self.state = "ready"
        self.state_note = ""
        self._phase = 0.0
        #: Open sessions shown in the strip under the title row, and which one
        #: is active. Empty means the strip is omitted and the header is two
        #: rows, which is the state on a fresh install.
        self.titles: list[str] = []
        self.active: int = -1

    def set_model(self, model: str) -> None:
        self.model = model
        self.update(self.render())

    def set_cwd(self, cwd: str) -> None:
        self.cwd = cwd
        self.update(self.render())

    def set_provider(self, label: str) -> None:
        """Which vendor this session is routed through.

        Not the model id — that is on the footer, live. The provider is the one
        identity fact the footer does not carry, and it is what the splash line
        said before it was folded into this row.
        """
        self.provider = label
        self.update(self.render())

    def set_version(self, version: str) -> None:
        self.version = version
        self.update(self.render())

    def set_session(self, session: str = "", mode: str = "") -> None:
        """Name the session and the mode it runs in. Both are optional: an
        empty session falls back to the mode label, and an empty mode is not
        drawn at all."""
        self.session = session
        self.mode = mode
        self.update(self.render())

    def set_state(self, state: str, note: str = "") -> None:
        """*state* is "ready", "busy" or "error"; *note* replaces the word."""
        self.state = state
        self.state_note = note
        self.update(self.render())

    def tick(self) -> None:
        """Advance the gradient phase. Only a busy state has anything moving."""
        if self.state != "busy":
            return
        self._phase = (self._phase + 0.06) % 1.0
        self.update(self.render())

    def _pill_bg(self):
        """The pill's fill: the palette background lifted a shade.

        One fill for every state, so the pill is the same object whether the
        session is ready or busy — only its ink changes. The lift is what makes
        it read as a block rather than as coloured text.

        ``Palette.bg`` is a hex *string*, not a Rich colour, so it is parsed
        here before it can be lifted. ``Color.parse`` returns a color whose
        components are only reachable through ``get_truecolor()`` — reading
        ``.red`` off it raises, which is why the lift asks for the triplet.
        The step is larger than the tool cards' (+14): the default palette's
        background is pure black, where a +14 lift is indistinguishable from
        the background, and the state block is the one element on the header
        that must be seen at a glance.
        """
        from rich.color import Color as RichColor

        try:
            r, g, b = RichColor.parse(self.palette.bg).get_truecolor()
            lift = tuple(min(255, c + 40) for c in (r, g, b))
            return RichColor.from_rgb(*lift)
        except Exception:
            return self.palette.bg

    def _state_pill(self) -> Text:
        """The state word, in the one place it is allowed to appear.

        It used to be drawn here *and* on the strip above the composer — one
        "◉ Ready" at the top of the screen and one "● Idle" two rows above the
        prompt, which is one fact said twice. The strip is where it lives now,
        because that is the row the operator's eye is on while typing, and the
        state is the fact that changes as they work. This method is kept so the
        header can still be asked what the session's state is (``set_state``
        feeds the strip), but the row no longer paints it.
        """
        p = self.palette
        if self.state == "error":
            return Text("●", style=f"bold {p.red}")
        if self.state == "busy":
            return Text("●", style=f"bold {p.accent}")
        return Text("●", style=p.dim)

    def render_row(self) -> Text:
        p = self.palette
        width = self.size.width or 100
        # No state word here. It is on the strip above the composer, which is
        # the row the operator is looking at while they work; painting it here
        # as well printed one fact twice, at the two ends of the screen.
        right = Text(no_wrap=True)
        sep = "  ·  "
        gap = "  "
        budget = width - 2  # the bar's own horizontal padding

        # Build the left cluster as ordered parts so the *least* important can
        # be shed when the row is tight. The session name is first and is never
        # shed — it is what the row is for. The version is provenance and goes
        # first; the mode label goes next.
        # The product, not the directory. This row used to open with the
        # working directory's name, which the operator's shell prompt already
        # says and which meant nothing about the program they were in. It now
        # reads `Lanthorn v1.0.0`, the identity the splash carried, so the top
        # of the screen says which program this is and the session name moved
        # to the strip under it.
        left_parts: list[tuple[str, str, str]] = [
            ("name", "Lanthorn", f"bold {p.primary}"),
        ]
        # No mode label. The mode is a footer fact and was printed here as
        # well; the header's job is identity — which session, where — and the
        # state word lives on the strip. Three copies of two facts was the
        # clutter this restyle is answering.
        if self.version:
            left_parts.append(("version", f"v{self.version}", p.dim))

        # The model is the middle: what the session is doing the work with.
        # The directory follows it when there is room.
        # The model is deliberately NOT here. It was printed on the header,
        # the status strip and the footer at once — three copies of one fact.
        # It now lives once, in the prompt box, in gradient blue.
        mid_parts: list[tuple[str, str, str]] = []
        if self.provider:
            mid_parts.append(("provider", self.provider, p.primary))
        if self.cwd:
            # No folder emoji. It was the only pictograph on an otherwise
            # monochrome row and it rendered two cells wide on some terminals,
            # which shifted the state pill. The path itself says what it is.
            mid_parts.append(("cwd", self.cwd, p.dim))

        def build_left() -> Text:
            t = Text(no_wrap=True)
            # The reference's title row is `OC│ Session title`: a short brand
            # mark, a thin rule, then the session name. It reads as a window
            # title rather than a status line, which is what makes the top row
            # feel like chrome instead of another data row.
            # A bare glyph, then the session name. The old mark was two
            # letters of a name that is already in the transcript's first line
            # and in the terminal's own title; one character is enough to say
            # "window" without spelling the product at the top of every screen.
            # Two cells, matching `PromptInput.PROMPT`, so the first column of
            # the header and the first column of the composer agree.
            t.append("✦ ", style=f"bold {p.accent}")
            for n, (_k, text, style) in enumerate(left_parts):
                if n:
                    t.append("  ", style=p.dim)
                t.append(text, style=style)
            return t

        def build_mid() -> Text:
            t = Text(no_wrap=True)
            for n, (_k, text, style) in enumerate(mid_parts):
                t.append(sep if n else gap, style=p.dim)
                t.append(text, style=style)
            return t

        left = build_left()
        mid = build_mid()
        need = lambda: left.cell_len + mid.cell_len + len(gap) + right.cell_len

        # Shed in priority order: the directory, then the version, then the
        # mode label. The name is the floor: it is what the row is for. Each
        # shed is a single pop and a rebuild, so the row is measured exactly
        # rather than approximated.
        for wanted in ("cwd", "version", "mode", "model"):
            if need() <= budget:
                break
            if wanted in ("cwd", "model"):
                mid_parts[:] = [mp for mp in mid_parts if mp[0] != wanted]
                mid = build_mid()
            else:
                left_parts[:] = [lp for lp in left_parts if lp[0] != wanted]
                left = build_left()

        # If it still does not fit, the session name is the only elastic part.
        # The mode label is what said what the shell may do; it is on the
        # footer, so losing it here costs nothing and losing the name does.
        row = Text(no_wrap=True)
        if need() > budget:
            room = budget - (left.cell_len - len(left_parts[0][1])) - len(gap) \
                - right.cell_len
            room = max(4, room)
            if len(left_parts[0][1]) > room:
                left_parts[0] = ("name", left_parts[0][1][:room], left_parts[0][2])
                left = build_left()
        row.append_text(left)
        row.append_text(mid)
        if right.cell_len:
            if row.cell_len + len(gap) + right.cell_len <= budget:
                row.append(" " * max(len(gap),
                                     budget - row.cell_len - right.cell_len),
                           style=p.dim)
            else:
                row.append(" " * len(gap), style=p.dim)
            row.append_text(right)
        return row

    def render(self) -> Group:
        """Title row, then the session strip — edge to edge.

        The widget's own ``border-bottom`` is the rule, so one is not drawn
        again here. That matters for height: the box is three rows, the border
        takes one, and the content box is therefore two. The earlier version
        emitted a blank spacer, the title, the strip and a rule — three or four
        rows into a two-row box — so Textual clipped everything after the title
        and the strip never appeared. That is why the tab strip looked like it
        had no data: it had the data and no row to draw it in.

        The strip is always present now, including on a fresh install, because
        the open session is a fact worth showing and a trailing ``+ new`` says
        where sessions come from. With nothing saved the second row carries the
        hint instead of a silent blank.
        """
        return self.render_row()

    def render_tabs(self) -> Text:
        """The session strip: the open session, what is saved, then ``+ new``.

        The open session is always the first chip and is always accented: it is
        the one the operator is typing into, and it is *not* necessarily on
        disk yet, so it cannot come from the listing. Saved sessions follow in
        the listing's own order (newest first) and are dim, because a saved
        session is history rather than something the shell is pointed at. The
        trailing ``+ new`` is an affordance, not a key binding: the way to add
        one is ``/save``, which the hint names when nothing is saved.
        """
        p = self.palette
        t = Text(no_wrap=True)
        width = self.size.width or 100
        budget = max(10, width - 4)
        used = 0

        # The open session first. `self.session` is already the left-hand label
        # on the title row, but the strip is where sessions are listed, so it
        # belongs here too — and this is the chip that survives when the
        # listing is empty.
        current = _fit_label(self.session or "session", 18)
        t.append(" ", style=p.dim)
        t.append(current, style=f"bold {p.accent}")
        used += len(current) + 2

        if not self.titles:
            # Nothing on disk. Say so rather than painting an empty row: the
            # operator asked where their sessions were, and "none yet, here is
            # the command" is the honest answer. The trailing affordance is
            # held back from the hint's budget so ``+ new`` survives at every
            # width — an empty strip with no affordance is the state this is
            # fixing. The gap is appended before clipping because ``_fit_label``
            # strips, and folding leading spaces into the label ran the hint
            # into the session chip.
            hint = "no saved sessions — /save to create one"
            room = budget - used - 3 - 10
            if room > 12:
                t.append("   ", style=p.dim)
                t.append(_fit_label(hint, room), style=p.dim)
            # Hold back enough that the trailing ``+ new`` still passes the
            # ``used + 9 <= budget`` test below: an empty strip with no
            # affordance is exactly the state this change exists to end.
            used = budget - 10
        else:
            for title in self.titles[:8]:
                label = _fit_label(title, 18)
                cell = len(label) + 2
                if used + cell > budget:
                    break
                used += cell
                t.append("  ", style=p.dim)
                t.append(label, style=p.dim)

        if used + 9 <= budget:
            t.append("   + new", style=p.dim)
        return t

    def set_tabs(self, titles: list[str], active: int = -1) -> None:
        """Record the saved sessions and repaint. Read-only — see SessionTabs."""
        self.titles = list(titles or [])[:8]
        self.active = active
        self.refresh_row()

    def refresh_row(self) -> None:
        self.update(self.render())

    def on_mount(self) -> None:
        self.update(self.render())

    def on_resize(self) -> None:
        self.update(self.render())

    def apply_palette(self, palette: Palette) -> None:
        self.palette = palette
        self.update(self.render())


#: Modes whose label is drawn as a gradient. These are the modes that run
#: unattended: the sweep is a standing warning that this shell will act
#: without asking, and it is the reason the colour is a *mode* colour rather
#: than a palette one — it means the same thing in every theme.
SPECIAL_MODES = frozenset({"auto", "auto-run", "danger", "uncensored", "blackhat"})


class ActivityStrip(Static):
    """The session status line: what is happening and on what, in one row.

    This is the *only* row of live session facts on the screen. It used to
    share them with the footer: the strip carried the idle dot and the mode
    while the footer carried the mode, the model, the effort and the scope
    badge, so a third of the screen was one fact printed twice. The
    consolidation puts the whole set — state, mode, effort, model, tokens and
    the scope guard — on this one row, directly above the composer where the
    operator's eye already is, and the footer keeps only what is not a fact
    about the session: the key hints on the left and the copy note when one is
    showing.

    That is also why the row is drawn as a filled *panel* rather than as bare
    text: it is the reference's status block, a single slab that groups the
    facts, and the block is what makes it read as chrome attached to the
    composer instead of as the transcript's last line.
    """

    DEFAULT_CSS = """
    ActivityStrip {
        height: 1;
        padding: 0 1;
        /* A slab, not the page. The facts on this row are the session's
           definition, and a block under the transcript is what separates them
           from the prose without a rule or a label. `auto 12%` rather than a
           palette field so it tracks the registered theme like every other
           surface — this is the one place the class cannot name a hex. */
        background: $panel;
    }
    """

    def __init__(self, palette: Palette, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        self.mode = "auto"
        self.busy = False
        self.activity = "idle"
        self.tok_in = 0
        self.tok_out = 0
        #: Session facts shown to the right of the state. Set by the app.
        self.model = ""
        self.effort = ""
        self.scope_text = ""
        self.scope_ok = True
        #: The two stacking switches. Shown as badges when on, because a mode
        #: that silently bypasses the permission gate is the last thing that
        #: should be invisible.
        self.ultracode = False
        self.bypass = False
        #: Tokens used as a share of the window, set from the footer's own
        #: reading. `context_used`/`context_total` are where the numbers come
        #: from; this row is where they are drawn now that the footer is key
        #: hints only.
        self.context_used = 0
        self.context_total = 0
        self._frame = 0
        self._hold = ""

    # ---- setters ----------------------------------------------------------
    def set_activity(self, activity: str, busy: bool = False) -> None:
        self.activity = activity
        self.busy = busy
        # Shown only while something is happening. The operator asked for the
        # state to appear in the chat "every time it thinks", not to be a
        # permanent row — an idle strip is a banner, and a banner at rest is
        # the thing this move exists to remove. Hidden rather than emptied so
        # the row it occupied collapses instead of leaving a blank line.
        self.set_class(not busy, "hidden")
        self.refresh()

    def set_tokens(self, tok_in: int, tok_out: int) -> None:
        self.tok_in = max(0, int(tok_in))
        self.tok_out = max(0, int(tok_out))
        self.refresh()

    def tick(self) -> None:
        """Advance the spinner frame. Driven by the app's fast status tick."""
        if self.busy:
            self._frame += 1
            self.refresh()

    def apply_palette(self, palette: Palette) -> None:
        self.palette = palette
        self.refresh()

    # ---- rendering --------------------------------------------------------
    def _verb(self) -> str:
        """The left-hand label, in the agent's own words.

        "thinking", "coding", "retrying 2/5", "awaiting permission: bash" — the
        strip never invents a state the backend is not in, it only capitalises
        the first letter for display.
        """
        word = (self.activity or "idle").strip()
        return word[:1].upper() + word[1:]

    def render(self) -> Text:
        """The live state, one row: what the agent is doing, and what it spent.

        Deliberately narrow. This row used to repeat the footer: the mode, the
        model, the effort level, the scope badge and the token totals were all
        printed here *and* under the composer, so five facts appeared twice on
        two adjacent rows. They are session facts and they belong once, in the
        status bar under the composer; what is left here is the one thing the
        footer cannot show — motion. The state word is the part that changes
        while the operator waits, and the strip's job is to be the row their
        eye can flick to without reading a table.
        """
        p = self.palette
        row = Text(no_wrap=True)
        if self.busy:
            from .renderers import SPINNER_FRAMES
            spin = SPINNER_FRAMES[self._frame % len(SPINNER_FRAMES)]
            row.append(f"{spin} ", style=f"bold {p.accent}")
            row.append(self._verb(), style=f"bold {p.accent}")
        else:
            row.append("● ", style=p.dim)
            row.append(self._verb(), style=p.dim)
        # The two stacking switches. A mode that silently bypasses the
        # permission gate is the last thing that should be invisible, and this
        # row is where the operator's eye already is while typing.
        if self.ultracode:
            row.append(" · ", style=p.dim)
            row.append("uc:on", style=f"bold {p.command}")
        if self.bypass:
            row.append(" · ", style=p.dim)
            row.append("bypass:on", style=f"bold {p.red}")
        if self.tok_in or self.tok_out:
            row.append("  ", style=p.dim)
            self._tokens(row, p)
        return row

    def _tokens(self, row: Text, p: Palette) -> None:
        """`↑ 12.4k  ↓ 3.1k` — the session's running totals."""
        row.append("↑ ", style=p.dim)
        row.append(_compact_count(self.tok_in), style=p.primary)
        row.append(" ↓ ", style=p.dim)
        row.append(_compact_count(self.tok_out), style=p.primary)


class StatusBar(Static):
    """The footer under the prompt: the keys, and any acknowledgement.

    One row. It used to carry a second copy of the session facts — mode, model,
    effort, context share, tokens, scope — on top of the row above the composer
    that already carried them, so a third of the screen was the same facts
    printed twice, one above the prompt and one below it. The facts now live
    on :class:`ActivityStrip` alone, and this bar keeps the two things that are
    *not* facts about the session:

    * the key hints, right-aligned the way a shell's help line is;
    * the transient acknowledgement (``copied 12 chars``), which is the only
      feedback the copy action has and must have somewhere to go.

    It keeps its name and its public setters. Everything that used to set a
    fact here still does — and every one of those setters forwards the fact to
    the strip, which is what makes the consolidation safe: the app has thirty
    call sites on this class and none of them had to change.
    """

    DEFAULT_CSS = """
    StatusBar {
        height: 1;
        padding: 0 1;
        /* The same slab as the strip above the composer, so the two read as
           one status block around the prompt rather than as two separate
           bars. */
        background: $panel;
        color: $secondary;
    }
    """

    #: How long a "copied 12 chars" acknowledgement stays in the footer before
    #: the idle readout returns. The copy itself is instant; the footer is the
    #: only feedback there is for it, so it has to be up long enough to read.
    NOTE_SECONDS = 2.5

    def __init__(self, palette: Palette, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        self.model = "?"
        self.input_tokens = 0
        self.output_tokens = 0
        self.cost = 0.0
        self.turns = 0
        self.iterations = 0
        self.activity = "idle"
        self.started = time.monotonic()
        self.busy = False
        self._verb_index = 0
        #: Session name, shown in the first row. Set by the app once the
        #: config is known; the directory's name is the sensible default.
        self.session = ""
        self.cwd = ""
        self.branch = ""
        self.mode = "auto"
        #: The model this shell will call. Set by the app; shown beside the
        #: mode in the footer.
        self.model = ""
        #: The `/effort` level this session runs at, or "" for none. Set by the
        #: app from ``cfg.reasoning_effort``; the reference shows it as a bare
        #: word after the model, so the footer does the same.
        self.effort = ""
        #: The most recent prompt size and the window it counts against, for
        #: the reference's `~ 7.6K (1%)` reading. Zero until a call reports
        #: usage, which is why the share is omitted rather than shown as 0%.
        self.context_used = 0
        self.context_total = 0
        #: Session totals, moved here from the telemetry rail: what has gone in
        #: and what has come back, over the whole session.
        self.session_in = 0
        self.session_out = 0
        #: Scope badge and whether the guard is armed. A security fact, so it
        #: is never the field the footer sheds.
        self.scope_text = "off"
        self.scope_ok = True
        self.unsafe = False
        #: A short-lived acknowledgement ("copied 12 chars") and the clock time
        #: it expires at. Shown instead of the idle readout until then.
        self._note = ""
        self._note_until = 0.0
        #: True while history is being compacted. The verb spinner must not
        #: overwrite the readout then — "compacting context" is the one thing
        #: worth saying, and it used to be replaced by "Pondering…" within a
        #: third of a second.
        self.hold = False
        self._compact_frame = 0
        #: The live row's words, so the frame tick can redraw it with a new
        #: wheel glyph and a new glow phase without a new activity message.
        self._live_body = ""
        self._live_warn = False
        #: Frame of the busy spinner. Advanced by the app's fast tick, not by
        #: the verb rotation: the wheel has to keep turning while a silent turn
        #: is waiting on the upstream, or the bar looks frozen for as long as
        #: the request takes.
        self._spin_frame = 0
        #: Position of the mode label's gradient, advanced by the fast tick so
        #: the sweep moves even while the session is idle: a special mode is
        #: always in effect, so its label always reads as live.
        self._mode_phase = 0.0
        #: Tokens per second over the last one-second window, or 0.0 when no
        #: reading applies. Fed by the app's status tick (which already
        #: measures the token delta for the waveform), so this is the same
        #: number under its own name rather than a second measurement. It is
        #: a *live* rate, not an average: `session.tps` in the reference, and
        #: it is only drawn while the session is busy.
        self.rate = 0.0

    # ---- setters ----------------------------------------------------------
    def set_rate(self, rate: float) -> None:
        """Set the live tokens-per-second reading from the status tick."""
        self.rate = max(0.0, float(rate))
        self.render_bar()

    def set_activity(self, activity: str, busy: bool = False,
                     hold: bool = False) -> None:
        self.activity = activity
        self.busy = busy
        self.hold = hold
        if not busy:
            self._note = ""
        self.render_bar()
        # The live state goes into the CHAT as its newest row, not onto a
        # docked strip. One source (this call), one place on screen (the
        # transcript), so the two can never disagree about what is happening.
        # While busy the row is rewritten in place as the work moves; when the
        # turn ends it is removed, because the transcript then speaks for it.
        try:
            pane = self.app.query_one(ChatPane)
        except Exception:
            pane = None
        if pane is not None:
            if not busy:
                self._live_body = ""
            if busy:
                from .renderers import SPINNER_FRAMES
                glyph = (SPINNER_FRAMES[self._spin_frame % len(SPINNER_FRAMES)]
                         if SPINNER_FRAMES else "⠋")
                word = activity[:1].upper() + activity[1:]
                counts = ""
                # "retrying" is the one state that is bad news rather than
                # progress, so its light runs red; everything else sweeps the
                # palette's own accent.
                # The counts ride WITH the state word rather than in their own
                # field: `⠸ Thinking ↑ 6.0K ↓ 201` is one reading, and two
                # fields printed the same numbers twice on one line.
                counts = ""
                if self.session_in or self.session_out:
                    counts = (f"  ↑ {_compact_count(self.session_in)}"
                              f" ↓ {_compact_count(self.session_out)}")
                # The live state is a FOOTER fact, not a transcript row. It
                # used to be written above the composer as the chat's newest
                # line, which put a moving row in the one place the operator
                # was not reading; the footer already carries the token counts
                # it needs, so `⠸ Thinking ↑ 6.0K ↓ 201` is one line that was
                # already there saying what is happening. The transcript keeps
                # the THINKING block and the answer; the footer says "now".
                self._live_body = f"{word}{counts}"
                self._live_warn = activity.startswith("retry")
                self.render_bar()
            else:
                self._live_body = ""
                self.render_bar()
                pane.live_state_done()
        # The header's state word follows the same source, so there is one
        # place that decides whether this shell is working and two places
        # that show it.
        try:
            header = self.app.query_one(HeaderBar)
        except Exception:
            return
        header.set_state("busy" if busy else "ready", activity if busy else "")

    def note(self, text: str) -> None:
        """Show *text* in the footer for :data:`NOTE_SECONDS`, then revert."""
        self._note = text
        self._note_until = time.monotonic() + self.NOTE_SECONDS
        self.render_bar()

    def set_session(self, session: str = "", cwd: str = "",
                    branch: str = "") -> None:
        if session:
            self.session = session
        self.cwd = cwd
        self.branch = branch
        self.render_bar()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.render_bar()

    def set_scope(self, text: str, ok: bool) -> None:
        self.scope_text = text
        self.scope_ok = ok
        self.render_bar()

    def set_context(self, used: int, total: int = 0,
                    tok_in: int | None = None,
                    tok_out: int | None = None) -> None:
        """Record the last prompt size and its window for the footer share.

        *tok_in*/*tok_out* are the session's running totals, which used to live
        in the telemetry rail. They are optional so a caller that only has the
        context reading (``/compact`` dropping it to zero) can say so without
        touching the totals.
        """
        self.context_used = max(0, int(used))
        if total:
            self.context_total = max(0, int(total))
        if tok_in is not None:
            self.session_in = max(0, int(tok_in))
        if tok_out is not None:
            self.session_out = max(0, int(tok_out))
        self.render_bar()

    def set_effort(self, level: str | None) -> None:
        """Record the `/effort` level; ``None``/"" hides it from the strip."""
        self.effort = str(level or "")
        self.render_bar()

    def tick_compaction(self) -> None:
        """Advance the compaction spinner in the bar."""
        self._compact_frame += 1
        self.render_bar()

    def tick_verb(self, verbs: list[str]) -> None:
        if self.busy:
            self._verb_index = (self._verb_index + 1) % len(verbs)
            self.activity = verbs[self._verb_index]

    def tick_spin(self) -> None:
        """Advance the busy spinner one frame.

        Cheap when idle: no repaint is queued unless something is moving. The
        frame is counted rather than derived from the clock so the animation is
        purely additive — the same reason the boot emblem takes its time as a
        parameter — and it stays smooth when the bar is repainted for other
        reasons (a token delta, a tool activity) between ticks.
        """
        if self._note and time.monotonic() >= self._note_until:
            self._note = ""
            self.render_bar()
            return
        if self.mode in SPECIAL_MODES:
            self._mode_phase = (self._mode_phase + 0.04) % 1.0
            moving = True
        else:
            moving = False
        if not self.busy or self.hold:
            if moving:
                self.render_bar()
            return
        self._spin_frame += 1
        self.render_bar()
        # The footer is already repainted above by `render_bar`; nothing else
        # needs a nudge. The live row used to be a transcript block rewritten
        # here on every frame, which is what `_live_body` now feeds into
        # `bar_text` instead.

    # ---- rendering --------------------------------------------------------
    def mode_line(self) -> str:
        """The second row's mode text: what the current mode does."""
        from ..config import MODES
        m = MODES.get(self.mode, {})
        label = str(m.get("label", self.mode.upper())).lower()
        blurb = m.get("blurb") or "gated tools ask before they run"
        return f"{label} mode · {blurb}"

    def render_bar(self) -> None:
        """Draw the footer row: the session's facts, then the keys.

        Quiet on purpose. The footer is the one piece of chrome on screen the
        whole time, so it is one grey line under the prompt, not a status
        plate: no alarm colours except the ones that are safety facts (sandbox
        off, scope lost), and the model in the one accent the chrome is allowed
        because it is the operator's own choice and this is the single place it
        is stated.
        """
        self.update(self.bar_text())

    def bar_text(self) -> Text:
        """The footer row, built but not drawn.

        Separate from :meth:`render_bar` so the row can be read — and measured
        against the bar's width — without painting it.

        The order is the reference's own status line: what kind of work this is
        (``Build`` → here the *mode*), the model, the effort, the context
        share, the live activity, the rate, and the guard — then the key hints,
        right-aligned the way a shell's help line sits under the cursor.

        Everything the session *is* lives here and nowhere else. The strip above
        the composer carries only the state word and the totals, which change
        while a turn runs; the mode, model, effort and scope badge are facts
        that do not move, and they used to be printed on both rows.
        """
        p = self.palette
        from ..config import MODES

        m = MODES.get(self.mode, {})
        # Inside the left cluster a middle dot separates facts — `Build ·
        # Nemotron 3 Ultra · high` — and the left cluster to the key hints is
        # a bigger break, so it keeps the thin rule.
        sep = (" · ", p.dim)
        bar_sep = ("  │  ", p.dim)
        label = str(m.get("label", self.mode.upper())).lower()

        # The head is built as separate segments so it can be fitted by
        # measurement: a row wider than the bar has its right-aligned tail
        # painted straight over the last segment, since the padding between
        # them clamps to zero.
        head: list[tuple[str, Text]] = []

        # 1. Mode.
        head.append(("mode", self.mode_text(label)))

        # 2. Model: the route the session is working through, in the composer's
        #    blue ramp. Painted as a fixed sweep rather than an animated one —
        #    the footer repaints on activity, not on its own clock, so a phase
        #    here would only move when something else already redrew the row.
        if self.model:
            model = Text(no_wrap=True)
            model.append_text(gradient.paint(
                self.model, gradient.MODEL_GRADIENT,
                period=max(24, len(self.model)), style="bold"))
            head.append(("model", model))

        # 3. Effort, when `/effort` has set one. A bare word, as the reference
        #    prints it: a setting, not a reading.
        if self.effort:
            effort = Text(no_wrap=True)
            effort.append(self.effort, style=p.dim)
            head.append(("effort", effort))

        # 4. Context share: `~ 7.6K (1%)`. Only once a call has reported a
        #    prompt size — `~ 0 (0%)` on a shell that has not spoken to a model
        #    is a reading of nothing.
        if self.context_used > 0 and self.context_total > 0:
            pct = min(100, int(round(100 * self.context_used / self.context_total)))
            ctx = Text(no_wrap=True)
            ctx.append("~ ", style=p.dim)
            ctx.append(_compact_count(self.context_used), style=p.dim)
            ctx.append(f" ({pct}%)", style=p.dim)
            head.append(("context", ctx))

        # 5. Session tokens: `↑ 12.4k ↓ 3.1k`. Only once a call has run — a
        #    zero on a shell that has not spoken to a model is not a reading.
        #    The strip above draws the same totals while a turn runs: there the
        #    number is the point (it moves as the answer streams in), and here
        #    it is the session's own record, which is what the footer is for.
        # Not while a turn is running: the readout below carries the same two
        # numbers beside the state word, and printing them twice on one line
        # is how "↑ 12.4K ↓ 3.1K · ⠋ Coding ↑ 12.4K ↓ 3.1K" happened.
        if (self.session_in or self.session_out) and not self.busy:
            toks = Text(no_wrap=True)
            toks.append("↑ ", style=p.dim)
            toks.append(_compact_count(self.session_in), style=p.primary)
            toks.append(" ↓ ", style=p.dim)
            toks.append(_compact_count(self.session_out), style=p.primary)
            head.append(("tokens", toks))

        # 6. The live readout: what is happening now. Only while something is
        #    happening — the steady-state word is the strip's, directly above,
        #    and repeating it here printed one fact on two adjacent rows.
        readout = Text(no_wrap=True)
        if self._note and not self.busy:
            # An idle acknowledgement ("copied 12 chars") is the whole row: it
            # has nothing to compete with. While the session is WORKING it does
            # compete — hiding the state word behind a copy confirmation made a
            # busy shell read as idle, so the note is appended instead.
            readout.append(self._note, style=p.primary)
        elif self.hold:
            from .renderers import COMPACT_SPINNER
            spin = COMPACT_SPINNER[self._compact_frame % len(COMPACT_SPINNER)]
            readout.append(f"{spin} {self.activity}", style=p.primary)
        elif self.busy:
            from .renderers import SPINNER_FRAMES
            spin = SPINNER_FRAMES[self._spin_frame % len(SPINNER_FRAMES)]
            # `_live_body` is the activity word plus this session's token
            # counts, so one footer line answers both "what is it doing" and
            # "how much has it cost so far". Falls back to the bare word when
            # nothing has been counted yet.
            words = self._live_body or self.activity
            lit = f"{spin} {words}"
            # A retry is bad news, so its light runs red rather than the
            # palette's accent sweep; everything else reads as progress.
            stops = (gradient.RETRY_GRADIENT if self._live_warn
                     else gradient.LIVE_GRADIENT)
            readout.append_text(gradient.paint(
                lit, stops,
                phase=(self._spin_frame * 0.13) % 1.0,
                period=max(10, len(lit))))
            if self._note:
                readout.append("  ·  ", style=p.dim)
                readout.append(self._note, style=p.primary)
        else:
            readout = None
        if readout is not None:
            head.append(("readout", readout))

        # 7. Throughput: ⇅ 42.0 tok/s. Only while the session is working: a
        #    rate of 0.0 on an idle shell is not a reading, it is a number that
        #    means "nothing is being written", and the readout beside it
        #    already says that in words.
        if self.busy and self.rate > 0:
            rate = Text(no_wrap=True)
            rate.append("⇅ ", style=p.dim)
            rate.append(f"{self.rate:.1f}", style=f"bold {p.accent}")
            rate.append(" tok/s", style=p.dim)
            head.append(("rate", rate))

        # 8. The guard. Always drawn, and the floor when the row has to shed:
        #    a row that dropped it would be lying about the guard.
        scope = Text(no_wrap=True)
        if self.unsafe:
            scope.append("◎ Sandbox: Off", style=f"bold {p.red}")
        elif self.scope_ok:
            scope.append("◎ Scope: On", style=p.dim)
        else:
            scope.append(f"◎ Scope: {self.scope_text or 'Off'.capitalize()}",
                         style=f"bold {p.red}")
        head.append(("scope", scope))

        def join(segments: list[tuple[str, Text]]) -> Text:
            row = Text(no_wrap=True)
            for n, (_key, segment) in enumerate(segments):
                if n:
                    row.append(*sep)
                row.append_text(segment)
            return row

        def join_keys(items: tuple[tuple[str, str], ...]) -> Text:
            # `key_text` rather than `Text`: the fitted row is rebuilt on every
            # render, and a `Text` cached across those renders kept its old
            # style list and grew a separator per pass.
            row = Text(no_wrap=True)
            for n, entry in enumerate(items):
                if n:
                    row.append("  │  ", style=p.dim)
                row.append(entry[0], style=p.dim)
            return row

        # Fit by measurement. The hints give way before any fact — they are
        # conveniences the operator can also reach with /help — and then the
        # volatile readings go, the model last of the readings because it is
        # the only place it is stated. The scope badge is the floor.
        budget = (self.size.width or 200) - 2  # the bar's own horizontal padding
        shortcuts: list[tuple[str, str]] = list(self.SHORTCUTS)
        # What is happening NOW outranks every static fact except the guard:
        # a shed "⠸ Thinking ↑ 6.0K ↓ 201" leaves a busy shell looking idle,
        # which is the worst failure this row has. The rate and the context
        # share go first, then the model.
        # The readout is LAST, after the model: what is happening now outranks
        # every static fact here. A shed "⠸ Thinking ↑ 6.0K ↓ 201" leaves a
        # busy shell looking idle, which is the worst thing this row can do.
        # The shared context reading outranks the per-session totals: "how full
        # is the window" is what makes an operator run /compact, and it is one
        # number where the totals are two.
        drop_order = ("rate", "tokens", "effort", "model", "mode",
                      "context", "readout")
        while True:
            line = join(head)
            keys = join_keys(tuple(shortcuts))
            extra = (len(bar_sep[0]) + keys.cell_len) if keys.cell_len else 0
            if line.cell_len + extra <= budget:
                break
            if shortcuts:
                shortcuts.pop()
                continue
            shed = next((k for k in drop_order if any(e[0] == k for e in head)), "")
            if shed:
                head[:] = [e for e in head if e[0] != shed]
                continue
            break  # nothing left to shed: the scope badge is the floor.

        if keys.cell_len:
            line.append(*bar_sep)
            remainder = budget - line.cell_len - keys.cell_len
            if remainder > 0:
                line.append(" " * remainder)
            line.append_text(keys)
        return line

    #: The footer's shortcut row. Plain text, no emoji: these are commands to
    #: type, and the footer is the last place to teach a key you did not bind.
    #: Three entries with their own descriptions was a third of the row spent
    #: saying what `/help` already says; the row is one row and the facts that
    #: live on it (mode, context, scope) matter more than the hint. The
    #: descriptions moved into `/help`, which lists every command.
    SHORTCUTS: tuple[tuple[str, str], ...] = (
        ("/help", ""),
        ("/model", ""),
        ("/connect", ""),
    )

    def mode_text(self, label: str) -> Text:
        """The mode label. A special mode is a gradient with ⚡ icon and Title Case.

        "auto" is the one mode that changes what the agent may do without
        asking, so it is the one that gets the sweep — a colour that means
        "this shell is running unattended". Every other mode is a word in the
        primary colour, and the gated ones keep their red safety badges where
        they are.

        Reference design: "⚡ Auto Mode" with lightning icon and Title Case.
        """
        p = self.palette
        # Title Case for mode label per reference
        title_label = label.title()
        # Reference shows "Auto Mode" not "Auto mode"
        if title_label.endswith(" Mode"):
            text = f"⚡ {title_label}"
        else:
            text = f"⚡ {title_label} Mode"
        if self.mode in SPECIAL_MODES:
            # Gradient paint includes the ⚡ icon
            return gradient.paint(text, gradient.AUTO_GRADIENT,
                                  phase=self._mode_phase,
                                  period=max(8, len(text)), style="bold")
        # Non-special modes: plain with icon
        return Text(text, style=p.primary)

    def on_mount(self) -> None:
        self.render_bar()

    def on_resize(self) -> None:
        # Fields are shed by measured fit, so a resize changes what fits.
        self.render_bar()


class LanthornPane(Static):
    """Live campaign rail: two views, one pane.

    **phish** (default) — hits, credentials, local + public URLs. Hidden until
    `/phish` starts a campaign. The engine pushes events onto a thread-safe
    queue; the app drains that queue on the 0.25s rail tick and calls
    ``note()``, so the HTTP thread never touches Textual.

    **hunt** — what `/bug-hunt`'s agents are doing right now. Ten agents run
    concurrently but only ``HUNT_SLOTS`` of them fit legibly in 36 columns, so
    the pane shows the most recently active ones with their current activity;
    the status bar carries the aggregate for all ten. ``show_hunt`` switches
    the pane into this view.

    The chrome is mouse-driven: ``[–]`` minimizes to a stub, ``[×]`` hides
    the pane (the campaign keeps running), and dragging the left gutter
    resizes the width. ``show_campaign`` and ``show_hunt`` restore a closed or
    minimized pane so a new run is never invisible.
    """

    DEFAULT_CSS = """
    LanthornPane {
        display: none;
        width: 36;
        min-width: 18;
        max-width: 80;
        height: 100%;
        padding: 0 1;
        border-left: heavy $secondary;
    }
    LanthornPane.visible { display: block; }
    LanthornPane.minimized {
        width: 14;
        min-width: 14;
        max-width: 14;
        padding: 0;
    }
    LanthornPane.-resizing {
        border-left: heavy $accent;
    }
    """

    MAX_HITS = 8
    MAX_CREDS = 6
    #: Hunt agents shown at once. Ten run concurrently, but ten live activity
    #: lines do not fit a 36-column pane — the most recently active five do,
    #: and the status bar carries the count for the rest.
    HUNT_SLOTS = 5
    MIN_WIDTH = 18
    MAX_WIDTH = 80
    DEFAULT_WIDTH = 36
    MINIMIZED_WIDTH = 14
    # Columns on the left edge that start a resize drag.
    RESIZE_GUTTER = 2

    def __init__(self, palette: Palette, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        #: Which campaign the pane is showing: "phish" or "hunt". The two views
        #: share the chrome (minimize, close, resize) and nothing else, so a
        #: hunt never renders phish labels or vice versa.
        self.view = "phish"
        self.host = ""
        self.local_url = ""
        self.public_url = ""
        self.tunnel_tool = ""
        self.clone_note = ""
        self.cloned = False
        self.alive = False
        self.hits: list[dict] = []
        self.creds: list[dict] = []
        # ---- hunt view state
        self.hunt_target = ""
        self.hunt_wave = 0
        self.hunt_size = 0
        self.hunt_done = 0
        self.hunt_running = False
        #: name -> {activity, status, index}. Ordered by first appearance; the
        #: pane renders the tail, so the most recently active agents are the
        #: ones on screen.
        self.hunt_agents: dict[str, dict] = {}
        self.hunt_severity: dict[str, int] = {}
        self.minimized = False
        self._width = self.DEFAULT_WIDTH
        self._dragging = False
        self._drag_origin_x = 0
        self._drag_origin_width = self.DEFAULT_WIDTH

    def show_campaign(self, host: str) -> None:
        self.view = "phish"
        self.host = host
        self.local_url = ""
        self.public_url = ""
        self.tunnel_tool = ""
        self.clone_note = "starting…"
        self.cloned = False
        self.alive = True
        self.hits.clear()
        self.creds.clear()
        self.minimized = False
        self.remove_class("minimized")
        self.add_class("visible")
        self._apply_width(self._width or self.DEFAULT_WIDTH)
        self.render_pane()

    def show_hunt(self, target: str, size: int = 0) -> None:
        """Switch the pane into the hunt view and make it visible."""
        self.view = "hunt"
        self.hunt_target = target
        self.hunt_wave = 0
        self.hunt_size = size
        self.hunt_done = 0
        self.hunt_running = True
        self.hunt_agents.clear()
        self.hunt_severity.clear()
        self.minimized = False
        self.remove_class("minimized")
        self.add_class("visible")
        self._apply_width(self._width or self.DEFAULT_WIDTH)
        self.render_pane()

    def note_hunt(self, event: dict) -> None:
        """Apply one hunt event and repaint.

        Called on the UI thread from the app's hunt worker, so unlike phish's
        ``note`` there is no queue in front of it.
        """
        kind = event.get("type")

        if kind == "hunt_wave_start":
            self.hunt_wave = event.get("wave", self.hunt_wave)
            self.hunt_size = event.get("size", self.hunt_size) or self.hunt_size
            self.hunt_done = 0
            self.hunt_running = True
            # A new wave re-briefs the roster, so the previous wave's activity
            # lines are stale. Keep the map but mark everything as queued; the
            # agents that actually start will overwrite their own entry.
            for state in self.hunt_agents.values():
                if state.get("status") == "running":
                    state["status"] = "queued"
                    state["activity"] = "waiting"

        elif kind == "hunt_agent_start":
            name = event.get("name", "?")
            state = self.hunt_agents.setdefault(
                name, {"activity": "", "status": "running", "index": event.get("index", 0)}
            )
            state["status"] = "running"
            state["activity"] = "starting"
            # Re-insert so the dict's order reflects activity, not first sight:
            # the pane shows the tail, and the agent that just moved is the one
            # the operator wants to see.
            self.hunt_agents.pop(name, None)
            self.hunt_agents[name] = state

        elif kind == "hunt_agent_tool":
            state = self._hunt_state(event.get("name"))
            if state is not None:
                tool = event.get("tool", "?")
                state["activity"] = f"{tool} {self._brief_hint(event.get('args'))}".strip()
                self._touch(event.get("name"))

        elif kind == "hunt_agent_text":
            state = self._hunt_state(event.get("name"))
            if state is not None:
                line = (event.get("text") or "").strip().splitlines()
                if line:
                    state["activity"] = line[-1][:40]
                self._touch(event.get("name"))

        elif kind == "hunt_agent_done":
            state = self._hunt_state(event.get("name"))
            if state is not None:
                state["status"] = "done" if event.get("ok") else "failed"
                state["activity"] = "done" if event.get("ok") else "failed"
                self._touch(event.get("name"))
            self.hunt_done = min(self.hunt_done + 1, self.hunt_size or self.hunt_done + 1)

        elif kind == "hunt_finding":
            f = event.get("finding") or {}
            sev = str(f.get("severity") or "info").lower()
            self.hunt_severity[sev] = self.hunt_severity.get(sev, 0) + 1

        elif kind == "hunt_end":
            self.hunt_running = False
            self.alive = False

        self.render_pane()

    def _hunt_state(self, name) -> dict | None:
        if not name:
            return None
        return self.hunt_agents.get(str(name))

    def _touch(self, name) -> None:
        """Move *name* to the end of the activity order."""
        if not name:
            return
        state = self.hunt_agents.pop(str(name), None)
        if state is not None:
            self.hunt_agents[str(name)] = state

    @staticmethod
    def _brief_hint(args) -> str:
        """A one-glance hint of what a tool call is aimed at."""
        if not isinstance(args, dict):
            return ""
        for key in ("command", "path", "url", "query", "pattern"):
            value = args.get(key)
            if value:
                text = str(value).strip().splitlines()[0]
                return text[:24]
        return ""

    def hide(self) -> None:
        self.alive = False
        self.hunt_running = False
        self.minimized = False
        self.remove_class("visible")
        self.remove_class("minimized")
        self.remove_class("-resizing")
        self._dragging = False
        self.render_pane()

    def close_pane(self) -> None:
        """Hide the pane without stopping the campaign."""
        self.minimized = False
        self.remove_class("visible")
        self.remove_class("minimized")
        self.remove_class("-resizing")
        self._dragging = False
        self.render_pane()

    def minimize(self) -> None:
        if self.minimized:
            return
        self.minimized = True
        self.add_class("minimized")
        self.styles.width = self.MINIMIZED_WIDTH
        self.render_pane()

    def restore(self) -> None:
        if not self.minimized:
            return
        self.minimized = False
        self.remove_class("minimized")
        self._apply_width(self._width or self.DEFAULT_WIDTH)
        self.render_pane()

    def toggle_minimized(self) -> None:
        if self.minimized:
            self.restore()
        else:
            self.minimize()

    def _apply_width(self, width: int) -> None:
        width = max(self.MIN_WIDTH, min(self.MAX_WIDTH, int(width)))
        self._width = width
        if not self.minimized:
            self.styles.width = width

    def note(self, event: dict) -> None:
        """Apply one engine event and repaint."""
        kind = event.get("kind")
        if kind == "ready":
            self.host = event.get("host") or self.host
            self.local_url = event.get("local") or ""
            self.public_url = event.get("public") or ""
            self.tunnel_tool = event.get("tool") or ""
            self.clone_note = event.get("clone") or ""
            self.cloned = bool(event.get("cloned"))
            self.alive = True
        elif kind == "stopped":
            self.alive = False
        elif kind == "cred":
            self.creds.append(event)
            if len(self.creds) > 40:
                self.creds = self.creds[-40:]
            self.hits.append(event)
            if len(self.hits) > 40:
                self.hits = self.hits[-40:]
        elif kind == "hit":
            self.hits.append(event)
            if len(self.hits) > 40:
                self.hits = self.hits[-40:]
        self.render_pane()

    def apply_palette(self, palette: Palette) -> None:
        self.palette = palette
        self.render_pane()

    def render_pane(self) -> None:
        p = self.palette
        t = Text()
        if self.minimized:
            t.append(" LN\n", style=f"bold {p.accent}")
            t.append(" [+][×]\n", style=p.dim)
            label = self.hunt_target if self.view == "hunt" else self.host
            if label:
                t.append(" ", style=p.dim)
                t.append((label[:10] + "…") if len(label) > 10 else label,
                         style=p.primary)
                t.append("\n")
            live = self.hunt_running if self.view == "hunt" else self.alive
            t.append(" LIVE\n" if live else " ---\n",
                     style=f"bold {p.accent}" if live else p.dim)
            if self.view == "hunt":
                t.append(f" {sum(self.hunt_severity.values())} find\n", style=p.primary)
            else:
                t.append(f" {len(self.creds)} cred\n", style=p.primary)
            self.update(t)
            return

        if self.view == "hunt":
            self._render_hunt(t)
            return

        t.append("LANTHORN-PANE", style=f"bold {p.accent}")
        t.append("  [–][×]\n", style=p.dim)
        if not self.host and not self.alive:
            t.append("idle\n", style=p.dim)
            self.update(t)
            return

        t.append("phish  ", style=p.dim)
        t.append(self.host or "?", style=f"bold {p.primary}")
        t.append("\n")
        state = "LIVE" if self.alive else "stopped"
        t.append("state  ", style=p.dim)
        t.append(state + "\n", style=f"bold {p.accent}" if self.alive else p.amber)

        if self.clone_note:
            t.append("clone  ", style=p.dim)
            note = self.clone_note
            if len(note) > 28:
                note = note[:27] + "…"
            t.append(note + "\n", style=p.primary if self.cloned else p.amber)

        if self.local_url:
            t.append("local  ", style=p.dim)
            t.append(self.local_url + "\n", style=p.primary)
        if self.public_url:
            t.append("public ", style=p.dim)
            t.append(self.public_url + "\n", style=f"bold {p.accent}")
            if self.tunnel_tool:
                t.append("via    ", style=p.dim)
                t.append(self.tunnel_tool + "\n", style=p.dim)
        elif self.alive:
            t.append("public ", style=p.dim)
            t.append("none — LAN only\n", style=p.amber)

        t.append("\n")
        t.append("CREDS", style=f"bold {p.accent}")
        t.append(f"  {len(self.creds)}\n", style=p.dim)
        if not self.creds:
            t.append("  (waiting)\n", style=p.dim)
        else:
            for ev in self.creds[-self.MAX_CREDS:]:
                user = str(ev.get("user") or "?")
                password = str(ev.get("password") or "")
                if len(user) > 18:
                    user = user[:17] + "…"
                t.append("  ▸ ", style=f"bold {p.red}")
                t.append(user, style=f"bold {p.primary}")
                t.append("  ", style=p.dim)
                t.append(password if password else "(no pass)",
                         style=p.amber if password else p.dim)
                t.append("\n")

        t.append("\n")
        t.append("HITS", style=f"bold {p.accent}")
        t.append(f"  {len(self.hits)}\n", style=p.dim)
        if not self.hits:
            t.append("  (none yet)\n", style=p.dim)
        else:
            for ev in self.hits[-self.MAX_HITS:]:
                method = str(ev.get("method") or "?")
                path = str(ev.get("path") or "/")
                if len(path) > 18:
                    path = path[:17] + "…"
                mark = "●" if ev.get("kind") == "cred" else "·"
                style = f"bold {p.red}" if ev.get("kind") == "cred" else p.dim
                t.append(f"  {mark} ", style=style)
                t.append(f"{method:<4} ", style=p.primary)
                t.append(path + "\n", style=p.dim)

        t.append("\n")
        t.append("drag left edge to resize\n", style=p.dim)
        t.append("/phish stop  to tear down\n", style=p.dim)
        self.update(t)

    # ---- hunt view --------------------------------------------------------
    def _render_hunt(self, t: Text) -> None:
        """The `/bug-hunt` view: what each agent is doing, right now."""
        p = self.palette
        t.append("LANTHORN-PANE", style=f"bold {p.accent}")
        t.append("  [–][×]\n", style=p.dim)

        t.append("hunt   ", style=p.dim)
        t.append(self.hunt_target or "?", style=f"bold {p.primary}")
        t.append("\n")

        state = "LIVE" if self.hunt_running else "stopped"
        t.append("state  ", style=p.dim)
        t.append(state + "\n", style=f"bold {p.accent}" if self.hunt_running else p.amber)

        if self.hunt_wave:
            total = self.hunt_size or len(self.hunt_agents) or 0
            t.append("wave   ", style=p.dim)
            t.append(f"{self.hunt_wave}  ", style=f"bold {p.primary}")
            t.append(f"{self.hunt_done}/{total} done\n", style=p.dim)

        # Findings, worst first — the whole point of the pane during a hunt.
        found = sum(self.hunt_severity.values())
        t.append("\n")
        t.append("FINDINGS", style=f"bold {p.accent}")
        t.append(f"  {found}\n", style=p.dim)
        if not found:
            t.append("  (none yet)\n", style=p.dim)
        else:
            # The same severity colours the findings panel uses, so a CRITICAL
            # cannot read red in the panel and amber in the rail. Imported
            # locally, the way this module's other renderer calls are.
            from .renderers import SEVERITY_ORDER, severity_style
            for sev in SEVERITY_ORDER:
                n = self.hunt_severity.get(sev, 0)
                if not n:
                    continue
                t.append(f"  {sev:<9}", style=severity_style(sev, p, bold=True))
                t.append(f"{n}\n", style=p.dim)

        # The agents, most recently active last. Ten run at once but only
        # HUNT_SLOTS fit; the tail is what is moving.
        t.append("\n")
        t.append("AGENTS", style=f"bold {p.accent}")
        t.append(f"  {len(self.hunt_agents)}\n", style=p.dim)
        if not self.hunt_agents:
            t.append("  (waiting)\n", style=p.dim)
        else:
            for name, st in list(self.hunt_agents.items())[-self.HUNT_SLOTS:]:
                status = st.get("status", "running")
                mark, style = {
                    "running": ("▸", f"bold {p.accent}"),
                    "queued": ("·", p.dim),
                    "done": ("✔", p.primary),
                    "failed": ("✘", p.amber),
                }.get(status, ("·", p.dim))
                t.append(f"  {mark} ", style=style)
                t.append(name[:14] + "\n", style=f"bold {p.primary}"
                         if status == "running" else p.dim)
                activity = st.get("activity") or ""
                if activity and status == "running":
                    if len(activity) > 30:
                        activity = activity[:29] + "…"
                    t.append(f"    {activity}\n", style=p.dim)

        t.append("\n")
        t.append("drag left edge to resize\n", style=p.dim)
        t.append("/stop-hunt  to end the hunt\n", style=p.dim)
        self.update(t)

    # ---- mouse chrome -----------------------------------------------------
    def _hit_chrome(self, offset: Offset) -> str | None:
        """Which chrome control is under *offset*, if any."""
        if offset.y != 0:
            return None
        line = self._chrome_line()
        x = offset.x
        if self.minimized:
            plus = line.find("[+]")
            cross = line.find("[×]")
            if plus >= 0 and plus <= x < plus + 3:
                return "restore"
            if cross >= 0 and cross <= x < cross + 3:
                return "close"
            return None
        minus = line.find("[–]")
        cross = line.find("[×]")
        if minus >= 0 and minus <= x < minus + 3:
            return "minimize"
        if cross >= 0 and cross <= x < cross + 3:
            return "close"
        return None

    def _chrome_line(self) -> str:
        if self.minimized:
            return " [+][×]"
        return "LANTHORN-PANE  [–][×]"

    def on_click(self, event: Click) -> None:
        hit = self._hit_chrome(event.offset)
        if hit == "close":
            event.stop()
            self.close_pane()
            return
        if hit == "minimize":
            event.stop()
            self.minimize()
            return
        if hit == "restore":
            event.stop()
            self.restore()

    def on_mouse_down(self, event: MouseDown) -> None:
        if event.button != 1:
            return
        if self._hit_chrome(event.offset):
            return
        if self.minimized:
            return
        if event.offset.x > self.RESIZE_GUTTER:
            return
        event.stop()
        # The screen arms a text selection on mouse-down before the widget sees
        # the event; without this, releasing a resize drag copies the whole
        # pane to the clipboard.
        self.screen.clear_selection()
        self._dragging = True
        self._drag_origin_x = event.screen_x
        self._drag_origin_width = self.size.width or self._width
        self.add_class("-resizing")
        self.capture_mouse()

    def on_mouse_move(self, event: MouseMove) -> None:
        if not self._dragging:
            return
        event.stop()
        # Pane sits on the right: dragging the left edge leftward grows it.
        delta = self._drag_origin_x - event.screen_x
        self._apply_width(self._drag_origin_width + delta)

    def on_mouse_up(self, event: MouseUp) -> None:
        if not self._dragging:
            return
        event.stop()
        self._dragging = False
        self.remove_class("-resizing")
        self.release_mouse()
        self.render_pane()

    def on_mount(self) -> None:
        self.render_pane()


def _short_cwd(path) -> str:
    """A directory as the shell shows it: ``~/name`` under home, else as given.

    The full path is long on Windows and the footer has one row; the home
    directory is the one prefix that compresses without losing anything the
    operator cannot reconstruct.
    """
    try:
        from pathlib import Path as _P
        home = _P.home()
        p = _P(path)
        rel = p.relative_to(home)
        return "~" if str(rel) in ("", ".") else f"~/{rel.as_posix()}"
    except Exception:
        return str(path)


def _git_branch(path) -> str:
    """The checked-out branch, or ``""`` when *path* is not in a repository.

    Read from ``.git/HEAD`` rather than by running git: the footer is painted
    on the UI thread at boot, and a subprocess there can stall a terminal that
    launches inside a large repository. A worktree or submodule, whose ``.git``
    is a file, is walked up to the real repository when it is a plain one.
    """
    try:
        from pathlib import Path as _P
        d = _P(path).resolve()
        for parent in [d, *d.parents]:
            head = parent / ".git" / "HEAD"
            if head.is_file():
                text = head.read_text(encoding="utf-8", errors="replace").strip()
                if text.startswith("ref: refs/heads/"):
                    return text[len("ref: refs/heads/"):]
                return "detached" if text else ""
        return ""
    except Exception:
        return ""


def _billing_label(cfg) -> str:
    """How this session's calls are paid for, in a few words."""
    try:
        from .. import sources as _sources
        src = _sources.discover().get(_sources.active_key(cfg.base_url) or "")
        label = src.label if src is not None else ""
    except Exception:
        label = ""
    if label:
        return f"{label} billing"
    if cfg.api_key_present:
        return "API usage billing"
    return "no API key"
