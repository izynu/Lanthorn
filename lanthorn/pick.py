"""Which provider, and which model, before the TUI opens.

Running ``lanthorn`` with no arguments used to drop the operator straight into
a session on whatever the launcher's remembered route was, with the model
inherited from the last profile that was sourced. That is fine once everything
is set up and wrong on the first launch, on a machine with several providers,
and every time the operator wants to compare two of them: the only way to
change route before the TUI exists was to remember which environment variable
the launcher reads.

This module is the missing step. It asks the same two questions the Zynu-Claude
wrapper asks — provider, then model — and answers them in the harness's own
vocabulary: the provider list comes from :mod:`lanthorn.providers`, the free
models come from those providers' own catalogs, and the remembered choice lives
beside ``current-source`` in the state directory.

Why the state file is a second file rather than ``current-source`` alone
-----------------------------------------------------------------------
``sources.current_key`` is the record of the route the *harness* is on, and it
deliberately refuses any key it cannot verify: a provider with no profile on
this machine (Anthropic, OpenAI, DeepSeek) is written but never read back. The
picker must remember those too, and it also has to remember a *model*, for
which the harness keeps no file at all (each provider's profile carries the one
it was last saved with, and a key from the environment has no profile to
write). So the choice is recorded in one small file, ``$LANTHORN_HOME/pick``,
in the same shape and with the same best-effort semantics as ``current-theme``,
``effort`` and ``current-source`` — and ``sources.set_current`` is still called
on the way out, so the harness's own notion of the route agrees.

Nothing here runs at import
---------------------------
A missing terminal, a pipe, or ``lanthorn ... | tee`` must never block or
print, so :func:`pick` checks its streams first and returns ``None``. The same
goes for a catalog that cannot be fetched: the operator is asked to type a
model id instead. The picker degrades; it never raises at a caller that cannot
handle it.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Callable, Iterable, TextIO

#: The catalog accessor's shape: ``(provider, key) -> (ids, free_ids, error)``.
#: A parameter rather than a module-level import so a test can answer without a
#: network, and so the default stays exactly the registry's own fetch.
Fetcher = Callable[[object, str], "tuple[list[str], list[str], str]"]


def _home() -> Path:
    """The state directory, read at call time.

    Read per call rather than bound at import for the same reason
    ``sources.numes_profile`` does it: a test (or a caller in-process) rebinds
    ``LANTHORN_HOME`` after import, and the file the picker writes must be the
    file that caller will read.
    """
    return Path(os.environ.get("LANTHORN_HOME") or (Path.home() / ".lanthorn"))


def state_file() -> Path:
    """Where the last pick lives — beside ``current-source`` and ``effort``."""
    return _home() / "pick"


def read_last() -> tuple[str, str, bool] | None:
    """The remembered ``(provider, model, free_only)``, or ``None``.

    Never raises: a missing, unreadable or half-written file means "no
    preference", which is exactly the state before this module existed. A
    file with a provider but no model line is still a usable preference — the
    model simply falls back to the catalog's first row.
    """
    try:
        lines = state_file().read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    provider = lines[0].strip() if lines else ""
    if not provider:
        return None
    model = lines[1].strip() if len(lines) > 1 else ""
    free_only = True
    if len(lines) > 2:
        # Only an explicit "0" turns the filter off. Anything else — an empty
        # line, a truncated write — leaves it on, because free-only is the
        # default the operator runs and a corrupt file must not start spending.
        free_only = lines[2].strip() != "0"
    return provider, model, free_only


def write_last(provider_key: str, model: str, free_only: bool) -> None:
    """Record the pick so the next launch offers it as the default.

    Best-effort, like every other preference file: a read-only home must not
    break a launch that has already answered the question. ``sources`` is told
    as well, so the harness's own ``current-source`` agrees with the menu — a
    provider that does not remember its selection there (Anthropic, OpenAI,
    DeepSeek) simply has nothing to record.
    """
    try:
        home = _home()
        home.mkdir(parents=True, exist_ok=True)
        state_file().write_text(
            f"{provider_key}\n{model}\n{'1' if free_only else '0'}\n",
            encoding="utf-8",
        )
    except OSError:
        pass
    try:
        from . import providers as prov_mod
        from . import sources as sources_mod
        provider = prov_mod.BY_KEY.get(provider_key)
        if provider is not None and provider.remembers_selection:
            sources_mod.set_current(provider_key)
    except Exception:  # noqa: BLE001 - remembering is never worth a crash
        pass


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------

#: The menu's own width. Wide enough for the longest provider label and the
#: status column, narrow enough to read on a split terminal.
_WIDTH = 68


# --- colour -----------------------------------------------------------------
#
# The picker runs BEFORE the TUI, so it cannot borrow the app's palette object;
# it has to write its own ANSI. That was the reason it shipped with none at all
# ("deliberately plain"), which left the first screen an operator ever sees as
# an unthemed wall of white — the one surface that did not look like Lanthorn.
#
# These are the Zynu colours, the same values as ``theme.PALETTES["zynu"]``, so
# the menu and the shell that follows it are visibly one product. They are only
# emitted when the stream is a terminal: a colour sequence captured into a log
# or a pipe is worse than a plain menu, which is the constraint that made this
# plain in the first place. ``NO_COLOR`` is honoured for the same reason.
_COLOUR: dict[str, str] = {}
_COLOUR_ON = False


def _init_colour(stream: TextIO) -> None:
    """Decide once, from the stream itself, whether to emit ANSI."""
    global _COLOUR_ON
    _COLOUR.clear()
    _COLOUR_ON = False
    try:
        is_tty = bool(getattr(stream, "isatty", lambda: False)())
    except Exception:  # noqa: BLE001 - a stream that cannot answer is not a tty
        is_tty = False
    if not is_tty or os.environ.get("NO_COLOR"):
        return
    _COLOUR_ON = True
    _COLOUR.update({
        "reset": "\033[0m",
        "bold": "\033[1m",
        "dim": "\033[38;2;154;134;168m",      # #9a86a8
        "accent": "\033[38;2;255;143;216m",   # #ff8fd8
        "primary": "\033[38;2;246;230;244m",  # #f6e6f4
        "red": "\033[38;2;255;92;138m",       # #ff5c8a
        "amber": "\033[38;2;255;208;232m",    # #ffd0e8
        # The highlighted row is brighter text, not a filled block: a solid
        # bar across the row reads as a text field on terminals that render
        # background colours flatly, and on the dark themes it fights the rule
        # above it. Colour alone marks the row, so the glyph still carries it
        # for anyone whose terminal or NO_COLOR setting drops the colour.
        "sel": "\033[38;2;255;143;216m\033[1m",
    })


def _c(name: str) -> str:
    """One colour by name, or "" when colour is off."""
    return _COLOUR.get(name, "") if _COLOUR_ON else ""


def _off() -> str:
    return _COLOUR.get("reset", "") if _COLOUR_ON else ""


def _series(n: int) -> str:
    """The row label for row *n* (1-based): 1, 2, 3, …

    Numbers, not letters. What the operator reads first is the list of names,
    which is alphabetical; numbering the rows keeps that order legible instead
    of asking them to hold a letter-to-name mapping in their head.
    """
    return str(n) if n > 0 else "?"


def _label_index(text: str, count: int) -> int | None:
    """The 1-based row a typed label names, or None.

    The label is a number. A single letter still resolves, because it costs one
    branch and someone who learned the previous letter menu should not have to
    relearn it to pick a provider. Returns None when the text is neither, or
    when it names a row past the end.
    """
    word = (text or "").strip()
    if not word:
        return None
    if word.isdigit():
        value = int(word)
        return value if 1 <= value <= count else None
    if word.isalpha() and len(word) == 1:
        value = ord(word.upper()) - ord("A") + 1
        return value if 1 <= value <= count else None
    return None


def _rule(stream: TextIO) -> None:
    stream.write(f"{_c('dim')}{'─' * _WIDTH}{_off()}\n")


#: Seconds between painted rows during the reveal. Small enough to read as one
#: motion rather than a slideshow, large enough that a terminal which batches
#: its writes still shows the sweep instead of one flash.
REVEAL_STEP = 0.012


def _reveal(stream: TextIO, rows: list[str]) -> None:
    """Paint *rows* top to bottom with a short pause between them.

    The menu used to appear all at once, which on a fast terminal is a single
    repaint — the whole screen changes in one frame and nothing reads as
    "opening". Rows arriving in sequence is the animation the Zynu-Claude
    wrapper's own UI has, and it costs one sleep per row on a menu the operator
    is about to read anyway.

    Skipped entirely when colour is off, because that is also the signal that
    this is not an interactive terminal: a paused paint into a pipe is just a
    slower pipe.
    """
    if not _COLOUR_ON:
        for row in rows:
            stream.write(row)
        stream.flush()
        return
    for row in rows:
        stream.write(row)
        stream.flush()
        time.sleep(REVEAL_STEP)


def _head(stream: TextIO, title: str, sub: str = "", reveal: bool = False) -> None:
    """The banner every menu opens with, matching the launcher's own layout."""
    lead = ["\n"] + [f"{_c('dim')}{'─' * _WIDTH}{_off()}\n"]
    title_row = (
        f"  {_c('accent')}✿{_off()}  "
        f"{_c('bold')}{_c('primary')}Lanthorn{_off()}"
        f"{_c('dim')} · {_off()}{_c('primary')}{title}{_off()}\n")
    rows = lead + [title_row]
    if sub:
        rows.append(f"     {_c('dim')}{sub}{_off()}\n")
    rows.append(f"{_c('dim')}{'─' * _WIDTH}{_off()}\n")
    if reveal:
        _reveal(stream, rows)
    else:
        for row in rows:
            stream.write(row)


