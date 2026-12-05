"""Claude Code skills, made visible and selectable from inside the harness.

Why this exists
---------------
The operator already runs Claude Code on this machine, and the machine has a
large skill corpus installed for it. Measured here on 2026-11-26:

* ``~/.claude/skills`` holds 20 skills (21 directories, one of which --
  ``learned`` -- has no ``SKILL.md`` yet and is not a skill).
* The installed plugins under ``~/.claude/plugins/cache`` contribute 1787
  ``SKILL.md`` files (836 distinct names) and the marketplace checkouts under
  ``~/.claude/plugins/marketplaces`` another 1438 (663 distinct names).
* Across all three roots that is 3245 files and 1078 distinct names, because
  a plugin that ships the same skill in ``.agents``, ``.kiro`` and ``.cursor``
  mirrors contributes that name several times, and several marketplaces ship
  the same upstream skill.

None of that was reachable from the TUI. The harness had its own tools and its
own slash commands, and a skill the operator had deliberately installed was
invisible unless they remembered it existed, left the harness, and pasted the
skill's text into the prompt by hand.

Two constraints shape the design, both borrowed from :mod:`lanthorn.ocbridge`.

First, this is read from a Textual UI thread: **nothing public may raise.**
A skill file that has a broken frontmatter block, a directory that vanished
mid-walk, or a machine with no ``~/.claude`` at all must read as a missing
skill / an empty list, never as a traceback that takes the session down.

Second, importing this module does **no I/O**. Import happens on every launch,
including from the ``--help`` path and from tests that never look at skills,
and a module import should not walk three thousand directories to find out
whether it needs to. :func:`discover` does that work on first call and caches
the result (see below), and :func:`render` reads a body only when one is asked
for.

Why the cache is keyed on root mtimes, and why that is enough
------------------------------------------------------------
A TUI refresh -- a keystroke in a picker, a redraw -- can call :func:`discover`
again at any time, so re-walking 3245 files per keystroke is not an option.
The walk itself was measured at ~0.1-0.15 s and reading every frontmatter at
well under 0.1 s, which is fine once and not fine sixty times a second.

The cache key is the ``st_mtime_ns`` of each *root* directory. Installing or
removing a skill creates or removes a directory directly under a root, which
changes that root's mtime, so the common case -- "the operator just installed
something" -- invalidates correctly and cheaply (three ``stat`` calls).

Editing the *body* of an existing ``SKILL.md`` does not change any root's
mtime. That case is handled by not caching bodies at all: :func:`render` reads
the file fresh every time, so an edited skill is picked up on the next
invocation without a re-walk. Metadata edits (name/description of an existing
skill) need :func:`discover(..., refresh=True)` or :func:`clear_cache`, which
costs exactly one walk.

What counts as a skill
----------------------
A directory containing ``SKILL.md``. Its frontmatter (YAML between ``---``
fences) carries ``name`` and ``description``; both are read, and a file whose
frontmatter cannot be parsed is skipped rather than raised over.

A directory that holds ``SKILL.md`` is not descended into: its subdirectories
are the skill's own assets. One sample skill ships inside another skill's
``assets/`` directory on this box, and the walk found it before that rule was
added -- a fixture is not an installed skill.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # yaml is a hard dependency (see requirements.txt), but a broken
    import yaml  # environment must not make the harness unimportable.
except Exception:  # pragma: no cover - mirrors scope.py's guard
    yaml = None

#: The loader used when one is available. ``CSafeLoader`` parses the same
#: grammar as ``SafeLoader`` (no object construction: frontmatter comes from
#: files the harness did not write) but through the C extension. Measured over
#: 3461 real frontmatter blocks, ``safe_load`` took ~3.4 s and this took
#: ~0.3 s -- the difference between a discovery the UI thread can absorb once
#: and one it cannot.
_LOADER = None
if yaml is not None:
    _LOADER = getattr(yaml, "CSafeLoader", None) or yaml.SafeLoader


__all__ = [
    "MAX_BODY_CHARS",
    "Skill",
    "clear_cache",
    "default_roots",
    "discover",
    "inject_turn",
    "invoke",
    "lookup",
    "picker_items",
    "render",
]


#: Directory names that never contain an installed skill and are expensive to
#: descend into. VCS and dependency trees, not "any dot directory": on this box
#: six skill names exist *only* under a dot directory (``.agents`` / ``.kiro``
#: mirrors and REA's own ``reverse-engineer-anything``), so pruning dot
#: directories wholesale would silently lose them.
_SKIP_DIRS = frozenset({
    ".git", ".hg", ".svn",
    "node_modules", "__pycache__", ".venv", "venv", "env",
    "dist", "build", "target", ".mypy_cache", ".pytest_cache", ".ruff_cache",
})

#: The file that turns a directory into a skill.
SKILL_FILE = "SKILL.md"

#: A skill body is injected into a turn, so it competes with the session's
#: context window. The median ``SKILL.md`` on this machine is 8.2 KB and the
#: largest is 75 KB, which is a large share of a free-tier window for one
#: skill. Bodies above this are truncated with a pointer to the full file
#: rather than dropped: the opening of a skill is where its rules are.
MAX_BODY_CHARS = 24_000

#: ``None`` until the first :func:`discover`. Tests assert this: it is the
#: observable form of "import did no I/O".
_CACHE: list["Skill"] | None = None

#: The root-mtime tuple the cache was built from.
_CACHE_KEY: tuple | None = None


@dataclass(frozen=True)
class Skill:
    """One installed skill, as discovery found it.

    Frozen because these are handed out of a cache: a caller that could mutate
    a row would be mutating what the next caller sees. ``path`` is the
    ``SKILL.md`` itself, not its directory, because both :func:`render` and the
    error messages want the file.
    """

    name: str
    description: str
    path: Path
    source: str

    @property
    def directory(self) -> Path:
        """The skill's own directory -- what an installer would copy."""
        return self.path.parent


