"""Matrix rain.

Two render paths share one model (``RainCanvas``):

* ``MatrixRain`` — a full-screen widget used by the *boot* screen, where the
  layer stack works because the boot widgets only occupy part of the canvas.
* ``RainRichLog`` — a ``RichLog`` subclass that paints rain into its own blank
  cells. Textual's compositor paints front-to-back and gives every cell to the
  frontmost widget ("first segment wins"); it does not alpha-blend widgets, so
  an opaque pane hides anything on a lower layer. Painting rain *inside* the
  pane is therefore the only way to get a rain background behind the
  transcript and activity panes.
"""

from __future__ import annotations

import random
from collections.abc import Callable

from rich.measure import measure_renderables
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.app import RenderResult
from textual.events import Click
from textual.geometry import Size
from textual.message import Message
from textual.selection import Selection
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import RichLog

from ..theme import Palette

GLYPHS = "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン0123456789"
ASCII_GLYPHS = "01ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿ<>[]{}/\\|+=*#$%&@"

TAIL_LEN = 9  # glyphs trailing behind a drop head


def _style_for(intensity: int, palette: Palette, subtle: bool = False) -> Style:
    """0 = brightest head, larger = dimmer tail.

    ``subtle`` is used for rain painted behind the transcript, where anything
    bright would fight the text: heads drop to the primary colour and the tail
    is uniformly dim.
    """
    if subtle:
        # Exactly one palette colour: no text-style dimming (Textual would blend
        # it into a shade outside the palette) and no bright head to fight the
        # transcript text.
        return Style(color=palette.dim)
    if intensity <= 0:
        return Style(color=palette.accent, bold=True)
    if intensity <= 2:
        return Style(color=palette.primary)
    if intensity <= 5:
        return Style(color=palette.dim)
    return Style(color=palette.dim, dim=True)


class RainCanvas:
    """The rain model: one falling drop per column, ticked on a timer."""

    def __init__(self, palette: Palette, density: float = 0.55, ascii_only: bool = True) -> None:
        self.palette = palette
        self.density = density
        self.ascii_only = ascii_only
        self.width = 0
        self.height = 0
        self.drops: list[int] = []
        self.frame = 0
        self.active = True

    @property
    def glyphs(self) -> str:
        return ASCII_GLYPHS if self.ascii_only else GLYPHS

    def resize(self, width: int, height: int) -> None:
        if (width, height) == (self.width, self.height):
            return
        self.width = max(0, width)
        self.height = max(0, height)
        self.drops = [
            random.randint(-self.height, 0) if random.random() < self.density else -10_000
            for _ in range(self.width)
        ]

    def tick(self) -> None:
        if not self.active or not self.drops:
            return
        self.frame += 1
        if self.frame % 3 == 0:
            self.drops = [d + 1 for d in self.drops]
            for i in range(len(self.drops)):
                if random.random() < 0.03:
                    self.drops[i] = random.randint(-8, 0)

    def cells_for_row(self, y: int) -> dict[int, tuple[str, int]]:
        """Rain glyphs sitting on row ``y``: ``{x: (glyph, intensity)}``."""
        if not self.active or not self.drops:
            return {}
        cells: dict[int, tuple[str, int]] = {}
        gl = self.glyphs
        for x in range(min(self.width, len(self.drops))):
            head = self.drops[x]
            if head - TAIL_LEN <= y <= head:
                cells[x] = (random.choice(gl), head - y)
        return cells

    def grid(self) -> list[dict[int, tuple[str, int]]]:
        return [self.cells_for_row(y) for y in range(self.height)]


def _blend(strip, cells: dict[int, tuple[str, int]], palette: Palette, subtle: bool = True):
    """Return a copy of ``strip`` with rain glyphs painted into its blank cells.

    Only cells whose current character is a space are touched, so text is never
    obscured. Adjacent cells sharing a style are merged to keep the strip
    compact.
    """
    if not cells:
        return strip
    new_segments: list[Segment] = []
    run_chars: list[str] = []
    run_style: Style | None = None
    run_control = None

    def flush() -> None:
        if run_chars:
            new_segments.append(Segment("".join(run_chars), run_style, run_control))

    x = 0
    for segment in strip:
        text, style, control = segment
        if not text:
            new_segments.append(segment)
            continue
        for ch in text:
            cell = cells.get(x)
            if cell is not None and ch == " " and control is None:
                style = _style_for(cell[1], palette, subtle=subtle)
                ch = cell[0]
            if run_style is None or (style == run_style and control == run_control):
                run_style, run_control = style, control
                run_chars.append(ch)
            else:
                flush()
                run_style, run_control = style, control
                run_chars = [ch]
            x += 1
    flush()
    return Strip(new_segments, cell_length=strip.cell_length)