def _ask(prompt: str, stream_in: TextIO, stream_out: TextIO) -> str | None:
    """One line of input. ``None`` means the stream ended; ``""`` means Enter.

    The distinction is load-bearing: Enter takes the default row, while EOF
    (a closed terminal, a caller that closed its pipe) means nobody is there
    to answer and the picker must stop rather than spin on an empty read.
    """
    stream_out.write(prompt)
    stream_out.flush()
    line = stream_in.readline()
    if line == "":
        return None
    return line.strip()


def _default_model_for(provider) -> str:
    """The provider's own default id, for a catalog that cannot be listed.

    Read off the module by name, the way the rest of the harness reads a
    provider's constants. An empty answer is honest — a provider with no
    default leaves the model to the catalog's first row, which is a better
    guess than anything this module could invent.
    """
    try:
        return str(getattr(provider.mod(), "DEFAULT_MODEL", "") or "")
    except Exception:  # noqa: BLE001 - a module that will not import
        return ""


def _key_hint(provider) -> str:
    """How the operator adds this provider's key, in one line."""
    return (f"/connect {provider.key} <key>"
            if not provider.keyless else "no key needed")


# ---------------------------------------------------------------------------
# the picker
# ---------------------------------------------------------------------------


def pick(
    stream_in: TextIO | None = None,
    stream_out: TextIO | None = None,
    fetcher: Fetcher | None = None,
) -> tuple[str, str] | None:
    """Ask for a provider, then a model. ``None`` when there is nobody to ask.

    Returns ``(provider_key, model_id)``. A returned model may be ``""`` when
    the operator accepted the provider's own default (or the catalog could not
    be read and nothing was typed), which the caller passes through as "leave
    the model alone".

    Non-interactive by construction: both streams must be terminals, or the
    function returns immediately without printing. That is what keeps
    ``lanthorn | tee log``, a cron entry, and an editor's shell command
    working exactly as they did before this module existed.

    Colour is decided from the output stream, not from the environment: the
    picker may run through a wrapper that captures one stream and shows the
    other, and a stray escape sequence in captured output is worse than a menu
    marked up with spacing alone. ``NO_COLOR`` is honoured for the same reason.
    """
    stream_in = stream_in if stream_in is not None else sys.stdin
    stream_out = stream_out if stream_out is not None else sys.stdout
    if not (_is_tty(stream_in) and _is_tty(stream_out)):
        return None
    if fetcher is None:
        fetcher = _registry_fetcher

    try:
        from . import providers as prov_mod
        from . import sources as sources_mod
    except Exception:  # noqa: BLE001 - an import failure is "no picker", not a crash
        return None

    last = read_last()
    remembered_key = last[0] if last else ""
    remembered_model = last[1] if last else ""
    free_only = last[2] if last else True

    # The route the session would start on without this picker, read from the
    # environment the launcher has already sourced. It marks the active row so
    # "keep what I have" is visible rather than guessed.
    base_url = (os.environ.get("ANTHROPIC_BASE_URL")
                or os.environ.get("OPENAI_BASE_URL") or "")
    active_key = ""
    for provider in prov_mod.PROVIDERS:
        try:
            if provider.active(base_url):
                active_key = provider.key
                break
        except Exception:  # noqa: BLE001 - an unaskable provider is not active
            continue

    # Alphabetical by KEY, which is the leftmost column and the word the
    # operator types. Sorting by the display label put a provider whose label
    # starts with a different letter (MoonMath is shown as "Zro") at the end of
    # a list whose first column still read a…u…z, so the ordering looked broken
    # even though it was not. The row number is positional: it is assigned after
    # the sort and means nothing once the list changes length.
    providers = sorted(prov_mod.PROVIDERS, key=lambda p: p.key.casefold())
    if not providers:
        return None

    default_n = 1
    for i, provider in enumerate(providers, start=1):
        if provider.key == remembered_key:
            default_n = i
            break
    else:
        if active_key:
            for i, provider in enumerate(providers, start=1):
                if provider.key == active_key:
                    default_n = i
                    break

    while True:
        chosen = _choose_provider(
            providers, prov_mod, default_n, active_key, remembered_key,
            free_only, stream_in, stream_out,
        )
        if chosen is None:
            return None
        provider, free_only = chosen

        result = _choose_model(
            provider, prov_mod, fetcher, remembered_model if
            provider.key == remembered_key else "",
            free_only, stream_in, stream_out,
        )
        if result is None:
            return None
        if result == "__BACK__":
            # The provider menu's last row is a real row, so "back" is where a
            # mistyped provider is corrected rather than a launch aborted.
            continue
        model, free_only = result

        write_last(provider.key, model, free_only)
        if not prov_mod.status(provider)[0] and not provider.keyless:
            # Say it here, where the choice was just made, rather than letting
            # a session open on a provider that will 401 on its first turn.
            stream_out.write(
                f"     no {provider.label} key yet — add one in the TUI with "
                f"{_key_hint(provider)}\n")
        return provider.key, model


