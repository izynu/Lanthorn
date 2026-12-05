"""Inline completion popup for the prompt.

Two triggers:

* a leading ``/``       → slash-command menu (opens as soon as the slash is typed)
* ``@`` anywhere in the line → file / directory picker rooted at the working
  directory, opened by the bare ``@`` and then narrowed as the path is typed

The popup renders as a bordered panel docked just above the prompt, and never
takes focus — the ``Input`` keeps it, so typing continues to work normally.
Up/Down move the selection, Tab/Enter accept, Esc dismisses.

The selection logic — what a query offers and in what order — is module-level
and free of widget state, so it can be exercised without a running app; the
class below is only the data holder and the renderer.
"""

from __future__ import annotations

import os
from pathlib import Path

from rich.text import Text
from textual.containers import VerticalScroll
from textual.widgets import Static

from ..osint import KIND_ORDER as OSINT_KIND_ORDER
from ..theme import THEME_NAMES, Palette

# (command, description)
SLASH_COMMANDS: list[tuple[str, str]] = [
    ("/help", "show the command reference"),
    ("/mode", "switch mode: auto | edits | plan | auto-run | danger | uncensored | blackhat"),
    ("/model", "show or switch the model"),
    ("/cost", "session token and cost breakdown"),
    ("/scope", "show scope guard status"),
    ("/rain", "toggle the matrix-rain background"),
    ("/skills", "attach an installed skill to the next turn"),
    ("/think", "toggle showing the model's own reasoning"),
    ("/effort", "raise or lower how hard the model thinks: low | medium | high | off"),
    ("/theme", "switch palette: zynu | plain | green | amber | cyan | … —"
               " press tab for the full list"),
    ("/source-logfare", "switch upstream to Logfare (direct, all models)"),
    ("/logfare-api-setup", "use your own Logfare key (none ships)"),
    ("/logfare-models", "fetch the live catalog; show what is up"),
    ("/source-numes", "switch upstream to Numes (direct, your key)"),
    ("/numes-api-setup", "store or clear your Numes key (sk-numes-v1-…)"),
    ("/numes-models", "live Numes catalog — 300+ models, free ids first"),
    ("/source-source", "show upstream sources and status"),
    ("/protocol", "which wire protocol the endpoint speaks"),
    ("/connect", "store an API key for any provider, in one place"),
    ("/prompt", "show, set or clear your own system prompt"),
    ("/openai-endpoint", "talk Chat Completions to any OpenAI-compatible endpoint"),
    ("/source-tokenharbour", "switch upstream to TokenHarbour (hosted)"),
    ("/source-openrouter", "switch upstream to OpenRouter (hosted)"),
    ("/source-unorouter", "switch upstream to UnoRouter (hosted, free models)"),
    ("/source-aihubmix", "switch upstream to AIHubMix (hosted, free models)"),
    ("/source-beatapi", "switch upstream to BeatAPI (hosted, free models)"),
    ("/source-moonmath", "switch upstream to Zro (hosted, free daily models)"),
    ("/source-iteracompute", "switch upstream to IteraCompute (local proxy, free models)"),
    ("/source-infronai", "switch upstream to InfronAI (local proxy, free models)"),
    ("/source-nvidia", "switch upstream to NVIDIA NIM (direct, free dev tier)"),
    ("/source-wandb", "switch upstream to wandb.ai inference (direct, free)"),
    ("/source-deepseek", "talk DeepSeek on wandb.ai inference — operator key"),
    ("/source-wanbd", "talk wandb.ai inference — your own key"),
    ("/source-inferx", "switch upstream to InferX (direct, tenant key)"),
    ("/source-inferbase", "switch upstream to Inferbase (direct, free price band)"),
    ("/source-flex", "switch upstream to the Flex playground (direct, no key, chat only)"),
    ("/source-gemini", "switch upstream to Google Gemini (direct, free AI Studio tier)"),
    ("/source-antseed", "switch upstream to AntSeed (local buyer, free peers)"),
    ("/tokenharbour-api-setup", "store your TokenHarbour API key"),
    ("/tokenharbour-models", "fetch the live catalog; show what is free"),
    ("/openrouter-api-setup", "store your OpenRouter API key"),
    ("/unorouter-api-setup", "store your UnoRouter API key"),
    ("/unorouter-models", "the live free catalog — what is free and usable"),
    ("/aihubmix-api-setup", "store your AIHubMix API key"),
    ("/aihubmix-models", "the live free catalog — what is free and usable"),
    ("/beatapi-api-setup", "store your BeatAPI API key"),
    ("/beatapi-models", "the live free catalog — what is free and usable"),
    ("/moonmath-api-setup", "store your Zro (MoonMath.ai) API key"),
    ("/moonmath-models", "the Free plan's models — what is free and usable"),
    ("/iteracompute-api-setup", "store your IteraCompute API key"),
    ("/iteracompute-models", "the live free catalog — what is free and usable"),
    ("/infronai-api-setup", "store your InfronAI API key"),
    ("/infronai-models", "the live free catalog — what is free and usable"),
    ("/nvidia-api-setup", "store your NVIDIA API key (free developer tier)"),
    ("/nvidia-models", "the live catalog — what this harness can drive"),
    ("/wandb-api-setup", "store your wandb.ai inference API key"),
    ("/wandb-models", "the live catalog — what this harness can drive"),
    ("/inferx-api-setup", "store your InferX API key (model.inferx.net)"),
    ("/inferx-models", "the live catalog — what this harness can drive"),
    ("/inferbase-api-setup", "store your Inferbase API key (api.inferbase.ai)"),
    ("/inferbase-models", "the live catalog — every model, priced, free band first"),
    ("/flex-models", "the playground's twelve models and its three hard limits"),
    ("/antseed-models", "list AntSeed's free models, with the peer to pin"),
    ("/ldxhub-api-setup", "store your LDXHub API key (document jobs)"),
    ("/ldxhub-models", "LDXHub models/engines — pick the default per service"),
    ("/gemini-api-setup", "store your Google AI Studio key (free tier)"),
    ("/gemini-models", "the live catalog — what the free tier can actually call"),
    ("/models", "free models of an upstream — /models [source]"),
    ("/panes", "re-open this session under tmux"),
    ("/source-opencode", "open opencode behind a fresh rotating IP"),
    ("/save", "write the session to disk"),
    ("/load", "restore a saved session"),
    ("/compact", "summarise history to free context"),
    ("/limits", "context window, round caps and timeouts"),
    ("/mcp", "connect MCP servers — their tools join the tool set"),
    ("/team", "fan the task out across parallel agents"),
    ("/osint", "open-source recon on a target"),
    ("/osint-tree", "re-show a finished recon as a result tree"),
    ("/leadgen", "local leads: passive audit + outreach drafts"),
    ("/shodan-api-setup", "store your Shodan API key"),
    ("/shodan-cam-search", "exposed IP cameras, then analyse the result"),
    ("/shodan-scada-search", "exposed ICS / SCADA — PLCs, RTUs, HMIs"),
    ("/shodan-db-search", "exposed databases — Mongo, ES, Redis, SQL"),
    ("/shodan-rdp-search", "exposed RDP and VNC services"),
    ("/shodan-router-search", "exposed routers, firewalls and VPNs"),
    ("/shodan-vuln-search", "hosts Shodan flagged with a known CVE"),
    ("/shodan-search", "run any Shodan query verbatim, then analyse"),
    ("/phish", "clone a login page and harvest creds"),
    ("/image-gen", "generate an image from a prompt — saves under images/"),
    ("/payload", "build a payload for a file extension — apk, exe, elf, php…"),
    ("/obfuscate", "run a payload through one or more msfvenom encoders"),
    ("/scope-validator", "paste a programme overview → scope files + ranked targets"),
    ("/bug-hunt", "recon, then one wave of 10 agents"),
    ("/ad", "Active Directory campaign — gated and interlocked"),
    ("/reverse-engineer", "map an artifact, then choose what to change"),
    ("/reverse-engineer-tools", "RE tooling: what is here, what is missing"),
    ("/crack", "crack hashes offline — CPU only, budgeted"),
    ("/stop-hunt", "end a running hunt"),
    ("/summary-hunt", "the hunt report — what each wave did"),
    ("/report-bug-hunt", "evidence-only report, every wave"),
    ("/findings", "the hunt finding tracker"),
    ("/clear", "wipe transcript and history"),
    ("/copy", "copy the selection or whole transcript (ctrl+shift+c · ctrl+y)"),
    ("/editor", "edit the prompt in $VISUAL/$EDITOR (ctrl+x then e)"),
    ("/oc", "OpenCode bridge — provider, model and session counts"),
    ("/oc-models", "every model the sidecar can route to, free ones first"),
    ("/oc-sessions", "the sidecar's SQLite sessions"),
    ("/exit", "leave the harness"),
]