# ---- roots ----------------------------------------------------------------


def default_roots() -> list[tuple[str, Path]]:
    """Where to look, in priority order, as ``(source, root)`` pairs.

    The order is the dedupe order: when the same skill name appears in more
    than one root, the first source wins. ``user`` comes first because those
    are the operator's own installs and are the ones they would expect to take
    effect; ``plugin`` next because those are the copies Claude Code actually
    runs; ``marketplace`` last because a marketplace checkout is the upstream
    source that may or may not have been installed, and its skills are the
    widest and least chosen set.

    Resolved per call, not at import: ``CLAUDE_CONFIG_DIR`` can be set by a
    launcher after this module is imported, and ``Path.home()`` is a syscall.
    """
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))
    return [
        ("user", base / "skills"),
        ("plugin", base / "plugins" / "cache"),
        ("marketplace", base / "plugins" / "marketplaces"),
    ]


def _root_stamp(roots: list[tuple[str, Path]]) -> tuple:
    """The cache key: each root's identity and mtime, tolerating absence.

    A root that does not exist is part of the key as ``exists=False``, so
    creating ``~/.claude/skills`` later is an invalidation rather than a stale
    empty list. Any ``OSError`` becomes ``mtime=0`` for the same reason every
    other public function here swallows one: discovery is not worth a crash.
    """
    stamp = []
    for source, root in roots:
        try:
            st = Path(root).stat()
            stamp.append((source, str(root), True, st.st_mtime_ns))
        except OSError:
            stamp.append((source, str(root), False, 0))
    return tuple(stamp)


# ---- parsing --------------------------------------------------------------


def _frontmatter_block(text: str) -> str | None:
    """The YAML between the leading ``---`` fences, or ``None`` if absent.

    Line-based rather than split-on-``---``: a description can legitimately
    contain ``---`` (a changelog heading, a horizontal rule), and splitting on
    the first occurrence inside the body would hand YAML a truncated block.
    """
    lines = text.splitlines()
    if not lines:
        return None
    first = lines[0].lstrip("﻿").strip()
    if first != "---":
        return None
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            return "\n".join(lines[1:index])
    return None


def _loose_parse(block: str) -> dict:
    """A minimal ``key: value`` reader, used only when PyYAML is unavailable.

    Block scalars (``description: |``) are skipped rather than mis-read: a
    description whose value is the literal ``|`` is worse than an empty one,
    because it reads as a real description in the picker.
    """
    out: dict = {}
    for line in block.splitlines():
        if not line or line.lstrip().startswith("#"):
            continue
        if line[:1].isspace():  # continuation of a nested/block value
            continue
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key = key.strip()
        value = value.strip()
        if value in ("|", ">", "|-", ">-", "|+", ">+"):
            out[key] = ""
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key] = value
    return out