def _choose_provider(
    providers: Iterable, prov_mod, default_n: int, active_key: str,
    remembered_key: str, free_only: bool, stream_in: TextIO, stream_out: TextIO,
):
    """The provider menu. Returns ``(provider, free_only)`` or ``None``."""
    rows = list(providers)
    back_n = len(rows) + 1
    _init_colour(stream_out)

    # Measured, never hardcoded: a new provider with a long label must not
    # push the status column off the row.
    key_w = max([len(p.key) for p in rows] + [3])
    label_w = max([len(p.label) for p in rows] + [5])

    painted = False
    while True:
        # Only the first paint animates. A redraw after a rejected answer is a
        # correction, not an opening, and replaying the reveal would make the
        # menu look like it restarted.
        _head(
            stream_out, "select a provider",
            f"free-only {'on' if free_only else 'off'} · "
            "the route this session starts on",
            reveal=not painted,
        )
        painted = True
        for i, provider in enumerate(rows, start=1):
            try:
                has_key, _origin = prov_mod.status(provider)
            except Exception:  # noqa: BLE001 - an unreadable key is "no key"
                has_key = False
            if provider.keyless:
                state = "no key needed"
            elif has_key:
                state = "key stored"
            else:
                state = "no key"
            mark = "✦" if i == default_n else " "
            active = "◉" if provider.key == active_key else " "
            tag = "  (last used)" if provider.key == remembered_key else ""
            label = _series(i)
            # The row the operator is on is whichever is both the remembered
            # pick and the marked default; that one gets the filled block, so
            # Enter's answer is visible rather than inferable from a glyph.
            if i == default_n:
                bar = _c("sel")
                stream_out.write(
                    f"{bar}   {mark} {active} {label:>2}.  "
                    f"{provider.key:<{key_w}}  {provider.label:<{label_w}}  "
                    f"{state}{tag}{_off()}\n")
                continue
            state_col = _c("primary") if has_key else _c("dim")
            stream_out.write(
                f"   {_c('accent')}{mark}{_off()} {active} "
                f"{_c('dim')}{label:>2}.{_off()}  "
                f"{_c('bold')}{_c('primary')}{provider.key:<{key_w}}{_off()}"
                f"  {_c('dim')}{provider.label:<{label_w}}{_off()}  "
                f"{state_col}{state}{_off()}"
                f"{_c('amber')}{tag}{_off()}\n")
        stream_out.write(
            f"       {_c('dim')}{_series(back_n):>2}.{_off()}  "
            f"{_c('dim')}back — start with the current route{_off()}\n")
        _rule(stream_out)
        stream_out.write(
            f"    {_c('dim')}enter = the marked row · 1–{back_n} = choose · "
            f"* = free-only · name = choose · q = back{_off()}\n")
        reply = _ask(f"  choose 1–{back_n} [{default_n}]: ",
                     stream_in, stream_out)
        if reply is None:
            return None
        if reply == "":
            return rows[default_n - 1], free_only

        lowered = reply.lower()
        if lowered in ("q", "quit", "back"):
            return None
        if lowered in ("*", "!", "free"):
            # NOT `f`: with rows labelled A, B, C …, `F` is row six, and a
            # toggle that swallowed it made the sixth provider unselectable by
            # its own label. The word "free" still works for anyone who types
            # it, and `*` is the documented key. Free-only belongs on this
            # screen at all because whether a free tier exists is a property of
            # the provider, not of one model.
            free_only = not free_only
            continue
        picked = _label_index(reply, back_n)
        if picked is not None:
            if picked <= len(rows):
                return rows[picked - 1], free_only
            if picked == back_n:
                return None
        found = prov_mod.find(reply)
        if found is not None:
            return found, free_only
        stream_out.write(f"    not a provider: {reply}\n")


