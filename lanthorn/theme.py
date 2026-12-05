"""Themes for the TUI.

``plain`` is the default and is not a theme so much as an absence of one: one
foreground colour and a grey, with colour kept for errors and warnings. The
three neon variants (green, amber, cyan) are opt-in, and ``system`` has no
colours of its own: it takes the terminal's.

The background is the terminal's own rather than a hardcoded black. A terminal
paints its padding in its own background colour, and a TUI can only paint inside
the text grid, so a hardcoded black leaves a frame of the terminal's colour
around the whole interface — clearest at the corners, where the terminal's own
rounding curves it. `__main__` asks the terminal what colour that is (OSC 11)
and hands it to `get_palette`; the black below is the fallback for terminals
that do not answer.

``system`` goes further and adopts the terminal's whole palette — background,
foreground and the sixteen ANSI slots — so a scheme generator that re-themes
the terminal (omarchy's ``aether``, which derives a scheme from each wallpaper)
re-themes Lanthorn with it. See ``termcolors.py`` for how those are read. A slot
the terminal does not report falls back to the default palette's value, so a
partial answer degrades to something readable rather than to a hole.
"""

from __future__ import annotations

import dataclasses
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only, keeps the import graph flat
    from .termcolors import TerminalColors

#: Where the last-picked theme is remembered. Mirrors the ``current-source``
#: file the upstream selection uses (``sources.py``), for the same reason: the
#: choice should survive a restart without a config file to edit.
LANTHORN_HOME = Path(os.environ.get("LANTHORN_HOME") or (Path.home() / ".lanthorn"))


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    primary: str
    dim: str
    accent: str
    red: str
    amber: str
    glow: str
    #: Semantic colours, derived from the palette rather than stored per theme,
    #: so every theme gains the same distinctions without nine hand-tuned hex
    #: values each. `link` marks a URL, `command` a slash command or a shell
    #: word, `path` a file path, `code` inline code, `quote` a blockquote.
    link: str = ""
    command: str = ""
    path: str = ""
    code: str = ""
    quote: str = ""
    #: List bullets and structural markers. Their own field because the accent
    #: is the body colour on several palettes, so an accent bullet was
    #: indistinguishable from the text it introduces.
    bullet: str = ""

    def __post_init__(self) -> None:
        """Fill in the semantic colours from the theme's own base colours.

        ``frozen=True`` plus ``object.__setattr__`` is the documented way to
        derive fields in a frozen dataclass. Each is a distinct hue so the
        transcript is readable at a glance instead of being one white wall:
        links blue-leaning, commands the accent, paths a cool tone, inline code
        a green, quotes the dim grey.
        """
        explicit = {
            "link": self.link,
            "command": self.command,
            "path": self.path,
            "code": self.code,
            "quote": self.quote,
            "bullet": self.bullet,
        }
        # Per-theme overrides win; otherwise a fixed, legible set that sits well
        # on every dark background in PALETTES.
        #
        # The four semantic colours are chosen to be PAIRWISE DISTINCT, not just
        # non-empty. Two earlier bugs lived here:
        #
        # * ``command_default`` was computed from ``self.link`` before the link
        #   default was resolved, so on any palette that left ``link`` empty
        #   (every shipped one) the command default was ``""`` — and
        #   ``f"bold {''}"`` is the bare attribute ``"bold"``, i.e. bold and no
        #   colour at all.
        # * Even once resolved, ``command`` fell back to ``link`` whenever the
        #   accent equalled the body colour (``plain``, ``opencode-dark``,
        #   ``tokyonight``). That gave a slash command the *same* hex as a URL —
        #   the operator's report that "links are not using different colours".
        #
        # So: resolve ``link`` first, then pick each remaining colour from an
        # ordered candidate list, skipping any hex already claimed by another
        # semantic slot, by the body text, or by the background. The result is
        # four visually distinct hues on every theme, and never an empty string.
        link = self.link or "#7aa2f7"

        #: Hexes already spoken for: the body text, the background and the link
        #: all read as "not this token", so a command must not reuse any of them.
        used: set[str] = {link.lower(), self.primary.lower(), self.bg.lower(),
                          self.dim.lower()}

        def pick(*candidates: str) -> str:
            """The first candidate not already used, else the last one."""
            for candidate in candidates:
                if candidate and candidate.lower() not in used:
                    used.add(candidate.lower())
                    return candidate
            return candidates[-1]

        # Command: the palette's accent when it is a colour of its own, else the
        # amber (a warm "shell prompt" tone), else a fixed orange. A slash
        # command must differ from a URL, from prose and from a path.
        command = self.command or pick(self.accent, self.amber, "#ffb86c")
        # Path: the cool cyan, the palette's own accent if cyan is taken, else a
        # brighter blue-cyan.
        path = self.path or pick("#56b6c2", self.accent, "#8be9fd")
        # Code: the green, otherwise the amber, otherwise a bright green.
        code = self.code or pick("#7fd88f", self.amber, "#50fa7b")

        # Bullet: the accent when it is distinct from body text, otherwise a
        # warm tone. On palettes where accent == primary an accent bullet was
        # the same white as the item it introduces.
        bullet = self.bullet or pick(self.accent, self.amber, "#d7ba7d")

        defaults = {
            "link": link,
            "command": command,
            "path": path,
            "code": code,
            "quote": self.quote or self.dim,
            "bullet": bullet,
        }
        for key, value in explicit.items():
            if not value:
                object.__setattr__(self, key, defaults[key])

    def fill(self, ratio: float = 0.08) -> str:
        """A background slightly lifted from :attr:`bg`, for filled blocks.

        Computed rather than stored so it tracks every palette: the accent is
        mixed 8% into the page colour, which is enough to read as a distinct
        slab on a dark theme and still stays behind the text in contrast.

        ``ratio`` is tunable because the one surface that must be *seen* — the
        stat panel the footer is drawn on — needs more lift than a transient
        card. On ``plain``, whose accent is the body white, the 8% mix is only
        a few points above pure black and the panel reads as the page; the
        status panel asks for more.
        """
        def rgb(value: str) -> tuple[int, int, int]:
            value = value.lstrip("#")
            if len(value) == 3:
                value = "".join(ch * 2 for ch in value)
            return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]

        br, bg_, bb = rgb(self.bg)
        ar, ag, ab = rgb(self.accent)
        # A palette whose accent is its body colour (`plain`, `tokyonight`)
        # mixes white into the page: neutral grey, which is the monochrome
        # chrome Claude Code reads as. A palette with a real accent gets a
        # faint tint of it, so the same rule serves both without a special case.
        t = ratio
        return "#%02x%02x%02x" % (
            round(br * (1 - t) + ar * t),
            round(bg_ * (1 - t) + ag * t),
            round(bb * (1 - t) + ab * t),
        )

    def lift(self, amount: int = 6) -> str:
        """The page colour raised by a flat step, for one-cell marks.

        The badge fill in the status panel needs to be *barely* above the panel
        behind it: a block of text set on a step of six points reads as a chip,
        while the accent-tinted :meth:`fill` at the same size reads as a second
        colour. Flat arithmetic rather than a mix so the step is the same on
        every palette, black page or plum one.
        """
        def rgb(value: str) -> tuple[int, int, int]:
            value = value.lstrip("#")
            if len(value) == 3:
                value = "".join(ch * 2 for ch in value)
            return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]

        r, g, b = rgb(self.fill(0.10))
        return "#%02x%02x%02x" % (
            min(255, r + amount), min(255, g + amount), min(255, b + amount))

    def rich_theme(self):
        """Build a Textual Theme from this palette."""
        from textual.theme import Theme

        return Theme(
            name=self.name,
            primary=self.primary,
            secondary=self.dim,
            accent=self.accent,
            foreground=self.primary,
            background=self.bg,
            success=self.accent,
            warning=self.amber,
            error=self.red,
            # A lifted surface for filled blocks (the composer, the user
            # prompt slab). `self.bg` is the terminal's own background, so
            # using it for `panel` made every fill invisible — a filled block
            # painted the same colour as the page. Mixing the accent a little
            # into the background gives a fill that is distinct on every
            # palette without hardcoding a hex per theme.
            surface=self.fill(),
            panel=self.fill(),
            dark=True,
        )