def _parse(path: Path) -> dict | None:
    """Frontmatter of *path* as a dict, or ``None`` when unreadable/invalid.

    Every failure mode in the corpus is a ``None`` here, never an exception:
    the walk sees three thousand files it did not write, and one hand-edited
    malformed skill must not hide the other 1077.
    """
    try:
        # 16 KB is comfortably past the widest frontmatter measured on this box
        # (3.5 KB), so this reads the metadata without reading a 75 KB body.
        with open(path, encoding="utf-8", errors="replace") as handle:
            head = handle.read(16_384)
    except OSError:
        return None
    block = _frontmatter_block(head)
    if block is None:
        return None
    if yaml is not None:
        # The loader is constructed directly rather than through ``yaml.load``
        # or ``safe_load``: ours is always SafeLoader or CSafeLoader (set
        # above), and ``safe_load`` would force the pure-Python one. This is
        # the body of ``safe_load`` with the loader chosen. No object
        # construction from the file is possible with either loader.
        loader = _LOADER(block)
        try:
            data = loader.get_single_data()
        except Exception:  # noqa: BLE001 - a malformed skill is skipped
            return None
        finally:
            loader.dispose()
        return data if isinstance(data, dict) else None
    return _loose_parse(block)


def _skill_from(path: Path, source: str) -> Skill | None:
    """Build a :class:`Skill` from one ``SKILL.md``, or ``None`` to skip it.

    ``name`` falls back to the directory name when the frontmatter omits it or
    leaves it blank -- that is what Claude Code itself does, and a skill
    installed as ``~/.claude/skills/my-thing/SKILL.md`` whose frontmatter
    forgot ``name`` is still the skill the operator installed.

    A ``name`` that is not a string is skipped rather than stringified. The
    marketplace checkouts ship a ``templates/skill-skeleton`` whose frontmatter
    is literally ``name: [TODO: lowercase-hyphen-case-name]``, and YAML reads
    that flow sequence as a *list containing a dict*: stringified, it becomes
    a row named ``[{'TODO': 'lowercase-hyphen-case-name'}]`` that the operator
    cannot pick, cannot type, and would reasonably read as a bug in the
    harness. It is a template, not an installed skill.
    """
    data = _parse(path)
    if data is None:
        return None
    raw_name = data.get("name")
    if raw_name is None or (isinstance(raw_name, str) and not raw_name.strip()):
        name = path.parent.name.strip()
    elif isinstance(raw_name, str):
        # Flattened: a folded YAML scalar can carry a newline, and a name with
        # a newline in it cannot be typed at a prompt.
        name = " ".join(raw_name.split())
    else:
        return None
    if not name:
        return None
    raw_desc = data.get("description")
    description = " ".join(raw_desc.split()) if isinstance(raw_desc, str) else ""
    return Skill(name=name, description=description, path=path, source=source)


# ---- discovery ------------------------------------------------------------


def _walk_root(root: Path, source: str) -> list[Skill]:
    """Every skill under one root, shallowest path first.

    Sorting by path depth before the string keeps the choice between duplicate
    names inside a root stable and sensible: ``skills/foo/SKILL.md`` beats a
    copy three levels down under somebody's ``examples/``.
    """
    found: list[tuple[int, str, Path]] = []
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
            if SKILL_FILE not in filenames:
                continue
            path = Path(dirpath) / SKILL_FILE
            found.append((len(Path(dirpath).parts), str(path), path))
            # A directory holding SKILL.md is the skill: what is under it is
            # its assets, not more skills. Prune it from the walk.
            dirnames[:] = []
    except OSError:
        return []
    found.sort()
    skills = []
    for _depth, _key, path in found:
        skill = _skill_from(path, source)
        if skill is not None:
            skills.append(skill)
    return skills


def _scan(roots: list[tuple[str, Path]]) -> list[Skill]:
    """Walk every root in priority order, de-duplicating by name."""
    seen: dict[str, Skill] = {}
    for source, root in roots:
        for skill in _walk_root(Path(root), source):
            # First wins: roots are in priority order, and within a root the
            # walk already yields the shallowest copy first.
            seen.setdefault(skill.name, skill)
    return sorted(seen.values(), key=lambda s: (s.name.lower(), s.source))


def discover(roots=None, *, refresh: bool = False) -> list[Skill]:
    """Every skill installed on this machine, sorted by name.

    *roots* defaults to :func:`default_roots` and is mainly for tests, which
    must not depend on what the machine has installed.

    Cheap by construction: the first call walks and caches, later calls compare
    three root mtimes and return the cached rows. ``refresh=True`` forces one
    walk -- the escape hatch for an edit to an existing skill's frontmatter,
    which no root mtime would report.

    Never raises, and returns ``[]`` when nothing is installed -- a machine
    with no Claude Code, or a first launch before any skill has been added.
    """
    global _CACHE, _CACHE_KEY

    chosen = list(roots) if roots is not None else default_roots()
    key = _root_stamp(chosen)

    if not refresh and _CACHE is not None and _CACHE_KEY == key:
        # A copy: callers sort and filter their own lists, and a shared list
        # would let one caller's edit change what the next one sees.
        return list(_CACHE)

    try:
        skills = _scan(chosen)
    except Exception:  # noqa: BLE001 - discovery must not take the TUI down
        skills = []

    _CACHE = skills
    _CACHE_KEY = key
    return list(skills)