def _relative_luminance(color: str) -> float:
    """WCAG relative luminance for a palette colour (0 = black, 1 = white)."""
    from rich.color import Color as RichColor

    try:
        red, green, blue = RichColor.parse(color).get_truecolor()
    except Exception:  # noqa: BLE001 - an unparseable colour must not break a draw
        return 0.0

    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def _contrast(first: str, second: str) -> float:
    """WCAG contrast ratio between two colours (1 = identical, 21 = black/white)."""
    high, low = sorted(
        (_relative_luminance(first), _relative_luminance(second)), reverse=True
    )
    return (high + 0.05) / (low + 0.05)


def selection_style(palette: Palette) -> Style:
    """The style painted over a selected span: an underline, not a fill.

    Textual's own selection is a filled block, and on this build it resolves to
    a single flat grey for both foreground and background (``$primary`` at 50%
    alpha over the background, and ``primary`` is the body text colour here), so
    the selected glyphs disappeared into it. Replacing that with a *different*
    fill only moves the problem: any opaque background hides the code-tinting
    underneath it, and the operator asked for the selection to be transparent.

    So the highlight is carried by an underline and a brighter foreground
    instead. Nothing is painted behind the text, so the transcript keeps its own
    colours while the selection is still unmistakable, and the text can never
    become invisible because it is never recoloured to the background.
    """
    return Style(underline=True, color=palette.accent)


def _highlight(strip, span: tuple[int, int], style: Style):
    """Return a copy of ``strip`` with one cell range restyled as selected.

    The selection style is applied *over* each cell's own style, so it wins even
    where rain or the log's background set a colour. Rich gives the right-hand
    operand priority in ``Style.__add__``, hence ``post_style`` (the same
    precedence ``Text.stylize`` gives the selection in ``Log`` and ``Visual``).
    """
    start, end = span
    if start < 0:
        start = 0
    if end < 0 or end > strip.cell_length:
        end = strip.cell_length
    if end <= start or start >= strip.cell_length:
        return strip
    middle = strip.crop(start, end)
    styled = Strip(
        list(Segment.apply_style(middle._segments, post_style=style)),
        middle.cell_length,
    )
    return Strip.join([strip.crop(0, start), styled, strip.crop(end)])