PALETTES: dict[str, Palette] = {
    # The default. The shell is meant to read like a terminal, not a theme: one
    # foreground colour, a grey for the things that are only there to be
    # ignored, and colour kept for the two states that are safety facts — an
    # error, and a warning. Everything else in the UI asks for ``primary`` or
    # ``dim``, so switching a role here changes the whole screen.
    "plain": Palette(
        name="lanthorn-plain",
        bg="#000000",
        primary="#d4d4d4",
        dim="#6b6b6b",
        accent="#d4d4d4",
        red="#ff5f56",
        amber="#d7ba7d",
        glow="#d4d4d4",
    ),
    "green": Palette(
        name="lanthorn-green",
        bg="#000000",
        primary="#00ff41",
        dim="#0b6e2a",
        accent="#00ffaa",
        red="#ff2d2d",
        amber="#ffb000",
        glow="#00ff41",
    ),
    "amber": Palette(
        name="lanthorn-amber",
        bg="#000000",
        primary="#ffb000",
        dim="#7a5200",
        accent="#ffd166",
        red="#ff2d2d",
        amber="#ffe08a",
        glow="#ffb000",
    ),
    "cyan": Palette(
        name="lanthorn-cyan",
        bg="#000000",
        primary="#00ffd5",
        dim="#00706a",
        accent="#7dfff0",
        red="#ff2d2d",
        amber="#ffb000",
        glow="#00ffd5",
    ),
    # ---- OpenCode-compatible set -------------------------------------------
    #
    # OpenCode ships a theme per accent colour and its TUI is the reference the
    # operator asked Lanthorn to match. These reproduce its default look: a
    # near-black background rather than pure black (a pure-black TUI reads as a
    # hard edge against most terminals' own padding), a soft off-white body,
    # and a single saturated accent doing all the emphasis.
    #
    # They are additive — the four palettes above are untouched, so an existing
    # ~/.lanthorn/current-theme keeps working.
    # Pink and violet on a deep plum base — the same palette Zynu-Claude's
    # terminal theme writes, so the two options look like one product. Green is
    # deliberately kept mint rather than made pink: "ok" and "failed" have to
    # stay readable as themselves whatever the accent is.
    "zynu": Palette(
        name="lanthorn-zynu",
        bg="#241b2f",
        primary="#f6e6f4",
        dim="#9a86a8",
        accent="#ff8fd8",
        red="#ff5c8a",
        amber="#ffd0e8",
        glow="#ffb3e6",
    ),
    "opencode": Palette(
        name="lanthorn-opencode",
        bg="#0a0a0a",
        primary="#e4e4e4",
        dim="#6b6b6b",
        accent="#fab283",
        red="#e06c75",
        amber="#e5c07b",
        glow="#fab283",
    ),
    "opencode-dark": Palette(
        name="lanthorn-opencode-dark",
        bg="#141414",
        primary="#d4d4d4",
        dim="#5c5c5c",
        accent="#7aa2f7",
        red="#f7768e",
        amber="#e0af68",
        glow="#7aa2f7",
    ),
    "tokyonight": Palette(
        name="lanthorn-tokyonight",
        bg="#1a1b26",
        primary="#c0caf5",
        dim="#565f89",
        accent="#7aa2f7",
        red="#f7768e",
        amber="#e0af68",
        glow="#7aa2f7",
    ),
    "gruvbox": Palette(
        name="lanthorn-gruvbox",
        bg="#282828",
        primary="#ebdbb2",
        dim="#928374",
        accent="#fabd2f",
        red="#fb4934",
        amber="#d79921",
        glow="#fabd2f",
    ),
    "catppuccin": Palette(
        name="lanthorn-catppuccin",
        bg="#1e1e2e",
        primary="#cdd6f4",
        dim="#6c7086",
        accent="#cba6f7",
        red="#f38ba8",
        amber="#f9e2af",
        glow="#cba6f7",
    ),
    "nord": Palette(
        name="lanthorn-nord",
        bg="#2e3440",
        primary="#d8dee9",
        dim="#4c566a",
        accent="#88c0d0",
        red="#bf616a",
        amber="#ebcb8b",
        glow="#88c0d0",
    ),
    "dracula": Palette(
        name="lanthorn-dracula",
        bg="#282a36",
        primary="#f8f8f2",
        dim="#6272a4",
        accent="#bd93f9",
        red="#ff5555",
        amber="#f1fa8c",
        glow="#bd93f9",
    ),
}