MODE_NAMES = ["auto", "edits", "plan", "auto-run", "danger", "uncensored",
              "blackhat"]
# THEME_NAMES is imported from theme.py rather than declared here, so the popup
# and `/theme` cannot disagree about which themes exist — the two lists had
# already drifted apart once.

MAX_ROWS = 14
MAX_FILES = 200

#: The value a "back" row carries. It cannot collide with a real model id or
#: slash command, and the app recognises it in place of a name: selecting it
#: clears the sub-argument list and returns to the parent command menu. The
#: operator asked for this in as many words — "add back column also" — because
#: once you were in `/model ` there was no key that took you out again short of
#: deleting the text.
BACK_VALUE = "\x00back"

#: Width used to lay rows out before the popup has been measured. The first
#: paint happens while the widget is still hidden, when its size is zero; a
#: repaint runs once it is on screen and corrects this to the real width.
_FALLBACK_WIDTH = 80

#: ``command -> (group key, group label)`` from the `/help` reference. Filled
#: lazily by :func:`_command_groups`.
_GROUPS: dict[str, tuple[str, str]] | None = None


def _command_groups() -> dict[str, tuple[str, str]]:
    """The `/help` grouping, as a lookup keyed by bare command.

    Imported lazily rather than at module scope: ``app`` imports this module,
    so a top-level import of ``HELP_GROUPS`` would be a cycle. Deferring it to
    first use is the same trick ``refresh_for`` uses for ``sources``. The
    reference stays the single source of the grouping, so the popup cannot
    drift from `/help` about which section a command belongs to. A missing app
    (the module is exercised on its own in tests) degrades to no group label.
    """
    global _GROUPS
    if _GROUPS is None:
        try:
            from .app import HELP_GROUPS

            _GROUPS = {
                command.split()[0]: (key, label)
                for key, label, _blurb, rows in HELP_GROUPS
                for command, _desc in rows
            }
        except Exception:  # noqa: BLE001 - a label is not worth a crash
            _GROUPS = {}
    return _GROUPS


