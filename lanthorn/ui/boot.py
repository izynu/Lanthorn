"""The boot screen: a compact wordmark reveal + system check, then fade to UI.

The layout is deliberately quiet: the spinning mark and a one-line wordmark,
then the check facts inside a rounded panel whose columns line up. The mark
still turns (the operator asked for that), but the six-row solid block wordmark
that used to sit under it is gone — 56 columns of ``██`` is a wall of colour in
front of text that is meant to be read.
"""

from __future__ import annotations

from typing import Callable

from rich import box
from rich.console import Group
from rich.panel import Panel
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Center, Middle
from textual.screen import Screen
from textual.widgets import Static

from ..theme import Palette
from . import gradient
from .banner import (
    EMBLEM,
    SPIN_FRAMES,
    SPIN_SECONDS,
    quiet_ink,
    spin_frame,
    sweep_stops,
)
from .rain import MatrixRain

GLITCH = "!<>-_\\/[]{}—=+*^?#@$%&01"

SPINNER_STEPS = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

#: The lockup under the mark. A single spaced wordmark and one dim line — the
#: whole banner used to be a six-row block font, which read as a plate rather
#: than a heading. ``_width`` is the longer of the two so the reveal finishes
#: on the tagline's last column.
WORDMARK = "L A N T H O R N"
TAGLINE = "terminal-native · reads the repo, runs the work"

#: The rule that sits between the wordmark and the tagline. Drawn as the
#: reveal frontier passes, so the lockup assembles rather than appearing.
RULE = "─"

#: Check-panel geometry. The panel is capped rather than stretched, so on a
#: wide terminal it stays a column and not a rule across the screen.
PANEL_MAX_WIDTH = 76
PANEL_MIN_WIDTH = 52
LABEL_WIDTH = 12
#: A value longer than its column is ellipsised, never wrapped: one wrapped row
#: would break the right border for every row below it.
ELLIPSIS = "…"

#: The leading glyph column. One cell wide for every state — the braille
#: spinner included — so the labels never shift by a column as checks settle.
GLYPH_OK = "✔"
GLYPH_WARN = "▲"
GLYPH_FAIL = "✖"
GLYPH_PENDING = "·"
GLYPH_WIDTH = 1

#: Panel padding and the columns inside it. Derived from PANEL_MAX_WIDTH so the
#: truncation point is the real right edge: the old code guessed it from the
#: label width alone and could overrun the border.
PANEL_PAD = 2
ROW_INDENT = 2
#: Values that read as a caution even when the check itself passed. The legacy
#: scope file is the one that matters most: it is reported ``ok`` upstream so
#: the boot can continue, but the operator must see that nothing is armed.
WARN_PHRASES = ("not loaded", "not armed", "ignored", "disabled", "missing")

#: How many 0.045s ticks each spin frame is held. Derived from SPIN_SECONDS so
#: the two cannot drift apart; at the current values it is exactly 2, giving a
#: full revolution in 1.08s — a deliberate turn rather than a flicker.
TICKS_PER_FRAME = max(1, round(SPIN_SECONDS / 0.045 / SPIN_FRAMES))