def _choose_model(
    provider, prov_mod, fetcher: Fetcher, remembered_model: str,
    free_only: bool, stream_in: TextIO, stream_out: TextIO,
):
    """The model menu for *provider*.

    Returns ``(model, free_only)``, the sentinel ``"__BACK__"`` for the provider
    menu, or ``None`` to stop. A catalog that cannot be read falls through to a
    typed id rather than a crash: an unreachable provider must cost the list,
    not the launch.
    """
    # Called directly (tests do) rather than through the provider menu, so the
    # colour decision has to be made here too. Idempotent: a second call is a
    # no-op because the stream is the same one.
    if not _COLOUR:
        _init_colour(stream_out)
    try:
        found = prov_mod.resolve(provider)
    except Exception:  # noqa: BLE001 - an unreadable key is "no key"
        found = None
    key = found[0] if found else ""

    try:
        ids, free_ids, error = fetcher(provider, key)
        ids = [str(i) for i in (ids or []) if str(i).strip()]
        free_ids = [str(i) for i in (free_ids or []) if str(i).strip()]
    except Exception as exc:  # noqa: BLE001 - a bad fetcher is still no catalog
        ids, free_ids, error = [], [], str(exc)

    if not ids:
        return _typed_model(provider, error, free_only, stream_in, stream_out)

    free_set = set(free_ids)
    note = ""
    painted = False
    while True:
        if free_only and free_set:
            shown = [i for i in ids if i in free_set]
            note = ""
        elif free_only and not free_set:
            # Refusing to show anything would make a provider with no free tier
            # unreachable from the launcher. Say the filter found nothing and
            # show the catalog, which is what the wrapper does for NVIDIA.
            shown = list(ids)
            note = "no free models listed — showing all"
        else:
            shown = list(ids)
            note = ""

        default_n = 1
        if remembered_model and remembered_model in shown:
            default_n = shown.index(remembered_model) + 1

        back_n = len(shown) + 1
        sub = f"{provider.label} · {len(shown)} model(s)"
        if note:
            sub += f" · {note}"
        _head(stream_out, "select a model", sub, reveal=not painted)
        painted = True
        for i, model_id in enumerate(shown, start=1):
            mark = "✦" if i == default_n else " "
            price = "free" if model_id in free_set else ""
            label = _series(i)
            if i == default_n:
                stream_out.write(
                    f"{_c('sel')}   {mark} {label:>3}.  "
                    f"{model_id:<44}  {price}{_off()}\n")
                continue
            stream_out.write(
                f"   {_c('accent')}{mark}{_off()} "
                f"{_c('dim')}{label:>3}.{_off()}  "
                f"{_c('primary')}{model_id:<44}{_off()}  "
                f"{_c('accent') if price else ''}{price}{_off()}\n")
        stream_out.write(
            f"     {_c('dim')}{_series(back_n):>3}.{_off()}  "
            f"{_c('dim')}back — choose another provider{_off()}\n")
        _rule(stream_out)
        stream_out.write(
            f"    {_c('dim')}enter = the marked row · 1–{back_n} = choose · "
            f"* = free-only ({'on' if free_only else 'off'}) · "
            f"b = back{_off()}\n")
        reply = _ask(f"  choose 1–{back_n} [{default_n}]: ",
                     stream_in, stream_out)
        if reply is None:
            return None
        if reply == "":
            return shown[default_n - 1], free_only
        lowered = reply.lower()
        if lowered in ("b", "back", "q"):
            return "__BACK__"
        if lowered in ("*", "!", "free"):
            # Same reason as the provider list: `F` is a row label here too.
            free_only = not free_only
            continue
        picked = _label_index(reply, back_n)
        if picked is not None:
            if picked <= len(shown):
                return shown[picked - 1], free_only
            if picked == back_n:
                return "__BACK__"
        if reply in ids:
            return reply, free_only
        stream_out.write(f"    not a model: {reply}\n")