def _fit(text: str, width: int) -> str:
    """*text* clipped to *width* cells, with an ellipsis when it had to be cut."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width == 1:
        return "…"
    return text[: width - 1] + "…"


def _lifted_bg(palette: Palette) -> str:
    """The palette background lifted a few steps, for the selected row.

    Same idea as the status pill in ``widgets.py``: the list floats over the
    transcript, and a selection bar needs to read as a band rather than as
    brighter text. Kept in the palette's own background so the popup stays a
    single surface in every theme.
    """
    from rich.color import Color as RichColor

    try:
        base = RichColor.parse(palette.bg)
        r, g, b = base.red, base.green, base.blue
        if r is None or g is None or b is None:
            return palette.bg
        return "#%02x%02x%02x" % (min(255, r + 20), min(255, g + 20),
                                  min(255, b + 20))
    except Exception:  # noqa: BLE001 - a named or odd colour degrades to bg
        return palette.bg

#: Never descended into. These are the directories whose contents are not what
#: anyone means by "the files in this project", and on a real repo they are the
#: bulk of it.
_SKIP_DIRS = frozenset({
    ".git", "__pycache__", "node_modules", ".venv", "venv", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", "dist", "build", ".tox", ".idea",
})


def _walk(base: Path, label: str = "", limit: int = MAX_FILES) -> list[str]:
    """Up to *limit* entries under *base*, each prefixed with *label*.

    Walks with ``os.walk`` rather than ``sorted(base.rglob("*"))``: sorting a
    generator materialises the WHOLE tree first, so the ``limit`` check could
    only ever run after every path had been visited — on a large repo that is a
    visible stall the first time the popup opens. os.walk prunes as it goes, so
    the work is genuinely bounded by *limit*.

    The result is still sorted for a stable display order, which sorts only the
    (at most *limit*) entries actually collected. Directories carry a trailing
    slash, which is how the rest of this module tells them from files.

    Paths always use forward slashes. ``str(Path(...))`` is backslash-separated
    on Windows, which broke two things there: the operator saw ``docs\\guide.md``
    in the popup, and every prefix test (``_iter_under``, ``_split``, ranking)
    was written against the slash form the rest of the module speaks.
    """
    out: list[str] = []
    try:
        for dirpath, dirnames, filenames in os.walk(base):
            # Prune in place so os.walk never descends into heavy directories.
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
            here = Path(dirpath)
            for name in dirnames:
                if len(out) >= limit:
                    return sorted(out)
                try:
                    rel = (here / name).relative_to(base).as_posix()
                except ValueError:
                    continue
                out.append(label + rel + "/")
            for name in sorted(filenames):
                if len(out) >= limit:
                    return sorted(out)
                try:
                    rel = (here / name).relative_to(base).as_posix()
                except ValueError:
                    continue
                out.append(label + rel)
    except Exception:
        pass
    return sorted(out)


def _iter_files(root: Path, limit: int = MAX_FILES) -> list[str]:
    """Up to *limit* paths under *root*, relative to it, heavy directories skipped."""
    return _walk(Path(root).resolve(), "", limit)


def _iter_under(root: Path, prefix: str, limit: int = MAX_FILES) -> list[str]:
    """Up to *limit* paths under ``root/prefix``, still relative to *root*.

    This exists because the flat pool is capped. On a tree larger than
    ``MAX_FILES`` the entries a typed path segment is aiming at can be missing
    from that pool entirely, so ``@lanthorn/ui/app`` would offer nothing at all
    — the one query where the operator knows exactly what they want. Walking
    the named subtree is bounded by the same *limit*: it visits one directory
    branch, not the tree.

    Anything that is not a directory inside *root* returns ``[]``. The prefix is
    operator-typed text, and ``/etc`` or ``../../..`` has to mean "no such
    directory here" rather than "walk the filesystem". Resolving before the
    containment check is what makes a symlink out of the tree read the same way.
    """
    root = Path(root).resolve()
    segments = prefix.split("/")
    # The skip list is a prune on the walk, and a prefix that names one of
    # those directories is asking for exactly the thing the prune refuses —
    # `.git/` would otherwise offer 168 object files, and `node_modules/` is
    # worse. Refused here rather than filtered out later, so the walk that
    # would have produced them never starts.
    if (not prefix or prefix.startswith("/") or ".." in segments
            or segments[0] in _SKIP_DIRS):
        return []
    try:
        base = (root / prefix).resolve()
    except OSError:
        return []
    if base == root or not base.is_dir() or not base.is_relative_to(root):
        return []
    return _walk(base, prefix + "/", limit)


def _split(path: str) -> tuple[str, str]:
    """``(name, parent)`` for display, keeping a directory's trailing slash.

    Rows render as the name with its directory dimmed beside it. The row is the
    same path either way, but a deep tree is unreadable when every entry opens
    with the same four segments and the part that differs sits off the edge.
    """
    is_dir = path.endswith("/")
    body = path[:-1] if is_dir else path
    if "/" not in body:
        return (path, "")
    parent, _, name = body.rpartition("/")
    return (name + ("/" if is_dir else ""), parent + "/")


def _is_subsequence(needle: str, haystack: str) -> bool:
    """Whether every character of *needle* appears in *haystack*, in order."""
    it = iter(haystack)
    # `ch in it` scans the iterator and consumes what it passes, so each
    # character is only ever matched against what follows the previous one.
    return all(ch in it for ch in needle)


def _match_rank(path: str, query: str) -> tuple[int, int] | None:
    """How well *path* answers a lowercased *query*. Lower is better.

    Plain substring matching — what this did before — ranks every hit equally
    and then falls back on walk order, so the file the operator is aiming at
    can sit below the fold behind one they were not. The tiers are ordered by
    how much of the typed text the *name* itself accounts for: a name starting
    with it beats a name containing it, which beats a match anywhere in the
    path. The second element breaks ties toward the shallower path.
    """
    name = path[:-1] if path.endswith("/") else path
    base = name.rsplit("/", 1)[-1].lower()
    low = path.lower()
    if base.startswith(query):
        return (0, len(path))
    if query in base:
        return (1, len(path))
    if low.startswith(query):
        return (2, len(path))
    if query in low:
        return (3, len(path))
    # Last resort, and only for a query long enough to mean something: a single
    # character is a subsequence of nearly every path, which fills the popup
    # with noise instead of narrowing it.
    if len(query) > 1 and _is_subsequence(query, low):
        return (4, len(path))
    return None


def _at_token(text: str, cursor: int) -> int | None:
    """Index of the ``@`` whose mention the cursor sits in, or ``None``.

    Scans back from the cursor, not from the end of the line, so the popup
    follows the mention being edited rather than whichever ``@`` happens to be
    furthest right — and so editing the middle of a prompt still offers the
    token under the caret.
    """
    for i in range(min(cursor, len(text)) - 1, -1, -1):
        ch = text[i]
        if ch == "@":
            return i
        if ch in " \t":
            return None
    return None


def file_candidates(pool: list[str], root: Path,
                    query: str) -> tuple[list[tuple[str, str]], str]:
    """What to offer for a file *query*: ``(value, subject)`` pairs and what to score.

    A query naming a real directory descends into it and scores only the rest,
    so ``@lanthorn/ui/ap`` ranks ``.../app.py`` on ``ap`` rather than on the
    whole typed string. That is what keeps the popup usable past the first
    level. Anything else is scored against the flat pool exactly as typed, so a
    partial path segment with no directory behind it (``@ui/comp``) still finds
    its file.
    """
    if "/" in query:
        head, _, tail = query.rpartition("/")
        sub = _iter_under(root, head)
        if sub:
            cut = len(head) + 1
            return ([(v, v[cut:]) for v in sub], tail)
    return ([(v, v) for v in pool], query)


def _rank_args(pool: list[str], arg: str) -> list[tuple[str, str]]:
    """Sub-arguments matching *arg*, best first, with fuzzy matching.

    A plain ``startswith`` made every choice a typing test: an operator who
    wanted ``deepseek/deepseek-v4.1-flash:free`` had to type it from the front,
    and a connector list was unreachable unless the first letter was known.
    Fuzzy subsequence matching means ``dsv4`` finds it, and the metric scores
    contiguous runs and word starts first so the obvious choice tops the list.
    """
    from .palette_cmd import fuzzy

    if not arg:
        return [(a, "") for a in pool]
    scored: list[tuple[int, int, str]] = []
    for i, name in enumerate(pool):
        if name == arg:
            continue
        hit = fuzzy(arg, name)
        if hit is None:
            continue
        score, _idx = hit
        scored.append((-score, i, name))
    scored.sort()
    return [(name, "") for _s, _i, name in scored]


class CompletionPopup(VerticalScroll):
    """Floating list of completions; does not take focus."""

    DEFAULT_CSS = """
    CompletionPopup {
        display: none;
        /* Floating over the transcript, not inside the dock: a list in the
           dock's flow would push the prompt off the bottom of the screen.
           Anchored to the BOTTOM of its container so it opens upward out of
           the field; the offset clears the footer, the composer and the
           status strip, which are the rows between the transcript and the
           prompt it belongs to. */
        dock: bottom;
        /* The rows between the field and the transcript: the composer (2),
           its one-row gap (1), the footer (1), and one clear row above the
           popup itself. It used to clear eight, which was the height of the
           old six-row composer — with the composer now a single line the list
           floated four rows above the field it belongs to. */
        offset-y: -5;
        height: auto;
        max-height: 16;
        /* The input spans the width, so the popup does too: the list reads as
           coming out of the field above it. Borderless, because the input's
           frame is the only one on the screen. */
        border: none;
        /* On the `main` layer, like the transcript and the dock. A screen
           child with no layer of its own is placed on the screen's default
           layer, which on this shell is BELOW the rain canvas — the list had
           content and reported itself visible while the rain painted over
           every row of it. */
        layer: overlay;
        margin: 0 1;
        background: $panel;
        /* `padding` was set to 0 1 while the children were laid out from the
           scroll container's own content box; the two together clipped the
           body to zero visible rows, so the popup had text (its body rendered
           fine on its own) and painted blank. The inset now comes from the
           parent's margin only. */
        padding: 0;
        padding: 0 1;
        scrollbar-size-vertical: 1;
        scrollbar-color: $secondary;
    }
    CompletionPopup.visible { display: block; }
    CompletionPopup Static { width: 100%; height: auto; }
    """

    can_focus = False

    def __init__(self, palette: Palette, **kwargs) -> None:
        super().__init__(**kwargs)
        self.palette = palette
        self.items: list[tuple[str, str]] = []  # (value, description)
        self.index = 0
        self.kind = ""  # "slash" | "file" | "picker"
        #: The bare command whose sub-arguments are listed ("model", "mode"),
        #: or "" for the command list itself. Set by `refresh_for`.
        self.command = ""
        #: Which picker a `picker` item belongs to ("mode", "model",
        #: "switch:ultracode", …). The accept handler dispatches on this.
        self.picker_kind = ""
        #: The live endpoint, so `/model <TAB>` can offer that upstream's
        #: catalog. Set by the app whenever the source changes.
        self.base_url = ""
        self._body = Static(id="complete-body")
        self._files: list[str] | None = None

    def compose(self):
        yield self._body

    # ---- data -------------------------------------------------------------
    def _file_pool(self, workdir: Path) -> list[str]:
        if self._files is None:
            self._files = _iter_files(workdir)
        return self._files

    def refresh_for(self, text: str, workdir: Path,
                    cursor: int | None = None) -> bool:
        """Recompute completions for the prompt text. Returns visibility.

        *cursor* is where the caret is, which for a mention is the only place
        that matters; ``None`` means "at the end", which is what a caller with
        no Input to hand can honestly say.
        """
        if cursor is None or cursor < 0 or cursor > len(text):
            cursor = len(text)
        # A picker opened by a command — `/model` with no argument, `/mode` —
        # is opened while the field still holds that command; `_on_submit`
        # then clears the field, and the `Input.Changed` that follows arrives
        # here with empty text. Left alone, it found nothing to complete and
        # hid the list one message after it was opened, so Enter looked like
        # "print a list and close the menu". Keep the picker up for that
        # cleared field only: a real edit, or a picker that Esc has already
        # dismissed, still rebuilds normally.
        if (self.kind == "picker" and self.has_class("visible")
                and not text.strip()):
            return True
        kind = ""
        query = ""
        items: list[tuple[str, str]] = []

        if text.startswith("/"):
            kind = "slash"
            query = text.split()[0].lower() if text.split() else text.lower()
            # A bare command followed by a space is *past* the command word and
            # must offer that command's arguments. ``text.strip()`` dropped the
            # trailing space that says so, so `/model ` fell into the command
            # branch and listed `/model` and `/models` again — typing the space
            # that is supposed to open the model list redrew the command list.
            if " " in text.strip() or text.rstrip("\n").endswith((" ", "\t")):
                # past the command word — offer sub-arguments
                parts = text[1:].split()
                cmd = "/" + parts[0].lower() if parts else "/"
                arg = parts[1].lower() if len(parts) > 1 else ""
                pool = {
                    "mode": MODE_NAMES,
                    "theme": THEME_NAMES,
                    "osint": OSINT_KIND_ORDER,
                    "phish": ["stop", "status"],
                    # Only `tools` — the rest of `/ad`'s arguments are flags,
                    # and the target is a domain the operator has to type
                    # anyway. Offering the flags here would put a `--ack` in
                    # the popup that cannot be accepted without the domain it
                    # is a confirmation of.
                    "ad": ["tools"],
                    # The argument exists for OpenRouter, UnoRouter and AntSeed,
                    # whose catalogs are public and worth seeing before a key is
                    # set (AntSeed has no key at all). Offering all of them rather
                    # than just those three keeps the popup honest about what
                    # /models accepts.
                    "models": ["logfare", "numes", "tokenharbour",
                               "openrouter", "unorouter", "antseed", "aihubmix",
                               "beatapi", "iteracompute", "infronai", "nvidia",
                               "moonmath", "wandb", "inferx", "inferbase",
                               "flex", "gemini"],
                }.get(parts[0].lower(), [])
                if parts[0].lower() == "model":
                    # Offer whatever the active upstream actually serves, so
                    # Logfare's and TokenHarbour's fetched catalogs show up here
                    # too. Imported locally to keep this module free of a
                    # package-level cycle.
                    from .. import sources as sources_mod
                    from ..config import KNOWN_MODELS
                    # None means "no live catalog" — a cold cache or an offline
                    # box. Falling back to the declared list keeps the popup
                    # useful there; an empty popup would look like a bug.
                    pool = list(sources_mod.models_for(self.base_url)
                                or KNOWN_MODELS)
                items = _rank_args(pool, arg)
                # A row that walks back out of the sub-argument list, first in
                # the list so it is where the eye starts. Without it the only
                # way back to the command menu was to delete the space and
                # retype the command — the operator asked for this by name
                # ("add back column also").
                #
                # Not when the argument is already a complete, exact value:
                # `_rank_args` drops the exact match, so the list would hold
                # nothing but this row, and Enter on a fully-typed
                # A back row is only useful while the operator is still
                # *picking*. Once the argument is complete — `?` or an exact
                # match — Enter means "run this command", and a back row at
                # index 0 swallowed it: `/team do a thing` walked back to the
                # command list instead of running, and every gated launcher
                # started answering the wrong question.
                # Only while the operator is still typing the argument. Once
                # there is text after the command — `/team do a thing` — Enter
                # is "run it", and a back row here ate that Enter.
                if not arg:
                    items.insert(0, (BACK_VALUE, "return to the command list"))
            else:
                items = [(c, d) for c, d in SLASH_COMMANDS if c.startswith(query)]
        else:
            at = _at_token(text, cursor)
            if at is not None:
                kind = "file"
                query = text[at + 1:cursor]
                # A quote or a shell metacharacter in the token means this is
                # prose or a pipeline, not a mention being typed out.
                if not any(c in query for c in "\"'|;&"):
                    # A file the agent wrote since the popup last closed has to
                    # become mentionable, so the walk is redone each time the
                    # popup opens rather than cached for the session. Only on
                    # open: re-walking while it is already up would put a
                    # directory scan between the operator and the character
                    # they just pressed.
                    if not self.has_class("visible"):
                        self._files = None
                    cands, subject = file_candidates(
                        self._file_pool(workdir), workdir, query)
                    items = self._rank(cands, subject.lower())

        self.kind = kind
        #: The command whose sub-arguments are listed, so a back row knows
        #: which menu to return to. Empty outside the sub-argument branch.
        words = text[1:].split() if text.startswith("/") else []
        self.command = words[0].lower() if words else ""
        self.items = items[:MAX_ROWS]
        if not items:
            self._hide()
            return False
        self.index = min(self.index, len(self.items) - 1)
        if self.index < 0:
            self.index = 0
        self._paint()
        # The popup's height is stated from the list, never auto: a docked
        # widget with an auto height is measured once, when it becomes
        # visible, and keeps that height when its body changes later, so a
        # list that grows would be cut off and a list that shrinks would leave
        # blank rows under it.
        self.styles.height = len(self.items) + 1
        if not self.has_class("visible"):
            self.add_class("visible")
            # The height has to be stated again once the popup is on screen:
            # the styles set while it was hidden are read once, on show, and a
            # docked widget is not re-measured when its body changes later.
            self.call_after_refresh(self._fit_height)
        return True

    def _fit_height(self) -> None:
        """Re-state the height once the popup is on screen.

        Setting it while the popup is still hidden schedules the layout but
        does not take: the first measurement happens as the widget becomes
        visible, and it is that measurement's height that stays.
        """
        self.styles.height = len(self.items) + 1

    # ---- selection --------------------------------------------------------
    @staticmethod
    def _rank(cands: list[tuple[str, str]], subject: str) -> list[tuple[str, str]]:
        """Order ``(value, subject)`` candidates for *subject*, best first.

        An empty subject keeps the walk's own order — depth-first and
        alphabetical, which is the shape of the tree and what someone who has
        typed a bare ``@`` is looking at. A real subject is ranked by match
        quality and then by path, and anything that does not match is dropped.
        """
        if not subject:
            return [(v, _split(v)[1]) for v, _ in cands]
        scored: list[tuple[tuple[int, int], str]] = []
        for value, subj in cands:
            rank = _match_rank(subj, subject)
            if rank is not None:
                scored.append((rank, value))
        scored.sort(key=lambda rv: (rv[0], rv[1]))
        return [(v, _split(v)[1]) for _, v in scored]

    def move(self, delta: int) -> None:
        if not self.items:
            return
        self.index = (self.index + delta) % len(self.items)
        self._paint()

    def current(self) -> str | None:
        if not self.items:
            return None
        return self.items[self.index][0]

    def accept(self, text: str, cursor: int | None = None) -> str | None:
        """Return the new prompt text after accepting the selection."""
        value = self.current()
        if value is None:
            return None
        if self.kind == "slash":
            if " " in text.strip() and text.strip().split()[0].startswith("/"):
                parts = text.split()
                return " ".join([parts[0], value]) + " "
            return value + " "
        # file: replace the mention the cursor is in, keeping whatever follows
        # it — the mention belongs where the operator is typing, not appended
        # past the end of a line they have already written beyond.
        if cursor is None or cursor < 0 or cursor > len(text):
            cursor = len(text)
        at = _at_token(text, cursor)
        if at is None:
            return None
        # A directory is a step, not a destination: no trailing space, so the
        # next Changed event reopens the popup on that directory's children and
        # the operator keeps descending. A file ends the mention, so it takes a
        # space — unless one is already sitting at the caret, which would leave
        # the sentence with two.
        rest = text[cursor:]
        tail = "" if value.endswith("/") or rest[:1] in (" ", "\t") else " "
        return text[: at + 1] + value + tail + rest

    def _hide(self) -> None:
        if self.has_class("visible"):
            self.remove_class("visible")

    def set_palette(self, palette: Palette) -> None:
        self.palette = palette
        self._paint()

    # ---- rendering --------------------------------------------------------
    def apply_palette(self, palette: Palette) -> None:
        """Re-skin the popup to *palette*, including its background.

        The stylesheet paints this widget with `$panel`/`$secondary`, which are
        Textual's own theme variables — they track the app's registered theme,
        not this widget's `palette`. So a picker opened after `/theme zynu`
        kept a near-black panel on a purple page: every row's text changed
        colour and the surface under it did not.

        An inline background is what makes it follow: the palette's own `bg`,
        slightly lifted so the list reads as a panel sitting on the page rather
        than a hole in it.
        """
        self.palette = palette
        # A lifted page colour: the palette's bg mixed 12% toward its primary,
        # so the popup separates from the transcript without leaving the
        # theme. Done on the triplet because the palette stores hex strings.
        try:
            from rich.color import Color as RichColor
            bg = RichColor.parse(palette.bg).triplet
            fg = RichColor.parse(palette.primary).triplet
            mix = tuple(round(b + (f - b) * 0.12) for b, f in zip(bg, fg))
            self.styles.background = "#%02x%02x%02x" % mix
        except Exception:
            self.styles.background = palette.bg
        self.refresh()
        self._paint()

    def _paint(self) -> None:
        p = self.palette
        # ``no_wrap``: a description wider than the popup would otherwise wrap
        # onto a second row and every item after it would sit one row lower
        # than the height the popup was given for it, which is how the tail of
        # the list ended up blank.
        t = Text(no_wrap=True)
        # The popup is as wide as the dock it floats in, minus its own padding.
        # Reading it from the widget means the descriptions are clipped to the
        # width actually available; without this a long description ran past
        # the right edge and the list looked broken on an 80-column terminal
        # (measured at 85 cells wide in an 80-column screen). ``size`` is zero
        # on the first paint, before the widget has been laid out, so the
        # fallback is used then and the real width on the repaint.
        avail = self.size.width or _FALLBACK_WIDTH
        # "▸ " + two-space gap + the hint's own leading two spaces.
        room = max(12, avail - 4)
        # The longest value in the list sets the column, so descriptions stay
        # aligned down the page instead of following each name at its own
        # offset — the misalignment was most of what read as unfinished.
        col = min(max((len(_split(v)[0] if self.kind == "file" else v)
                       for v, _ in self.items), default=0), max(14, room // 2))
        for i, (value, desc) in enumerate(self.items):
            selected = i == self.index
            if self.kind == "file":
                # Name first, directory dimmed beside it — the same path, with
                # the end that differs where the eye lands.
                value, desc = _split(value)
            # The back row is a step out of this list rather than a value in
            # it, so it is drawn dim and marked with the arrow — an operator
            # has to be able to tell it from a model they could switch to
            # without reading every row. It still gets the filled block when
            # selected, so arrow keys move onto it the same as any other row.
            is_back = value == BACK_VALUE
            if is_back:
                value = "‹ back"
            # The selected row is a filled block, not just a different text
            # colour: a tint alone is hard to pick out in a list of forty
            # commands, and the cursor has to be obvious because the arrows
            # move it. `reverse` uses the terminal's own contrast pair, so it
            # stays legible under every palette instead of assuming a
            # background colour that suits the accent.
            # A sparkle on the selected row rather than a plain arrow: the
            # picker is the one place the operator is choosing, and a marker
            # that is pleasant to look at is what makes the choice feel like a
            # choice. `✦` is one cell in every font that has it.
            # The selected row is a tinted block in the PALETTE, not
            # `reverse`. `reverse` swaps the terminal's own foreground and
            # background, which on a dark page paints a near-white bar across
            # the list — the "whole white" the operator reported, and the one
            # piece of this UI that ignored the theme entirely. A background
            # of accent with the page's own ink on top keeps the selection
            # obvious and stays inside whatever palette is active.
            sel_bg = p.accent
            sel_fg = p.bg
            if selected:
                t.append("✦ ", style=f"bold {sel_fg} on {sel_bg}")
            else:
                t.append("  ", style=p.dim)
            if is_back:
                t.append(_fit(value, col).ljust(col),
                         style=f"{sel_fg} on {sel_bg}" if selected else p.dim)
            else:
                t.append(_fit(value, col).ljust(col),
                         style=(f"bold {sel_fg} on {sel_bg}" if selected
                                else f"bold {p.accent}"))
            if desc:
                left = room - col - 2
                shown = _fit(desc, left) if left > 0 else ""
                if shown:
                    # The padding to the right edge is part of the fill, so the
                    # highlighted block runs the full width of the popup rather
                    # than stopping at the end of the description.
                    pad = max(0, left - len(shown))
                    if is_back:
                        fill = (f"{sel_fg} on {sel_bg}" if selected else p.dim)
                    else:
                        fill = f"{sel_fg} on {sel_bg}" if selected else p.dim
                    t.append("  " + shown + " " * pad, style=fill)
            elif selected:
                t.append(" " * max(0, room - col), style=f"{sel_fg} on {sel_bg}")
            if i < len(self.items) - 1:
                t.append("\n")
        # Say there is more than fits. A list silently cut at MAX_ROWS reads as
        # "these are all the commands", which is how an operator concludes the
        # one they want does not exist.
        if len(self.items) >= MAX_ROWS:
            hint = f"  ↑↓ select · type to filter · tab accept · esc close"
        else:
            hint = "  ↑↓ select · tab accept · esc close"
        # The model picker names the highlighted model on its own footer row.
        # The name is the one fact an operator wants while moving the arrows,
        # and putting it on the footer keeps it visible however far the list
        # has scrolled — the selected row is the one thing that can leave the
        # window when the catalog is long.
        picked = self.current() or ""
        is_model_list = (self.command == "model"
                         or (self.kind == "picker"
                             and getattr(self, "picker_kind", "") == "model"))
        if (is_model_list and picked and picked != BACK_VALUE
                and not picked.startswith("/")):
            room_left = max(0, room - len(hint) - 3)
            shown = _fit(picked, room_left)
            if shown:
                hint = hint + "   " + shown
        t.append("\n" + hint, style=p.dim)
        self._body.update(t)
        # Keep the selected row ON SCREEN without dragging it to the top.
        # `scroll_to(y=index)` did exactly that, so opening `/` with the cursor
        # on row 0 scrolled to the END of the list and the operator saw
        # `/scope` … `/numes-api-setup` instead of the first commands — the
        # list looked like it started in the middle. Only scroll when the
        # selection has left the window, and then by the minimum.
        try:
            top = int(self.scroll_offset.y)
            seen = max(1, self.size.height or 1)
            if self.index < top:
                self.scroll_to(y=self.index, animate=False)
            elif self.index >= top + seen - 2:
                self.scroll_to(y=max(0, self.index - seen + 3), animate=False)
        except Exception:
            pass