class MatrixRain(Widget):
    """Full-screen rain widget (used on the boot screen)."""

    DEFAULT_CSS = """
    MatrixRain {
        layer: rain;
        width: 100%;
        height: 100%;
    }
    """

    def __init__(self, palette: Palette, ascii_only: bool = True, density: float = 0.55, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        self._canvas = RainCanvas(palette, density=density, ascii_only=ascii_only)

    def set_active(self, active: bool) -> None:
        if active != self._canvas.active:
            self._canvas.active = active
            self.refresh()

    def on_mount(self) -> None:
        self.set_interval(0.11, self._tick)

    def on_resize(self, event) -> None:
        self._canvas.resize(event.size.width, event.size.height)

    def _tick(self) -> None:
        was = self._canvas.active
        self._canvas.tick()
        if was:
            self.refresh()

    def render(self) -> RenderResult:
        c = self._canvas
        if not c.active or c.width <= 0 or c.height <= 0 or not c.drops:
            return Text("")
        out = Text()
        bg = self.palette.bg
        for y in range(c.height):
            cells = c.cells_for_row(y)
            for x in range(c.width):
                cell = cells.get(x)
                if cell is None:
                    out.append(" ")
                else:
                    out.append(cell[0], _style_for(cell[1], self.palette) + Style(bgcolor=bg))
            if y < c.height - 1:
                out.append("\n")
        return out


def _freeze(content):
    """A copy of *content* that is safe to keep for a later re-render.

    ``RichLog`` copies a ``Text`` it defers, but renders a ``Text`` passed in
    directly as-is; the caller may still hold a reference to it, so keep our own
    copy rather than re-rendering whatever the caller does to theirs later.
    """
    return content.copy() if isinstance(content, Text) else content


def _is_blank(block) -> bool:
    """True for the empty separator ``write_block`` writes between blocks."""
    if isinstance(block, Text):
        return not block.plain.strip()
    return block == "" or block is None


def _is_interactive(block) -> bool:
    """True for a block that is not a plain text row (a panel, a card)."""
    return not isinstance(block, (Text, str)) or block is None


class RainRichLog(RichLog):
    """A RichLog that renders matrix rain behind its own blank cells.

    It also carries the two behaviours the transcript needs but ``RichLog``
    does not provide:

    * *Copy.* ``RichLog`` never annotates its strips with content offsets, so
      Textual cannot map a mouse highlight onto log text — ``get_selected_text``
      finds no widget to ask and the transcript is uncopyable. ``render_line``
      applies the offsets and ``get_selection`` extracts the highlighted span.
      It also paints the highlight itself, because ``RichLog`` (unlike ``Log``
      and ``Static``) renders its own strips and so never receives Textual's
      selection styling.
    * *Reflow.* ``RichLog`` bakes the render width into every strip at write
      time. A terminal resize therefore leaves the lines already written at
      their old width and the transcript goes ragged. The renderables are kept
      so a width change can re-render them at the new width.

    It also reports when the reader has scrolled away from the newest line, so
    the pane can offer a way back. ``RichLog`` only ever auto-scrolls *to* the
    end; nothing tells a parent when the reader has left it. A third message,
    :class:`DriftChanged`, is posted whenever that state changes.
    """

    #: Seconds to wait for a resize burst to settle before re-rendering. A
    #: terminal drag emits a resize event per frame; reflowing the whole
    #: transcript on each one would stutter.
    REFLOW_DELAY = 0.05

    class DriftChanged(Message):
        """The reader has moved off the newest line, or back onto it.

        ``drift`` is True when the transcript is scrolled away from its end.
        Bubbles to the pane, which owns the affordance that jumps back. It is
        posted only when the value *changes*, so a scroll gesture emits one
        message, not one per row.
        """

        def __init__(self, drift: bool) -> None:
            super().__init__()
            self.drift = drift

    class TranscriptClicked(Message):
        """A transcript row carrying an action was clicked.

        ``line`` is the absolute index into :attr:`RichLog.lines` (the row the
        pointer was over, after the scroll offset is added back). The row's own
        callback has already run by the time this is posted, so this message is
        for observers above the log — the pane re-emits it as
        :class:`ChatPane.TranscriptClicked`, which the app handles.

        Bubbles like every message; the log's own handler stops the click when
        a row action fired so the pane's selection gesture is not also
        started.
        """

        def __init__(self, line: int) -> None:
            super().__init__()
            self.line = line

    def __init__(self, palette: Palette, ascii_only: bool = True, rain_on: bool = True, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        self.rain_on = rain_on
        #: True when the reader is scrolled away from the end. Recomputed from
        #: the scroll position whenever it moves or the content grows; kept as
        #: a plain attribute so a parent can read it without a layout pass.
        self.drifted = False
        #: Whether the reader wants to stay on the newest line. Set from the
        #: scroll position itself: a user scroll moves ``scroll_y``, so
        #: arriving at the end sets this and leaving it clears it. A height
        #: change (a live slot growing) moves ``max_scroll_y`` instead and
        #: leaves ``scroll_y`` alone, so it cannot be mistaken for a user
        #: scroll — that is what lets :meth:`_settle_scroll` re-pin only a
        #: reader who was still at the end. ``RichLog.auto_scroll`` is not
        #: usable for this: 8.2.8 never clears it when the user scrolls.
        self._pinned = True
        #: Last value posted through :class:`DriftChanged`, so an unchanged
        #: scroll position does not re-announce. None until the first check.
        self._drift_announced: bool | None = None
        # Sparse and dim: this rain sits behind live text, so it is texture,
        # not a focal point.
        self._canvas = RainCanvas(palette, density=0.18, ascii_only=ascii_only)
        #: Every renderable written, as ``(content, expand, shrink)`` — the
        #: source of truth for a re-render when the width changes.
        self._blocks: list[tuple[object, bool, bool]] = []
        self._reflow_timer = None
        #: Width the strips currently in ``self.lines`` were rendered at.
        self._render_width = 0
        #: Rows that carry an action: absolute line index -> callback. Cleared
        #: with the transcript and remapped when ``replace_last``/``_reflow``
        #: rebuild the lines, so a stale index can never fire on a row that is
        #: no longer the one it was registered for.
        self._clickables: dict[int, Callable[[], object]] = {}
        #: How many rendered lines each entry in ``_blocks`` produced, in the
        #: same order. A resize re-wraps, so the count is refreshed on reflow;
        #: it is what lets a click registered by line number follow its block
        #: instead of pointing at whatever row now happens to have that index.
        self._block_lines: list[int] = []

    def on_mount(self) -> None:
        super().on_mount()
        self._canvas.active = self.rain_on
        self.set_interval(0.11, self._tick_rain)

    @property
    def selection_style(self) -> Style:
        """The style painted over a selected span.

        Deliberately overrides Textual's property. That one returns
        ``screen--selection``, which ``design.py`` builds as ``$primary`` at
        50% alpha over the background; with Lanthorn's palettes the primary is
        also the body text colour, so it resolves to a single flat grey for both
        foreground and background (``#696969 on #696969`` on ``plain``) and the
        selected glyphs disappear into the block. :func:`selection_style` keeps
        both halves distinct using the palette's own colours.
        """
        return selection_style(self.palette)

    def on_resize(self, event) -> None:
        # Content size ignores the pane border, so drops line up with the text.
        size = self.content_size
        self._canvas.resize(size.width, size.height or event.size.height)
        # Only a width change can change how the transcript wraps; a height-only
        # resize must not trigger a re-render. The first resize happens before
        # `_size_known`, when the deferred writes still carry the right width —
        # record it, but do not reflow content that was never rendered.
        if event.size.width != self._render_width:
            rendered = self._size_known
            self._render_width = event.size.width
            if rendered:
                self._schedule_reflow()
        # A height change re-pins a reader who was at the end, then re-checks
        # once the new geometry has settled. See `_settle_scroll`.
        self.call_after_refresh(self._settle_scroll)

    # ---- drift (scrolled away from the newest line) -----------------------
    def watch_scroll_y(self, old_value: float, new_value: float) -> None:
        super().watch_scroll_y(old_value, new_value)
        # Every scroll — wheel, scrollbar drag, key — passes through here, so
        # this is the one place the reader's pinning preference is recorded.
        # At the end means they want to stay there; anywhere else means they
        # chose to look at something older.
        #
        # Except when the content moved them. A growing block reshapes the
        # virtual size, Textual clamps `scroll_y` to it, and this fires — for a
        # reader who had scrolled up, that clamp lands them at the new end and
        # gets recorded as their choice, which is why scrolling during a turn
        # snapped back. `_settle_scroll` marks the window where the geometry,
        # not the operator, is responsible.
        if getattr(self, "_resizing", 0):
            self._check_drift()
            return
        self._pinned = self.is_vertical_scroll_end
        self._check_drift()

    def watch_virtual_size(self, old_value, new_value) -> None:
        # Content grew or shrank. `RichLog.write` sets the virtual size *before*
        # it asks for the end, so reading the scroll position here would catch
        # the moment between the two. Defer to after the refresh, when the
        # write's own scroll request has landed.
        #
        # The clamp that follows the growth runs `watch_scroll_y`, which would
        # record the clamped position as the operator's choice. Arm the guard
        # across that window; `_settle_scroll` disarms it once the geometry has
        # settled, so a real scroll afterwards still counts.
        self._resizing = getattr(self, "_resizing", 0) + 1
        self.call_after_refresh(self._settle_scroll)

    def _settle_scroll(self) -> None:
        """Re-pin a reader who was at the end, then re-check the drift state.

        Deliberately does NOT re-derive "at the end" from the current position:
        by the time this runs the virtual size has already grown and the
        position has been clamped, so the geometry says "at the end" for a
        reader who was nowhere near it. The recorded ``_pinned`` is the only
        honest answer, and it is what the body below uses.

        The transcript can shrink without the reader scrolling: a live slot
        (the jump row, the streaming answer, the tool card) appearing or growing
        steals its rows, which lowers ``max_scroll_y`` and leaves ``scroll_y``
        a row or two above the new end. Nothing has moved the reader off the
        newest line, so reporting that as drift would flash "Jump to latest"
        every time the answer streamed.

        ``_pinned`` is what separates the two cases: a user scroll moves
        ``scroll_y`` (and updates ``_pinned`` through ``watch_scroll_y``), while
        a height change moves only ``max_scroll_y``. So a reader who was at the
        end is put back there; one who scrolled up is left alone.

        Deferred off the reactive write because ``RichLog.write`` and the resize
        pass have not finished their own scroll requests yet at that point; this
        runs once they have.
        """
        if not self._size_known:
            return
        # Only re-pin a reader who was at the end AND stayed there. `_pinned` is
        # updated by every scroll event, including the ones a growing block
        # causes — so a reader who scrolled up to read back was dragged to the
        # end the moment the answer streamed past the bottom of their view, and
        # then their position was recorded as "at the end" and never restored.
        # Re-deriving it from the position *before* the growth is what keeps
        # them where they chose to be.
        if self._pinned:
            self.scroll_end(animate=False, immediate=True, x_axis=False)
        else:
            # Put a reader who scrolled up back where they were: the growth
            # above has already clamped them toward the end.
            self.scroll_to(y=getattr(self, "_keep_y", self.scroll_offset.y),
                           animate=False)
        self._resizing = 0
        self._check_drift()

    def _check_drift(self) -> None:
        """Recompute :attr:`drifted` and announce any change to the pane."""
        drifted = bool(self.max_scroll_y) and not self.is_vertical_scroll_end
        self.drifted = drifted
        if drifted == self._drift_announced:
            return
        self._drift_announced = drifted
        self.post_message(self.DriftChanged(drifted))

    def jump_to_latest(self) -> None:
        """Scroll to the newest line. Safe to call when already there."""
        self.scroll_end(animate=False, immediate=True, x_axis=False)
        self._check_drift()

    # ---- clickable rows ---------------------------------------------------
    def replace_line(self, line: int, content, expand: bool = True) -> int:
        """Replace the block containing transcript row *line*, keeping position.

        The transcript is append-only, so a row that changes state in place —
        a thinking block that expands, a tool card that opens — cannot be
        patched. This rebuilds from ``_blocks`` with that one block swapped, the
        same path ``replace_last`` and the resize reflow use, so ``lines`` and
        ``_blocks`` cannot drift apart.

        Returns the new first-row index of the replaced block, so a caller can
        re-register its click on a row that moved (the replacement may be a
        different height than what it replaced).
        """
        if not self._blocks or line < 0:
            return line
        starts = self._block_starts()
        block_index = None
        for i, start in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else len(self.lines)
            if start <= line < end or (i == len(starts) - 1 and line >= start):
                block_index = i
                break
        if block_index is None:
            return line
        at_end = self.is_vertical_scroll_end
        scroll_y = self.scroll_offset.y
        old_counts = list(self._block_lines)
        kept = list(self._blocks)
        kept[block_index] = (_freeze(content), expand, kept[block_index][2])
        self._blocks[:] = kept
        super().clear()
        new_counts: list[int] = []
        new_start = 0
        for i, (block, block_expand, shrink) in enumerate(kept):
            before = len(self.lines)
            if i == block_index:
                new_start = before
            super().write(block, expand=block_expand, shrink=shrink)
            new_counts.append(len(self.lines) - before)
        self._block_lines[:] = new_counts
        self._remap_clickables(old_counts, new_counts)
        if at_end:
            self.scroll_end(animate=False, immediate=True, x_axis=False)
        else:
            self.scroll_to(y=scroll_y, animate=False)
        self._check_drift()
        return new_start

    def remove_block(self, line: int) -> None:
        """Delete the block containing transcript row *line*.

        The append-only log had no way to take a row back, so a status line
        that stopped being true had to be overwritten with an empty string —
        which left a blank row behind and, worse, left the block in the list
        for `replace_last` to find later. A row that has finished is removed
        from both the renderable list and the line count, so the two cannot
        drift.

        Rebuilds through the same path as :meth:`replace_line`, so the block
        starts and the click registrations stay aligned.
        """
        if not self._blocks or line < 0:
            return
        starts = self._block_starts()
        block_index = None
        for i, start in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else len(self.lines)
            if start <= line < end or (i == len(starts) - 1 and line >= start):
                block_index = i
                break
        if block_index is None:
            return
        at_end = self.is_vertical_scroll_end
        scroll_y = self.scroll_offset.y
        old_counts = list(self._block_lines)
        kept = list(self._blocks)
        kept.pop(block_index)
        new_counts_kept = list(old_counts)
        new_counts_kept.pop(block_index)
        self._blocks[:] = kept
        self._block_lines[:] = new_counts_kept
        super().clear()
        for block, block_expand, shrink in kept:
            super().write(block, expand=block_expand, shrink=shrink)
        self._remap_clickables(old_counts, new_counts_kept)
        if at_end:
            self.scroll_end(animate=False, immediate=True, x_axis=False)
        else:
            self.scroll_to(y=scroll_y, animate=False)
        self._check_drift()

    def patch_line(self, line: int, content, expand: bool = True) -> int:
        """Replace one row in place, without rebuilding the log.

        :meth:`replace_line` clears and re-writes the ENTIRE transcript, which
        is correct when a block's height changes and ruinous when it does not:
        a running tool card is repainted twelve times a second, so the whole
        log was rebuilt twelve times a second. That is the glitch during live
        work, and it is why the view jumped — every rebuild reset the scroll
        position in the middle of a turn.

        Here the new renderable is rendered to strips and spliced into
        ``lines`` over the old row. Nothing else in the log is touched, so the
        scroll position, the selection and the rain canvas all stay put.

        Only valid when the replacement is the same height as what it replaces;
        if it is not, this falls back to :meth:`replace_line`. Returns the row
        the block now starts on, which is the same row it started on when the
        splice succeeds.
        """
        if not self._blocks or line < 0 or not self._size_known:
            return self.replace_line(line, content, expand)
        # FIRST thing: the reader's intent, while the geometry is still theirs.
        # Everything below — the render, the splice, the refresh — can move the
        # virtual size, and reading this afterwards caught the already-clamped
        # position, which read as "they wanted the end".
        was_at_end = self.is_vertical_scroll_end
        keep_y = self.scroll_offset.y
        self._keep_y = keep_y
        self._pin_intent = was_at_end
        return self._patch_line_inner(line, content, expand, was_at_end, keep_y)

    def _patch_line_inner(self, line, content, expand, was_at_end, keep_y):
        starts = self._block_starts()
        block_index = None
        for i, start in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else len(self.lines)
            if start <= line < end or (i == len(starts) - 1 and line >= start):
                block_index = i
                break
        if block_index is None:
            return self.replace_line(line, content, expand)

        first = starts[block_index]
        height = self._block_lines[block_index]

        console = self.app.console
        renderable = self._make_renderable(_freeze(content))
        render_options = console.options
        if isinstance(renderable, Text) and not self.wrap:
            render_options = render_options.update(overflow="ignore", no_wrap=True)
        width = self.scrollable_content_region.width if expand else measure_renderables(
            console, render_options, [renderable]).maximum
        render_options = render_options.update_width(width)
        segments = console.render(renderable, render_options)
        rows = list(Segment.split_lines(segments))
        strips = Strip.from_lines(rows)
        for strip in strips:
            strip.adjust_cell_length(width)
        grew = len(strips) - height
        is_last = block_index == len(self._blocks) - 1
        if grew != 0 and not is_last:
            # Rows below this block have to move, and only the full rebuild can
            # do that. A shrinking last block has the same problem in reverse.
            return self.replace_line(line, content, expand)

        # Enough rows to cover the new content: the block's own rows, plus — for
        # a last block that grew — the fresh rows appended after them. No other
        # block is touched, so scroll, selection and the rain canvas stay put.
        self.lines[first:first + height] = strips
        self._block_lines[block_index] = len(strips)
        self._blocks[block_index] = (_freeze(content), expand,
                                     self._blocks[block_index][2])
        if grew:
            # `watch_virtual_size` arms the guard and defers `_settle_scroll`,
            # which is where the reader is put back — one path, so the two
            # cannot disagree about where they belong.
            self._keep_y = keep_y
            self.virtual_size = Size(self.virtual_size.width, len(self.lines))
        # `_line_cache` holds the rendered strip per screen row, so replacing
        # the entry in `lines` is invisible until the cache is dropped — the
        # full rebuild cleared it as a side effect of `clear()`, which is why
        # this only showed up once the splice was introduced. `remove_block`
        # has the same need.
        self._line_cache.clear()
        self.refresh()
        return first

    def register_clickable(self, line: int, callback: Callable[[], object]) -> None:
        """Make transcript row ``line`` respond to a left click.

        ``line`` is an absolute index into :attr:`RichLog.lines` — the value
        :meth:`write_line` returns is exactly this, so a writer can register
        the row it just wrote without counting. One callback per row: a second
        registration replaces the first, which is what a rebuilt row wants.
        """
        if line < 0:
            return
        self._clickables[int(line)] = callback

    def clear_clickables(self) -> None:
        """Forget every registered row."""
        self._clickables.clear()

    def line_at(self, y: int) -> int | None:
        """The absolute transcript line under on-screen row ``y``, if any.

        ``y`` is relative to the widget's top (a click's own offset). The scroll
        offset is added back so the result indexes :attr:`RichLog.lines`, which
        is what :meth:`register_clickable` takes. None past the last line.
        """
        line = int(self.scroll_offset.y) + int(y)
        if line < 0 or line >= len(self.lines):
            return None
        return line

    def on_click(self, event: Click) -> None:
        """Fire the action registered for the clicked row, if there is one.

        Left button and a plain click only: a right-click is a context gesture
        and a double click is likely a select-word, so neither becomes a row
        action. ``y`` is the click's offset inside the widget; :meth:`line_at`
        adds the scroll offset back to get the transcript line. When a row
        *does* have an action the click is stopped so no ancestor treats the
        same click as something else.
        """
        if event.button != 1 or event.chain != 1:
            return
        offset = event.get_content_offset(self)
        if offset is None:
            return
        line = self.line_at(offset.y)
        if line is None:
            return
        callback = self._clickables.get(line)
        if callback is None:
            return
        event.stop()
        callback()
        self.post_message(self.TranscriptClicked(line))

    # ---- write / clear ----------------------------------------------------
    def write(self, content, width=None, expand=False, shrink=True,
              scroll_end=None, animate=False):
        # Record the write so it can be replayed at a new width. Guarded on
        # `_size_known`: before the size is known RichLog defers the write and
        # replays it through here on the first resize, which would otherwise
        # record the same renderable twice.
        record = self._size_known
        if record:
            self._blocks.append((_freeze(content), expand, shrink))
        before = len(self.lines)
        result = super().write(content, width, expand, shrink, scroll_end, animate)
        if record:
            self._block_lines.append(len(self.lines) - before)
        # RichLog asks for the end with ``immediate=False``, and Textual clamps
        # that request to the scroll area it knew *before* this write grew the
        # virtual size, so a burst of writes lands a few lines short of the
        # end and the newest line stays below the fold. The end is stated again
        # against the size the write just set; the request is animated only
        # when the caller asked for it, and a reader who scrolled up is left
        # where they are by RichLog's own ``auto_scroll`` check.
        # `_pinned`, not `auto_scroll`. Textual 8.2.8 never clears
        # `auto_scroll` when the operator scrolls (its own docstring says so),
        # so asking it was asking a constant: every write — every token of a
        # streaming answer — yanked the view to the bottom, which is why
        # scrolling during a turn fought back. `_pinned` is set by the scroll
        # handler and cleared the moment the reader moves away from the end.
        auto = self._pinned if scroll_end is None else scroll_end
        if auto:
            self.scroll_end(animate=animate, immediate=True, x_axis=False)
        return result

    def write_line(self, content, **kwargs) -> int:
        """Write one block and return the line index of its first rendered row.

        This is what a writer hands to :meth:`register_clickable`: the row a
        panel's header landed on. Before the size is known a write is deferred
        and no row exists yet, so -1 is returned and nothing should be
        registered for it; the deferred replay will not know its index either,
        which is why callers should write after mount.
        """
        before = len(self.lines)
        deferred = not self._size_known
        self.write(content, **kwargs)
        if deferred:
            return -1
        return before

    def _block_starts(self, counts: list[int] | None = None) -> list[int]:
        """Cumulative first-line index of each block."""
        starts: list[int] = []
        total = 0
        for count in self._block_lines if counts is None else counts:
            starts.append(total)
            total += count
        return starts

    def _remap_clickables(self, old_counts: list[int], new_counts: list[int]) -> None:
        """Move click registrations from old block offsets to new ones.

        A registration is stored as an absolute line number; after a rebuild
        (resize reflow, ``replace_last``) the same block may start on a
        different row. Convert each registration to ``(block, offset)`` against
        the pre-rebuild geometry and back against the new one, dropping any
        row whose block no longer exists.
        """
        if not self._clickables:
            return
        old_starts = self._block_starts(old_counts)
        new_starts = self._block_starts(new_counts)
        remapped: dict[int, Callable[[], object]] = {}
        for line, callback in self._clickables.items():
            block = None
            for index, start in enumerate(old_starts):
                end = start + (old_counts[index] if index < len(old_counts) else 0)
                if start <= line < end:
                    block = index
                    break
            if block is None or block >= len(new_starts):
                continue
            offset = line - old_starts[block]
            if offset >= new_counts[block]:
                continue
            remapped[new_starts[block] + offset] = callback
        self._clickables = remapped

    def clear(self) -> None:
        self._blocks.clear()
        self._block_lines.clear()
        self._clickables.clear()
        self._stop_reflow_timer()
        return super().clear()

    def replace_last(self, content, expand: bool = True) -> None:
        """Replace the last block written, keeping the transcript append-only.

        Used for a status row that repeats (a retry burst): the alternative is
        one row per attempt, which buries the turn. ``RichLog`` has no pop, so
        the whole transcript is rebuilt from ``_blocks`` minus the last entry —
        the same path :meth:`_reflow` already uses on a resize, so this costs
        the same as one resize and cannot leave the log's internal lines out of
        step with ``_blocks``.

        Does nothing when nothing has been written: there is no row to rewrite,
        and inventing one would put the text where the caller did not expect it.
        """
        if not self._blocks:
            self.write(content, expand=expand)
            return
        kept = list(self._blocks)
        # `ChatPane.write_block` writes the renderable *and* a blank separator
        # so blocks are spaced. Replacing the last block alone would therefore
        # eat the separator and stack the status row under the transcript text.
        if kept and _is_blank(kept[-1][0]):
            kept.pop()
        if kept and not _is_interactive(kept[-1][0]):
            kept.pop()
        at_end = self.is_vertical_scroll_end
        scroll_y = self.scroll_offset.y
        old_counts = list(self._block_lines)
        self._blocks[:] = kept
        super().clear()
        new_counts: list[int] = []
        for block, block_expand, shrink in kept:
            before = len(self.lines)
            super().write(block, expand=block_expand, shrink=shrink)
            new_counts.append(len(self.lines) - before)
        for block in (content, ""):
            self._blocks.append((_freeze(block), expand, True))
            before = len(self.lines)
            super().write(block, expand=expand)
            new_counts.append(len(self.lines) - before)
        self._block_lines[:] = new_counts
        # The rebuilt transcript drops the last block; a registration that sat
        # on it (or on the separator after it) no longer has a row to point at.
        self._remap_clickables(old_counts, new_counts)
        if at_end:
            self.scroll_end(animate=False, immediate=True, x_axis=False)
        else:
            self.scroll_to(y=scroll_y, animate=False)
        self._check_drift()

    # ---- reflow on resize -------------------------------------------------
    def _stop_reflow_timer(self) -> None:
        if self._reflow_timer is not None:
            self._reflow_timer.stop()
            self._reflow_timer = None

    def _schedule_reflow(self) -> None:
        self._stop_reflow_timer()
        self._reflow_timer = self.set_timer(self.REFLOW_DELAY, self._reflow,
                                             name="transcript-reflow")

    def _reflow(self) -> None:
        """Re-render the whole transcript at the current content width."""
        self._reflow_timer = None
        if not self._blocks:
            return
        blocks = list(self._blocks)
        at_end = self.is_vertical_scroll_end
        scroll_y = self.scroll_offset.y
        # Drop the lines, the line cache and the virtual size, then rebuild
        # them at the new width. `RichLog.clear`/`write` are called unbound so
        # the re-render neither clears `_blocks` nor records itself.
        old_counts = list(self._block_lines)
        RichLog.clear(self)
        new_counts: list[int] = []
        for content, expand, shrink in blocks:
            before = len(self.lines)
            RichLog.write(self, content, expand=expand, shrink=shrink,
                          scroll_end=False)
            new_counts.append(len(self.lines) - before)
        self._block_lines[:] = new_counts
        # Wrapping changed, so a row that had an action may now be on a
        # different line; keep the action with the block it belongs to.
        self._remap_clickables(old_counts, new_counts)
        if at_end:
            self.scroll_end(animate=False, immediate=True)
        else:
            self.scroll_to(y=scroll_y, animate=False)
        self.refresh()

    # ---- rain -------------------------------------------------------------
    def _ensure_size(self) -> None:
        size = self.content_size
        if size.width and size.height:
            self._canvas.resize(size.width, size.height)

    def _tick_rain(self) -> None:
        if not self.rain_on:
            return
        self._ensure_size()
        self._canvas.tick()
        if self._canvas.active:
            self.refresh()

    def set_rain(self, active: bool) -> None:
        self.rain_on = active
        self._canvas.active = active
        self.refresh()

    def render_line(self, y: int) -> Strip:
        strip = super().render_line(y)
        if self.rain_on and self._canvas.active:
            self._ensure_size()
            strip = _blend(strip, self._canvas.cells_for_row(y), self.palette)
        scroll_x, scroll_y = self.scroll_offset
        # Paint the highlight ourselves. Textual draws a text selection inside
        # each widget's own render (`Visual.to_strips` for a Static, `Log`'s
        # `_render_line_strip` for a Log) — and `RichLog` is neither, it renders
        # its own strips. Without this the transcript copies but never shows
        # what is selected, so a drag over it looks like it did nothing.
        selection = self.text_selection
        if selection is not None:
            span = selection.get_span(scroll_y + y)
            if span is not None:
                strip = _highlight(strip, span, self.selection_style)
        # Annotate every cell with its content offset so Textual can map a
        # mouse highlight back onto this text. RichLog never does this itself,
        # which is exactly why a RichLog cannot be copied from.
        return strip.apply_offsets(scroll_x, scroll_y + y)

    # ---- copy -------------------------------------------------------------
    def get_selection(self, selection: Selection) -> tuple[str, str] | None:
        """Extract the highlighted transcript text.

        The offsets annotated in ``render_line`` are content offsets, which
        index ``self.lines`` directly, so the joined text of those strips is the
        space the selection addresses. Trailing padding is stripped so a copied
        panel does not come with a right margin of spaces.

        ``Selection.extract`` splits that text with ``splitlines()`` — which
        drops a trailing blank line — and clamps the end of the selection to the
        text but never the start. A drag that begins on the blank row past the
        last line would therefore index past the end and raise, which the app
        catches and reports as "nothing to copy". Decline those selections
        instead: there is no text down there to copy.
        """
        text = "\n".join(strip.text.rstrip() for strip in self.lines)
        if selection.start is not None:
            start_line, _ = selection.start.transpose
            if start_line >= len(text.splitlines()):
                return None
        return selection.extract(text), "\n"
