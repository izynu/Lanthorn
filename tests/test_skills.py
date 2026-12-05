"""Skill discovery: what counts as a skill, what a broken one costs, and cost.

Run:  .venv/bin/python tests/test_skills.py

The module this exercises sits between a TUI thread and three thousand files
the harness did not write. What this pins, in the order it matters:

1. **Import does no I/O.** ``_CACHE`` is ``None`` until the first
   :func:`discover`, which is the observable form of "importing this does not
   walk the disk". A launch that never opens the skill list pays nothing.
2. **A broken skill is skipped, not raised over.** One malformed frontmatter
   block in the corpus must not hide the hundred valid skills beside it, and
   must not take the session down.
3. **The cache is real and it invalidates.** A second call does not re-walk;
   a new skill directory -- which bumps the root's mtime -- does.
4. **A body edit is not a metadata edit.** ``render`` reads live, so editing
   an existing skill's body takes effect without a re-walk.
5. **The turn injection reads the way the model needs it**: the skill's
   fragment and body first, the operator's own words last.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Imported before anything else touches it: `_CACHE` being None here is check
# 1, and a later import (an app import, say) would make that untestable.
from lanthorn import skills as skills_mod  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    RESULTS.append((name, ok, extra))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {extra}")


def _skill(root: Path, name: str, body: str = "Do the thing.\n",
           description: str = "does a thing") -> Path:
    """Write a well-formed skill and return its directory."""
    directory = root / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{body}",
        encoding="utf-8",
    )
    return directory


def test_no_io_at_import() -> None:
    check("import: cache is empty before the first discover",
          skills_mod._CACHE is None)


def test_empty_root(tmp: Path) -> None:
    empty = tmp / "empty"
    empty.mkdir()
    check("discover: an empty root returns []",
          skills_mod.discover(roots=[("user", empty)]) == [])

    missing = tmp / "absent-root"
    check("discover: a missing root returns []",
          skills_mod.discover(roots=[("user", missing)]) == [])


def test_frontmatter(tmp: Path) -> None:
    root = tmp / "user"
    root.mkdir()
    _skill(root, "clean-code", description="apply clean code rules")
    found = skills_mod.discover(roots=[("user", root)])
    check("parse: one skill found", len(found) == 1, str(len(found)))
    if found:
        s = found[0]
        check("parse: name from frontmatter", s.name == "clean-code", s.name)
        check("parse: description from frontmatter",
              s.description == "apply clean code rules", s.description)
        check("parse: source is the root's label", s.source == "user", s.source)
        check("parse: path is the SKILL.md",
              s.path == root / "clean-code" / "SKILL.md", str(s.path))
        check("parse: directory is its parent",
              s.directory == root / "clean-code", str(s.directory))


def test_malformed(tmp: Path) -> None:
    root = tmp / "user"
    root.mkdir()
    _skill(root, "good", description="a real skill")

    # Unparseable YAML: an unbalanced quote and a stray list under a scalar.
    bad_yaml = root / "bad-yaml"
    bad_yaml.mkdir()
    (bad_yaml / "SKILL.md").write_text(
        '---\nname: bad\ndescription: "unterminated\n---\nbody\n', encoding="utf-8")
    # No frontmatter at all.
    plain = root / "plain"
    plain.mkdir()
    (plain / "SKILL.md").write_text("# just a document\n", encoding="utf-8")
    # Frontmatter that never closes.
    unclosed = root / "unclosed"
    unclosed.mkdir()
    (unclosed / "SKILL.md").write_text("---\nname: unclosed\n", encoding="utf-8")
    # A directory that is not readable as a file at all.
    binary = root / "binary"
    binary.mkdir()
    (binary / "SKILL.md").write_bytes(b"\xff\xfe\x00binary")

    found = skills_mod.discover(roots=[("user", root)], refresh=True)
    names = [s.name for s in found]
    check("malformed: discovery does not raise", True)
    check("malformed: the valid skill survives", names == ["good"], str(names))


def test_name_fallback(tmp: Path) -> None:
    root = tmp / "user"
    root.mkdir()
    directory = root / "dir-named-thing"
    directory.mkdir()
    (directory / "SKILL.md").write_text(
        "---\ndescription: no name key\n---\nbody\n", encoding="utf-8")
    found = skills_mod.discover(roots=[("user", root)], refresh=True)
    check("parse: a missing name falls back to the directory name",
          [s.name for s in found] == ["dir-named-thing"], str([s.name for s in found]))

    # The real corpus has this: a marketplace template whose frontmatter is
    # literally `name: [TODO: lowercase-hyphen-case-name]`. YAML reads that as
    # a list, and stringifying it would put an unpickable row in the picker.
    template = root / "skill-name"
    template.mkdir()
    (template / "SKILL.md").write_text(
        "---\nname: [TODO: lowercase-hyphen-case-name]\n"
        "description: a skeleton\n---\nbody\n", encoding="utf-8")
    found = skills_mod.discover(roots=[("user", root)], refresh=True)
    names = [s.name for s in found]
    check("parse: a non-string name is skipped, not stringified",
          names == ["dir-named-thing"], str(names))


def test_folded_description(tmp: Path) -> None:
    """A block-scalar description must arrive as one line, not as YAML syntax."""
    root = tmp / "user"
    root.mkdir()
    directory = root / "blockscalar"
    directory.mkdir()
    (directory / "SKILL.md").write_text(
        "---\nname: blockscalar\ndescription: |\n  first line\n  second line\n---\nbody\n",
        encoding="utf-8")
    found = skills_mod.discover(roots=[("user", root)], refresh=True)
    check("parse: a block-scalar description is flattened",
          len(found) == 1 and found[0].description == "first line second line",
          found[0].description if found else "none")


def test_loose_parser() -> None:
    """The no-PyYAML fallback has to agree with the real parser on the basics."""
    block = (
        "name: fallback-skill\n"
        "description: works without yaml\n"
        "license: MIT\n"
        "metadata:\n"
        "  origin: ECC\n"
    )
    got = skills_mod._loose_parse(block)
    check("loose: name is read", got.get("name") == "fallback-skill", str(got))
    check("loose: description is read",
          got.get("description") == "works without yaml", str(got))
    check("loose: a block scalar does not become the literal '|'",
          skills_mod._loose_parse("description: |\n  x\n").get("description") == "",
          str(skills_mod._loose_parse("description: |\n  x\n")))


def test_dedupe_and_sort(tmp: Path) -> None:
    user = tmp / "user"
    user.mkdir()
    plugin = tmp / "plugin"
    plugin.mkdir()
    _skill(user, "alpha", description="user copy")
    _skill(plugin, "alpha", description="plugin copy")
    _skill(plugin, "beta", description="only here")

    found = skills_mod.discover(roots=[("user", user), ("plugin", plugin)],
                                refresh=True)
    names = [s.name for s in found]
    check("dedupe: duplicate names collapse", names == ["alpha", "beta"], str(names))
    first = found[0] if found else None
    check("dedupe: the earlier root wins", first is not None and first.source == "user",
          first.source if first else "none")


def test_cache(tmp: Path) -> None:
    root = tmp / "cache-root"
    root.mkdir()
    _skill(root, "one")
    roots = [("user", root)]

    first = skills_mod.discover(roots=roots, refresh=True)
    check("cache: first walk finds the skill", len(first) == 1, str(len(first)))

    # A copy is handed out, so a caller cannot mutate what the next one sees.
    first.append(skills_mod.Skill("fake", "", root / "x", "user"))
    second = skills_mod.discover(roots=roots)
    check("cache: a caller's edit does not reach the cache", len(second) == 1,
          str(len(second)))

    # A new skill directory bumps the root's mtime, which is the key.
    _skill(root, "two")
    stamp = root.stat().st_mtime_ns
    os.utime(root, ns=(stamp + 1_000_000, stamp + 1_000_000))
    third = skills_mod.discover(roots=roots)
    check("cache: an mtime change invalidates",
          sorted(s.name for s in third) == ["one", "two"],
          str(sorted(s.name for s in third)))

    # Without any change to the roots, the cache is trusted -- that is the
    # whole point, and the count proves it rather than inferring it from the
    # absence of a skill. (Creating a skill bumps the root's mtime, so that
    # cannot be used as the "nothing changed" case: it really did change.)
    calls = {"n": 0}
    real_scan = skills_mod._scan

    def counting_scan(roots_arg):
        calls["n"] += 1
        return real_scan(roots_arg)

    skills_mod._scan = counting_scan
    try:
        skills_mod.discover(roots=roots)
        skills_mod.discover(roots=roots)
        skills_mod.discover(roots=roots)
    finally:
        skills_mod._scan = real_scan
    check("cache: unchanged roots do not re-walk the disk",
          calls["n"] == 0, f"scans={calls['n']}")

    # And with refresh, it does exactly one.
    calls["n"] = 0
    skills_mod._scan = counting_scan
    try:
        skills_mod.discover(roots=roots, refresh=True)
    finally:
        skills_mod._scan = real_scan
    check("cache: refresh walks once", calls["n"] == 1, f"scans={calls['n']}")

    skills_mod.clear_cache()
    check("cache: clear_cache forces a re-walk",
          skills_mod._CACHE is None)
    _skill(root, "three")
    fifth = skills_mod.discover(roots=roots)
    check("cache: the re-walk sees a skill added while cached",
          "three" in [s.name for s in fifth], str(sorted(s.name for s in fifth)))


def test_render(tmp: Path) -> None:
    root = tmp / "render-root"
    root.mkdir()
    directory = _skill(root, "render-me", body="RULE ONE\nRULE TWO\n",
                       description="a renderable skill")
    found = skills_mod.discover(roots=[("user", root)], refresh=True)
    check("render: discovery found it", len(found) == 1, str(len(found)))
    if not found:
        return
    body = skills_mod.render(found[0])
    check("render: frontmatter is gone", "---" not in body and "name:" not in body,
          repr(body[:40]))
    check("render: the body is kept", body == "RULE ONE\nRULE TWO", repr(body))

    # Editing the body is picked up without a re-walk: render reads live.
    (directory / "SKILL.md").write_text(
        "---\nname: render-me\ndescription: a renderable skill\n---\nEDITED\n",
        encoding="utf-8")
    check("render: a body edit is read live",
          skills_mod.render(found[0]) == "EDITED", repr(skills_mod.render(found[0])))

    # A long body truncates rather than vanishing.
    (directory / "SKILL.md").write_text(
        "---\nname: render-me\ndescription: d\n---\n" + "x" * 500, encoding="utf-8")
    clipped = skills_mod.render(found[0], limit=100)
    check("render: a long body is truncated with a pointer",
          len(clipped) < 500 and "truncated" in clipped, str(len(clipped)))

    # A skill deleted between listing and rendering renders empty.
    (directory / "SKILL.md").unlink()
    check("render: a vanished file renders empty",
          skills_mod.render(found[0]) == "")


def test_invoke(tmp: Path) -> None:
    root = tmp / "invoke-root"
    root.mkdir()
    _skill(root, "tdd", description="test first")
    roots = [("user", root)]

    got = skills_mod.invoke("tdd", roots=roots)
    check("invoke: returns a fragment and a body",
          got is not None and got[0].startswith('The operator selected the skill "tdd"')
          and got[1] == "Do the thing.", str(got)[:120])
    check("invoke: an unknown name returns None",
          skills_mod.invoke("no-such-skill", roots=roots) is None)
    check("invoke: a bad name returns None", skills_mod.invoke("", roots=roots) is None)


def test_inject_turn(tmp: Path) -> None:
    root = tmp / "turn-root"
    root.mkdir()
    _skill(root, "tdd", body="WRITE THE TEST FIRST\n", description="test first")
    roots = [("user", root)]

    text = skills_mod.inject_turn("fix the parser", "tdd", roots=roots)
    check("inject: the skill comes first and the ask last",
          text.index("WRITE THE TEST FIRST") < text.index("fix the parser"), "")
    check("inject: the ask is preserved verbatim", text.endswith("fix the parser"), "")
    check("inject: no skill leaves the text untouched",
          skills_mod.inject_turn("plain ask", None, roots=roots) == "plain ask")
    check("inject: an unknown skill leaves the text untouched",
          skills_mod.inject_turn("plain ask", "nope", roots=roots) == "plain ask")


def test_picker_items(tmp: Path) -> None:
    root = tmp / "picker-root"
    root.mkdir()
    directory = root / "multiline"
    directory.mkdir()
    (directory / "SKILL.md").write_text(
        "---\nname: multiline\ndescription: |\n  first line\n  second line\n---\nbody\n",
        encoding="utf-8")
    items = skills_mod.picker_items(roots=[("user", root)])
    check("picker: one row per skill", len(items) == 1, str(len(items)))
    if items:
        name, desc = items[0]
        check("picker: the row carries the name", name == "multiline", name)
        check("picker: the description is one line",
              "\n" not in desc and desc == "first line second line", repr(desc))


def test_bundled_set() -> None:
    """The package's own skills are present, parseable, and licensed.

    `skills/bundled/` is what makes an offline install useful, so a directory
    that ships broken frontmatter — or one skill with no licence — is a defect
    in the package rather than in the operator's machine. Asserted from the
    repository itself, not from an installed copy.
    """
    root = Path(__file__).resolve().parent.parent / "skills" / "bundled"
    if not root.is_dir():
        check("bundled: the package carries skills", False, str(root))
        return
    dirs = sorted(d for d in root.iterdir() if (d / "SKILL.md").is_file())
    check("bundled: the package carries skills", len(dirs) >= 10, str(len(dirs)))

    unlicensed = []
    unparseable = []
    for d in dirs:
        text = (d / "SKILL.md").read_text(encoding="utf-8", errors="replace")
        if "license:" not in text.lower():
            unlicensed.append(d.name)
        # `_parse` is the module's own frontmatter reader; using it means this
        # test fails when the parser and the shipped frontmatter disagree,
        # which is the defect worth catching.
        meta = skills_mod._parse(d / "SKILL.md")
        name = (meta or {}).get("name") if isinstance(meta, dict) else None
        if not name:
            unparseable.append(d.name)
    check("bundled: every skill declares a licence", not unlicensed,
          ", ".join(unlicensed))
    check("bundled: every skill parses to a name", not unparseable,
          ", ".join(unparseable))

    # And discovery finds them when the bundle is the root.
    found = skills_mod.discover([("user", root)], refresh=True)
    check("bundled: discovery reads the bundled set",
          len(found) == len(dirs), f"{len(found)} of {len(dirs)}")


def main() -> int:
    test_no_io_at_import()
    test_bundled_set()
    test_loose_parser()
    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        # One subtree per test: several of these name their root `user`, and a
        # shared directory would let one test's skills leak into the next
        # one's count.
        for name, fn in (
            ("empty", test_empty_root),
            ("frontmatter", test_frontmatter),
            ("malformed", test_malformed),
            ("fallback", test_name_fallback),
            ("description", test_folded_description),
            ("dedupe", test_dedupe_and_sort),
            ("cache", test_cache),
            ("render", test_render),
            ("invoke", test_invoke),
            ("turn", test_inject_turn),
            ("picker", test_picker_items),
        ):
            sub = base / name
            sub.mkdir()
            fn(sub)

    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