#: Zynu is the default because it is the product's own palette: the launcher
#: menu, the boot emblem and the wordmark are already drawn in it, so opening on
#: greyscale meant the shell changed colour the moment you entered it. "plain"
#: is still available, and "system" follows the terminal.
DEFAULT_THEME = "zynu"

#: The theme that takes its colours from the terminal rather than declaring
#: them. It is not a key in ``PALETTES`` because there is nothing to look up —
#: see ``system_palette``.
SYSTEM_THEME = "system"

#: Every theme name, in the order they are offered. The single source of truth:
#: the CLI's ``--theme`` choices, ``/theme``'s validation and help, the
#: completion popup and the palette menu all read this, because the names had
#: already been written out in six places and drifted.
THEME_NAMES: list[str] = [*PALETTES, SYSTEM_THEME]


def system_palette(colors: "TerminalColors | None" = None) -> Palette:
    """A palette built from the terminal's own colours.

    The role mapping is the conventional one, so a scheme generator's intent
    comes through: the foreground becomes ``primary``, ANSI 8 (bright black) is
    the natural ``dim``, cyan and yellow are ``accent`` and ``amber``, and red
    is ``red``. ``glow`` follows ``primary`` exactly as the default palette's does.

    Every slot falls back to the default palette's value independently, so a
    terminal that answers only some of the sixteen degrades field by field
    rather than all at once — and a terminal that answers nothing gives exactly
    the default palette, which is the honest default and not a broken one.
    """
    base = PALETTES[DEFAULT_THEME]
    if colors is None:
        return base

    primary = colors.fg or base.primary
    return Palette(
        name="lanthorn-system",
        # ``.bg``, not ``.dark_bg``: a system palette is readable on a light
        # terminal because its text colour came from the same place. The three
        # fixed palettes are the ones that must refuse light, and they still do.
        bg=colors.bg or base.bg,
        primary=primary,
        dim=colors.ansi.get(8) or base.dim,
        accent=colors.ansi.get(6) or colors.ansi.get(4) or base.accent,
        red=colors.ansi.get(1) or base.red,
        amber=colors.ansi.get(3) or base.amber,
        glow=primary,
    )