def _typed_model(provider, error: str, free_only: bool,
                 stream_in: TextIO, stream_out: TextIO):
    """The degraded path: type a model id when the catalog cannot be listed.

    *free_only* is passed through rather than forced, so a filter turned off
    on the provider screen is still off when the chosen row is written back —
    otherwise a toggle the operator made would silently reset on this path only.
    """
    default = _default_model_for(provider)
    _head(stream_out, "model id",
          f"{provider.label} · catalog unavailable"
          + (f" · {error}" if error else ""))
    stream_out.write(
        f"    type a model id, or press enter for {default or 'the default'}\n")
    reply = _ask("  model: ", stream_in, stream_out)
    if reply is None:
        return None
    chosen = reply or default
    return chosen, free_only


def _is_tty(stream) -> bool:
    """Whether *stream* is a terminal, tolerating a stub with no ``isatty``."""
    try:
        return bool(stream.isatty())
    except Exception:  # noqa: BLE001 - a stream that cannot answer is not one
        return False


def _registry_fetcher(provider, key: str):
    """The catalog through the registry's own accessor — no second client.

    ``providers.models`` already knows that a module's fetcher may take a key
    or not, that a module may have no fetcher, and that a network failure is
    reported rather than raised. Reimplementing any of that here is how the
    picker and ``/models`` would drift apart.
    """
    from . import providers as prov_mod
    return prov_mod.models(provider, key=key or None)