def clear_cache() -> None:
    """Forget the cached list; the next :func:`discover` walks again.

    Used by tests, and by anything that changes skills in-process (an
    installer running while the TUI is open) and wants the change visible
    without waiting for a root mtime to move.
    """
    global _CACHE, _CACHE_KEY
    _CACHE = None
    _CACHE_KEY = None


def lookup(name: str, *, roots=None) -> Skill | None:
    """The skill called *name*, or ``None``. Exact match, case-sensitive.

    Case-sensitive on purpose: names are identifiers, and ``TDD-Workflow`` is
    not the skill an operator installed as ``tdd-workflow``.
    """
    if not name:
        return None
    for skill in discover(roots=roots):
        if skill.name == name:
            return skill
    return None


# ---- rendering and invocation --------------------------------------------


def render(skill: Skill, *, limit: int = MAX_BODY_CHARS) -> str:
    """The skill's ``SKILL.md`` body, for injection into a turn.

    Frontmatter is dropped: ``name`` and ``description`` are already in the
    row the operator picked, and repeating YAML to the model costs tokens to
    say something the harness has already read. The body is read live rather
    than cached, so an edited skill takes effect on the next invocation.

    Truncated at *limit* with a pointer to the file rather than dropped whole:
    the top of a skill is its rules, and half a skill is worth more than a
    "too long" message. An unreadable file renders as ``""``.
    """
    try:
        text = Path(skill.path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    block = _frontmatter_block(text)
    body = text
    if block is not None:
        # Drop through the closing fence, wherever it is: the block is exact,
        # but the closing fence line itself still has to go.
        lines = text.splitlines()
        for index in range(1, len(lines)):
            if lines[index].strip() in ("---", "..."):
                body = "\n".join(lines[index + 1:])
                break
    body = body.strip()
    if limit and len(body) > limit:
        body = (
            body[:limit]
            + f"\n\n... [truncated at {limit} of {len(body)} chars; full skill "
            f"at {skill.path}] ..."
        )
    return body


def _fragment(skill: Skill) -> str:
    """The system-side line that tells the model a skill is in force.

    Kept to two lines. This rides every turn in which a skill was chosen, so
    it has to say which skill, that it is binding, and stop -- the body
    carries the instructions, and a long preamble here is a second system
    prompt that competes with the operator's own.
    """
    head = f'The operator selected the skill "{skill.name}" for this turn.'
    if skill.description:
        return head + " Apply it as instructed. Skill description: " + skill.description
    return head + " Apply it as instructed."


def invoke(name: str, *, roots=None) -> tuple[str, str] | None:
    """A chosen skill as ``(system_fragment, body)``, or ``None``.

    ``None`` covers both "no such skill" and "the file became unreadable
    between listing and choosing": to the caller those are the same situation
    -- there is nothing to inject -- and neither is worth an error.
    """
    skill = lookup(name, roots=roots)
    if skill is None:
        return None
    body = render(skill)
    if not body:
        return None
    return _fragment(skill), body


def inject_turn(text: str, name: str | None = None, *, roots=None) -> str:
    """*text* with the chosen skill in front of it, ready for ``run_turn``.

    The skill goes first and the operator's own words last: the request is the
    operative instruction, and a model reading a long skill after the ask has
    a tendency to answer the skill instead. ``name`` of ``None`` (nothing
    picked, or the skill vanished) returns *text* unchanged, so the caller
    needs no branch of its own.
    """
    if not name:
        return text
    got = invoke(name, roots=roots)
    if got is None:
        return text
    fragment, body = got
    return f"[skill: {name}]\n{fragment}\n\n{body}\n\n---\n\n{text}"


def picker_items(roots=None, *, width: int = 80) -> list[tuple[str, str]]:
    """Rows for ``App._open_picker``: ``(name, one-line description)``.

    The description is flattened to its first line and clipped to *width*
    characters, because the popup paints one row per item with ``no_wrap``: a
    description carrying a newline would run past the row the popup reserved
    for it and every row after it would sit one line lower than its height
    assumed. Every skill in the curated install is returned -- the popup
    scrolls, and hiding skills behind an unstated cap would read as "my skill
    is missing".
    """
    items: list[tuple[str, str]] = []
    for skill in discover(roots=roots):
        desc = " ".join((skill.description or "").split())
        if len(desc) > width:
            desc = desc[: width - 1] + "…"
        items.append((skill.name, desc or skill.source))
    return items