def get_palette(name: str, bg: str | None = None, *,
                colors: "TerminalColors | None" = None) -> Palette:
    """The palette for ``name``, on ``bg`` if given.

    ``bg`` comes from the terminal itself (see the module docstring). Omitting it
    — or passing None — keeps the palette's own black, which is what happens on
    a terminal that does not answer OSC 11.

    ``colors`` is the full terminal palette, used only by ``system``. It is
    keyword-only and optional so every existing caller — and every test that
    calls ``get_palette("plain", "#101315")`` — keeps its exact meaning.
    """
    if name == SYSTEM_THEME:
        return system_palette(colors)
    # An empty or missing name means "nothing chosen yet", not "a theme whose
    # name is blank": the launcher passes None when no theme is remembered, and
    # a dict lookup would then miss and land on the default anyway — but only
    # by accident of `.get`. Stated here so the intent is the lookup's reason.
    palette = PALETTES.get(name or "", PALETTES[DEFAULT_THEME])
    return dataclasses.replace(palette, bg=bg) if bg else palette


# ---------------------------------------------------------------------------
# the remembered theme (persisted so a restart keeps the last choice)
# ---------------------------------------------------------------------------

def _theme_file() -> Path:
    return LANTHORN_HOME / "current-theme"


def current_theme() -> str | None:
    """The theme last selected, if it is still one we know.

    ``None`` when nothing was ever saved, when the file cannot be read, or when
    it names a theme that no longer exists — an unknown name is ignored rather
    than obeyed, so a file left by an older or newer build cannot put the UI
    into a state it has no palette for.
    """
    try:
        name = _theme_file().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return name if name in THEME_NAMES else None


def clear_current_theme() -> None:
    """Forget the remembered choice, so the next launch opens plain.

    Never fatal, for the same reason as :func:`set_current_theme`: a home that
    cannot be written to must not take the TUI down with it.
    """
    try:
        _theme_file().unlink()
    except OSError:
        pass


def set_current_theme(name: str) -> None:
    """Record the choice. Never fatal — a read-only home must not break the TUI."""
    if name not in THEME_NAMES:
        return
    try:
        LANTHORN_HOME.mkdir(parents=True, exist_ok=True)
        _theme_file().write_text(name + "\n", encoding="utf-8")
    except OSError:
        pass


# Words cycled by the "thinking" readout while a turn waits on the model. They
# say what is happening, in the plain register the rest of the shell uses; the
# old list ("injecting", "exfiltrating") read as a costume rather than a status.
THINKING_VERBS = [
    "thinking",
    "planning",
    "working",
    "reading",
    "drafting",
    "checking",
    "reviewing",
    "refining",
]

# One colour per team worker, assigned by roster position so a worker keeps the
# same colour for its whole run. `/team` interleaves every worker into a single
# transcript, and the colour is what tells them apart at a glance.
#
# These are deliberately NOT drawn from the active palette: with three workers
# on screen the point is that they differ from each other, and a palette's own
# primary/accent/dim are already spoken for by the surrounding chrome. Each is
# bright enough to read on any of the palettes' backgrounds.
AGENT_COLORS = [
    "#d4d4d4",  # white
    "#8f8f8f",  # grey
    "#c4a7e7",  # lilac
    "#8fb8de",  # steel
    "#d7ba7d",  # sand
    "#a8c4a2",  # sage
]


def agent_color(index: int, palette: Palette | None = None) -> str:
    """The colour for worker ``index``. Wraps, so any roster size is covered."""
    return AGENT_COLORS[index % len(AGENT_COLORS)]


# Icons per tool, for panel headers.
TOOL_ICONS = {
    "bash": "▚",
    "read_file": "≡",
    "write_file": "✎",
    "edit_file": "±",
    "glob": "✳",
    "grep": "⌕",
    "list_dir": "▤",
    "search_web": "⌕",
    "web_fetch": "⇣",
    "generate_image": "▦",
}