# ---------------------------------------------------------------------------
# the launcher's entry point
# ---------------------------------------------------------------------------


def _shell_quote(value: str) -> str:
    """Quote *value* for ``eval`` in the launcher's bash.

    Single quotes around everything, with an embedded quote spelled the one way
    POSIX allows. Model ids and base URLs are tame, but a key can contain
    anything the provider chose, and a key that is mis-quoted is a 401 that
    looks like a bad credential.
    """
    return "'" + str(value).replace("'", "'\\''") + "'"


def shell_exports(provider_key: str, model: str) -> str:
    """The ``export`` lines a session on *provider_key* needs.

    Built from :func:`providers.env_for`, which is the project's own answer to
    "what environment does a session on this provider run with" — including the
    ``ANTHROPIC_*``/``OPENAI_*`` pair for a provider whose protocol is one or
    the other. An empty result means the provider is unknown and the caller
    should start the harness on whatever route it already had.
    """
    try:
        from . import providers as prov_mod
    except Exception:  # noqa: BLE001 - no registry, no exports
        return ""
    provider = prov_mod.BY_KEY.get(provider_key)
    if provider is None:
        return ""
    try:
        found = prov_mod.resolve(provider)
    except Exception:  # noqa: BLE001 - an unreadable key is no key
        found = None
    env = prov_mod.env_for(provider, found[0] if found else "")
    # A route that runs a local proxy is exported as the proxy's address, and
    # by the time this picker runs the launcher has already done its
    # proxy-start pass — so a route picked here would be a dead endpoint. Say
    # so plainly rather than opening a session that 502s on its first turn,
    # and still export it: the proxy may already be up, which only the
    # operator can know.
    if "localhost:" in env.get("ANTHROPIC_BASE_URL", "") \
            or "127.0.0.1:" in env.get("ANTHROPIC_BASE_URL", ""):
        print(
            f"lanthorn: {provider.label} runs a local proxy that is not "
            "started by this pick — start it with "
            f"LANTHORN_NO_PROXY=0 lanthorn, or pick a direct route.",
            file=sys.stderr,
        )
    # Always set, even empty: an inherited ANTHROPIC_MODEL names a model this
    # provider may not serve, and an empty value falls through to the harness's
    # own default rather than being carried over.
    env["ANTHROPIC_MODEL"] = model
    return "\n".join(f"export {name}={_shell_quote(value)}"
                     for name, value in env.items())


def main(argv: list[str] | None = None) -> int:
    """``python -m lanthorn.pick`` — the launcher's entry point.

    Exports go to stdout (the launcher captures them); the menu is drawn on
    stderr, which is still the terminal. That split is what lets a command
    substitution carry the answer without the menu ending up inside it.

    Exit status is always 0 when there is nothing to report — a non-TTY run, a
    back row, a closed stream — because "no pick" is a normal outcome the
    launcher is expected to ignore, not an error to die on.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    as_shell = "--shell" in args
    result = pick(stream_out=sys.stderr if as_shell else sys.stdout)
    if result is None:
        return 0
    provider_key, model = result
    if as_shell:
        exports = shell_exports(provider_key, model)
        if exports:
            print(exports)
    else:
        print(f"{provider_key}\t{model}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