class BootScreen(Screen):
    """Animated boot sequence. Calls ``on_done`` when finished."""

    BINDINGS = [("escape", "skip", "skip")]

    CSS = """
    BootScreen { layers: rain main; }
    BootScreen MatrixRain { layer: rain; }
    BootScreen Middle { layer: main; }
    BootScreen #boot-emblem { height: auto; width: auto; }
    BootScreen #boot-banner { height: auto; width: auto; }
    BootScreen #boot-checks { height: auto; width: auto; margin-top: 1; }
    /* The check panel is a column, not a plate. Its rows are set against the
       page with no border at all — a framed box in the middle of an empty
       screen reads as a splash, and what this is meant to look like is a
       program starting: a name, then its checks, then a prompt. */
    BootScreen #boot-checks { background: transparent; }
    """

    def __init__(
        self,
        palette: Palette,
        checks: list[tuple[str, str, bool]],
        on_done: Callable[..., None],
        rain: bool = True,
    ):
        super().__init__()
        self.palette = palette
        self.checks = checks
        self.on_done = on_done
        self.rain = rain
        # Printable keys seen while booting; the app replays them into the
        # prompt so a fast typist loses nothing.
        self.typed: list[str] = []
        self.submit = False
        self._revealed = 0
        # The reveal is column-driven, so its length is the widest line of the
        # lockup rather than the old block wordmark's.
        self._width = max(len(WORDMARK), len(TAGLINE))
        self._check_index = 0
        self._phase = "banner"
        self._ticks = 0
        self._spinner = 0
        self._finished = False
        #: True once the lockup has been drawn in its final, fully revealed
        #: form — see ``_render_banner``. Reset implicitly on construction only,
        #: because the reveal never runs backwards.
        self._banner_settled = False
        #: The lockup's palette colours, derived once. ``sweep_stops`` and
        #: ``quiet_ink`` parse hex on every call, and the tick loop draws the
        #: banner dozens of times before the shell appears.
        self._stops = sweep_stops(palette)
        self._ink = quiet_ink(palette)
        self._emblem_settled = False

    def compose(self) -> ComposeResult:
        if self.rain:
            yield MatrixRain(self.palette, ascii_only=True)
        with Middle():
            with Center():
                yield Static(id="boot-emblem")
            with Center():
                yield Static(id="boot-banner")
            with Center():
                yield Static(id="boot-checks")

    def on_mount(self) -> None:
        self.set_interval(0.045, self._tick)
        self._render_emblem()
        self._render_banner()
        self._render_checks()

    # ---- rendering --------------------------------------------------------
    def _spin_index(self) -> int:
        """Which spin frame the current tick is showing.

        Driven off the existing tick counter — no second timer, and no clock
        read. TICKS_PER_FRAME is derived from the two constants rather than
        hardcoded so changing either one keeps them in step.
        """
        return (self._ticks // TICKS_PER_FRAME) % SPIN_FRAMES

    def _render_emblem(self) -> None:
        """Draw the mark at its current angle, or the settled mark once done.

        The spin belongs to the "logo is arriving" moment. Leaving it turning
        through the system check would be a distraction next to text the
        operator is meant to read, so once the wordmark is fully revealed it
        settles on ``EMBLEM`` and stays there.

        The settled mark is not the spun mark in one flat colour: it carries a
        top-to-bottom sweep of the same stops as the wordmark, so the handoff
        from the turn lands on a *finished* object rather than on a frozen
        frame. Its glyphs are untouched (the splash mark shares them), which is
        what lets this change be colour-only.
        """
        if self._phase == "banner":
            rows = spin_frame(self._spin_index())
            # Styled as a unit, taken from the frame's own facing, so it tracks
            # SPIN_SHADES rather than inventing a second brightness curve.
            lit = self._spin_index() in (0, SPIN_FRAMES // 2)
            style = f"bold {self.palette.accent}" if lit else self.palette.dim
            t = Text(justify="center")
            for i, row in enumerate(rows):
                t.append(row, style=style)
                if i < len(rows) - 1:
                    t.append("\n")
        else:
            # Drawn once: the settled mark is the same picture on every tick
            # after the reveal, so rebuild only on the tick the phase changes.
            if self._emblem_settled:
                return
            self._emblem_settled = True
            stops = self._stops
            t = Text(justify="center")
            for i, row in enumerate(EMBLEM):
                # One step per row down the mark; the sweep is short, so the
                # four rows read as one object with a light on it.
                pos = 0.25 + 0.5 * (i / max(1, len(EMBLEM) - 1))
                t.append(row, style=f"bold {gradient.gradient_colour(pos, stops)}")
                if i < len(EMBLEM) - 1:
                    t.append("\n")
        try:
            self.query_one("#boot-emblem", Static).update(t)
        except Exception:
            pass

    def _render_banner(self) -> None:
        """The lockup: a gradient wordmark, a hairline rule, one quiet tagline.

        The reveal is still the column-driven effect the block font used — the
        settled part in front of the cursor, a deterministic glitch glyph or
        two at the edge, blank padding behind — but the settled part is a
        palette-derived colour sweep (see ``sweep_stops``) rather than one flat
        green. Unrevealed columns are padded to a space rather than dropped, so
        the lockup keeps its full width and does not crawl sideways as it types.
        """
        stops = self._stops
        ink = self._ink
        # Once every column is lit there is no frontier left to animate, and
        # the lockup is byte-identical for the rest of the boot. Rendering it
        # only on the change keeps the tick loop cheap through the check
        # phase, which is the long part of the sequence.
        settled = self._revealed >= self._width
        if settled and getattr(self, "_banner_settled", False):
            return
        self._banner_settled = settled
        t = Text(justify="center", no_wrap=True)

        # The wordmark carries the gradient; the frontier glitch is lit from
        # the sweep's middle, so the new letters arrive brighter than the row
        # they are joining.
        t.append_text(self._banner_line(
            gradient.paint(WORDMARK, stops, style="bold"), WORDMARK,
            f"bold {gradient.gradient_colour(0.5, stops)}",
        ))
        t.append("\n")
        # A short rule that draws itself out under the name — the wordmark's
        # width, revealed at double speed so it is complete by the time the
        # tagline starts. It reads as an underline and not a border.
        rule_len = min(len(WORDMARK), max(0, self._revealed * 2))
        rule = Text(RULE * rule_len, style=ink)
        rule.append(" " * (len(WORDMARK) - rule_len))
        t.append_text(rule)
        t.append("\n")
        t.append_text(self._banner_line(
            Text(TAGLINE, style=ink), TAGLINE, ink,
        ))
        try:
            self.query_one("#boot-banner", Static).update(t)
        except Exception:
            pass

    def _banner_line(self, styled: Text, plain: str, frontier_style: str) -> Text:
        """One line of the lockup at the current reveal position.

        ``styled`` is the settled text with its colours already applied; this
        slices it to the lit columns, types a short glitch run at the frontier,
        then pads the rest with spaces. The pad is load-bearing: without it the
        line's width grows with the reveal and the centred lockup slides.
        """
        revealed = min(len(plain), self._revealed)
        end = min(len(plain), revealed + 4)
        out = Text(no_wrap=True)
        out.append_text(styled[:revealed])
        for k in range(revealed, end):
            if plain[k] == " ":
                out.append(" ")
            else:
                glyph = GLITCH[(k * 7 + self._ticks * 3) % len(GLITCH)]
                out.append(glyph, style=frontier_style)
        out.append(" " * (len(plain) - end))
        return out

    def _render_checks(self) -> None:
        """The system check, as a framed panel of aligned rows.

        One row per check: ``glyph · label · value`` at fixed columns, so the
        values line up down the page and the right edge is square — each value
        is padded (or ellipsised) to its column, never wrapped. Each state has
        one colour from the palette: ``accent`` for a pass, ``amber`` for a
        pass that still warrants a look, ``red`` for a failure, ``dim`` for a
        row that has not been reached, and ``primary`` for the one in flight.
        The glyph column is one cell in every state, so labels never shift as
        rows settle.
        """
        # Nothing on this panel changes between ticks except the active row's
        # spinner. Rebuilding the Text and the Panel for a screen that would
        # render identically was most of the per-tick cost, so a signature of
        # the state that actually affects the picture short-circuits it.
        width = PANEL_MAX_WIDTH
        try:
            avail = self.container_size.width
            if avail > 0:
                width = max(PANEL_MIN_WIDTH, min(PANEL_MAX_WIDTH, avail - 4))
        except Exception:
            pass
        signature = (self._check_index, self._phase, width,
                     "".join(self.typed),
                     # The spinner only shows on the one active row, and only
                     # while the check phase runs; outside that it is noise in
                     # the signature and would defeat the cache every tick.
                     self._spinner
                     if (self._phase == "checks" and self._check_index < len(self.checks)) else -1)
        if signature == getattr(self, "_checks_sig", None):
            return
        self._checks_sig = signature

        p = self.palette
        ink = self._ink
        total = len(self.checks)
        done = min(self._check_index, total)
        # Fit the panel to a narrow terminal rather than let the right border
        # clip off-screen: the value column absorbs the difference, never the
        # label column, so the labels always line up.
        value_room = max(8, width - 2 - PANEL_PAD * 2
                         - (ROW_INDENT + GLYPH_WIDTH + 2 + LABEL_WIDTH + 2))

        body = Text(no_wrap=True)
        for i, (label, value, ok) in enumerate(self.checks):
            state = self._check_state(i, value, ok)
            glyph, gstyle, vstyle = self._check_styles(state)

            shown = value if len(value) <= value_room else value[: value_room - 1] + ELLIPSIS
            label_col = f"{label[:LABEL_WIDTH]:<{LABEL_WIDTH}}"
            if i:
                body.append("\n")
            body.append(" " * ROW_INDENT, style=ink)
            body.append(glyph, style=gstyle)
            body.append(" ", style=ink)
            body.append(label_col, style=p.dim if state == "pending" else ink)
            body.append("  ", style=ink)
            body.append(f"{shown:<{value_room}}", style=vstyle)

        # No frame. The rows already line up in columns, which is the whole
        # structure a check list needs, and the box around them was the single
        # loudest object on a screen with nothing else on it. A rule under the
        # heading says where the list starts and costs one row, which is what a
        # terminal start reads like — `pip`, `npm`, `cargo` all open with a
        # line and then a list.
        heading = Text(no_wrap=True)
        heading.append("checking", style=ink)
        heading.append("  " + "·" * max(3, width - 22), style=p.dim)
        heading.append(f"  {done}/{total}", style=ink)
        frame = Group(heading, body)

        tail = Text(no_wrap=True)
        if self.typed:
            tail.append("\n  ❯ ", style=f"bold {p.accent}")
            tail.append("".join(self.typed), style=p.primary)
            tail.append("▊", style=f"bold {p.accent}")

        if self._phase == "done":
            tail.append("\n  ▸ ", style=f"bold {p.accent}")
            tail.append("SHELL READY", style=f"bold {p.accent}")
            tail.append("  handshake complete\n", style=ink)
            tail.append("  press enter to continue\n", style=p.dim)

        # The credits used to run here as a four-row block for the whole check
        # phase. A start-up that stops to advertise itself reads as a splash,
        # not as a program; they are one line in the transcript's own header
        # (`banner.splash_mark`) and one line under the ready mark here, which
        # is where the operator is still looking when the shell appears.
        if self._phase != "banner":
            tail.append("\n")
            tail.append("  izynu", style=ink)
            tail.append(" · Zynu.me", style=p.dim)

        renderable = Group(frame, tail) if tail.plain else frame
        try:
            self.query_one("#boot-checks", Static).update(renderable)
        except Exception:
            pass

    def _check_state(self, i: int, value: str, ok: bool) -> str:
        """``pending`` / ``active`` / ``ok`` / ``warn`` / ``fail`` for row *i*.

        A passed check whose value still reads as a caution — "not loaded",
        "ignored", "disabled" — is reported ``warn`` rather than ``ok``. The
        upstream tuple carries a bool, so a stale scope file arrives as ``ok``
        and the boot continues, but the operator should not have to read the
        value to notice that nothing is armed.
        """
        settled = i < self._check_index
        if not settled:
            if i == self._check_index and self._phase == "checks":
                return "active"
            return "pending"
        if not ok:
            return "fail"
        low = value.lower()
        if any(phrase in low for phrase in WARN_PHRASES):
            return "warn"
        return "ok"

    def _check_styles(self, state: str) -> tuple[str, str, str]:
        """``(glyph, glyph style, value style)`` for a check state."""
        p = self.palette
        if state == "ok":
            return GLYPH_OK, f"bold {p.accent}", p.primary
        if state == "warn":
            return GLYPH_WARN, f"bold {p.amber}", p.amber
        if state == "fail":
            return GLYPH_FAIL, f"bold {p.red}", p.red
        if state == "active":
            return (SPINNER_STEPS[self._spinner % len(SPINNER_STEPS)],
                    p.primary, p.dim)
        return GLYPH_PENDING, p.dim, p.dim

    # ---- animation loop ---------------------------------------------------
    def _tick(self) -> None:
        self._ticks += 1
        self._spinner += 1

        if self._phase == "banner":
            self._revealed += max(1, self._width // 26)
            if self._revealed > self._width + 6:
                self._revealed = self._width + 6
                self._phase = "checks"
            self._render_emblem()
            self._render_banner()
            self._render_checks()
            return

        if self._phase == "checks":
            # advance one check roughly every 4 ticks (≈180ms)
            if self._ticks % 4 == 0:
                self._check_index += 1
            if self._check_index >= len(self.checks):
                self._check_index = len(self.checks)
                self._phase = "fade"
                self._ticks = 0
            self._render_emblem()
            self._render_banner()
            self._render_checks()
            return

        if self._phase == "fade":
            if self._ticks >= 8:
                self._phase = "done"
                self._render_checks()
                # Auto-continue. Any buffered text is preserved in the prompt,
                # so finishing here never truncates what the user typed. The
                # dwell is long enough to read the credits and the ready line.
                self.set_timer(2.2, self._finish)

    def _finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        self.on_done(self.typed, self.submit)

    def action_skip(self) -> None:
        self._finish()

    def on_key(self, event) -> None:
        # Printable characters are buffered and replayed into the prompt by the
        # app, so a fast typist loses nothing. Enter finishes boot AND marks the
        # line for submission (otherwise the Enter that submits a buffered
        # prompt would be swallowed as "skip").
        ch = getattr(event, "character", None)
        key = getattr(event, "key", None)
        if ch and ch.isprintable():
            self.typed.append(ch)
            self._render_checks()
            return
        # A terminal may deliver Return as key "enter" / "return" / "ctrl+m",
        # or as the raw characters \r / \n. Accept all of them.
        if key in ("enter", "return", "ctrl+m", "ctrl+j") or ch in ("\r", "\n"):
            self.submit = True
            self._finish()
