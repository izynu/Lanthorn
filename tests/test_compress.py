"""Tool-output compression: what survives, what goes, and what the marker says.

Run:  .venv/bin/python tests/test_compress.py

Everything here is offline and model-free: the compressor is a pure function of
a string, so the whole contract is assertable by writing tool output down.

Three invariants this file is built around:

* **Signal is never compressed away.** A traceback, a ``FAILED test_x`` line,
  an ``error:`` line and a unified-diff hunk survive byte-for-byte, even when
  they sit inside a region that a cheaper compressor would have elided. This is
  the rule that makes compression admissible at all: a result the model can no
  longer diagnose is worse than a long one.
* **Every elision is named.** A marker says how many lines went and which
  range they occupied, so the model knows to re-run the tool or read a
  subrange. "Silently smaller" is a bug, not a saving.
* **Running it twice changes nothing.** Compression is idempotent, and an
  already-compressed result is returned untouched rather than re-elided around
  markers whose ranges no longer refer to any file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lanthorn import compress as compress_mod  # noqa: E402
from lanthorn import tools as tools_mod  # noqa: E402
from lanthorn.compress import MARKER, compress_tool_output  # noqa: E402
from lanthorn.config import Config  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    RESULTS.append((name, ok, extra))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {extra}")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _pytest_output(failures: int = 3) -> str:
    """A realistic pytest run: churn at the top, failures at the bottom."""
    lines = ["============================= test session starts ============================="]
    lines.append("platform linux -- Python 3.12.3, pytest-8.2.0")
    lines.append("rootdir: /srv/app")
    lines.append("collected 480 items")
    lines.append("")
    for i in range(380):
        if i % 17 == 0:
            lines.append(f"tests/test_mod_{i:03d}.py::test_case_{i} PASSED [ {i // 5}%]")
        else:
            lines.append(f"tests/test_mod_{i:03d}.py::test_case_{i} PASSED")
    for i in range(failures):
        lines += [
            "",
            f"=================================== FAILURES ===================================",
            f"________________________ test_case_{i} ________________________",
            "",
            "def test_case_%d():" % i,
            "        result = compute(%d)" % i,
            ">       assert result == %d" % (i + 1),
            "E       AssertionError: assert %d == %d" % (i, i + 1),
            "",
            "tests/test_mod_%03d.py:%d: AssertionError" % (i, 40 + i),
        ]
    lines += [
        "",
        "=========================== short test summary info ============================",
    ]
    for i in range(failures):
        lines.append(f"FAILED tests/test_mod_{i:03d}.py::test_case_{i} - AssertionError")
    lines.append("========================= %d failed, 477 passed in 12.4s =========================" % failures)
    return "\n".join(lines)


def _ls_r_output() -> str:
    """A recursive listing: many files, no failures, pure bulk."""
    lines = ["."]
    for d in range(40):
        lines.append(f"./pkg_{d:02d}")
        for i in range(40):
            lines.append(f"./pkg_{d:02d}/module_{i:02d}.py")
        lines.append("")
    return "\n".join(lines)


def _grep_output(files: int = 7, per_file: int = 72) -> str:
    lines = []
    for f in range(files):
        for i in range(per_file):
            lines.append(f"src/unit_{f}.py:{i + 1}:    return self._value_{i}")
    return "\n".join(lines)


def _cfg(**kw) -> Config:
    kw.setdefault("workdir", Path("."))
    return Config(**kw)


# ---------------------------------------------------------------------------
# The strategies
# ---------------------------------------------------------------------------

def test_repeated_lines() -> None:
    """Identical consecutive lines collapse, and the count is stated."""
    text = "setup\n" + ("waiting for lock\n" * 120) + "done\n"
    out, stats = compress_tool_output("bash", text)

    check("repeat: the run collapses to one line",
          out.count("waiting for lock") == 1, str(out.count("waiting for lock")))
    check("repeat: the count is stated",
          "119 identical lines omitted" in out, out[:120])
    check("repeat: the head survives", out.startswith("setup"), out[:20])
    check("repeat: the tail survives", out.rstrip().endswith("done"), out[-20:])
    check("repeat: it actually got smaller",
          stats["saved_chars"] > 0 and len(out) < len(text), str(stats))
    check("repeat: mode names the strategy", stats["mode"] == "shell", stats["mode"])


def test_ansi_stripped() -> None:
    """Terminal colour is cost with no meaning to a model."""
    text = "".join(f"\x1b[32mok\x1b[0m build product line {i}\n" for i in range(200))
    text += "\x1b[31mFAILED tests/test_a.py::test_x\x1b[0m\n"
    out, stats = compress_tool_output("bash", text)

    check("ansi: no escape bytes remain", "\x1b" not in out, repr(out[:40]))
    check("ansi: no CSI fragments remain", "[32m" not in out, repr(out[:40]))
    check("ansi: the text is intact", "ok build product line 0" in out, out[:60])
    check("ansi: a coloured FAILED keeps its text",
          "FAILED tests/test_a.py::test_x" in out, out[-80:])
    check("ansi: stats record a saving", stats["saved_chars"] > 0, str(stats))


def test_traceback_survives() -> None:
    """A traceback and a FAILED line must survive byte-for-byte."""
    traceback = (
        "Traceback (most recent call last):\n"
        '  File "/srv/app/main.py", line 12, in <module>\n'
        "    raise RuntimeError('boom')\n"
        "RuntimeError: boom\n"
    )
    text = "\n".join(["noise line %d" % i for i in range(400)]) + "\n" + traceback + "FAILED test_x\n"
    out, stats = compress_tool_output("bash", text)

    check("traceback: the header survives",
          "Traceback (most recent call last):" in out, "")
    check("traceback: the File frame survives",
          '  File "/srv/app/main.py", line 12, in <module>' in out, "")
    check("traceback: the exception line survives",
          "RuntimeError: boom" in out, "")
    check("traceback: the raise line survives",
          "    raise RuntimeError('boom')" in out, "")
    check("traceback: FAILED test_x survives byte-for-byte",
          "FAILED test_x" in out, "")
    check("traceback: the middle was still elided",
          MARKER in out and stats["saved_chars"] > 0, str(stats))


def test_traceback_in_the_middle() -> None:
    """A failure deep inside the cut region is kept, not elided with it."""
    lines = ["noise %d" % i for i in range(300)]
    lines[150] = "error: cannot continue"
    lines[200] = "AssertionError: nope"
    text = "\n".join(lines)
    out, stats = compress_tool_output("bash", text)

    check("middle: an error: line inside the cut survives",
          "error: cannot continue" in out, "")
    check("middle: an AssertionError inside the cut survives",
          "AssertionError: nope" in out, "")
    check("middle: the elision still happened both sides",
          out.count(MARKER) >= 1, str(out.count(MARKER)))


def test_pytest_context_survives() -> None:
    """The lines around an AssertionError are signal, not body.

    A pytest failure carries no "error" token on its `>` pointer line or on the
    ``___ test_name ___`` banner, so a regex keyed on failure words elides
    exactly the context that makes the exception readable. And a pytest log
    contains `def test_x():` inside traceback excerpts, which is enough to fool
    a source-file detector into eliding the failures as "body".
    """
    text = _pytest_output()
    out, stats = compress_tool_output("bash", text)

    check("pytest: it is not mistaken for source", stats["mode"] != "source",
          stats["mode"])
    check("pytest: the failing-pointer line survives",
          ">       assert result ==" in out, "")
    check("pytest: the test banner survives",
          "________ test_case_0 ________" in out, "")
    check("pytest: the E pointer survives",
          "E       AssertionError: assert 0 == 1" in out, "")
    check("pytest: every FAILED line survives",
          all(f"FAILED tests/test_mod_00{i}.py::test_case_{i}" in out
              for i in range(3)), out[-300:])
    check("pytest: the exit summary survives",
          "3 failed, 477 passed" in out, "")
    check("pytest: the PASSED churn was elided",
          "lanthorn: elided" in out, "")
    check("pytest: it shrank a lot",
          stats["saved_chars"] > 0.5 * len(text), str(stats))


def test_diff_survives() -> None:
    diff = (
        "diff --git a/app/x.py b/app/x.py\n"
        "--- a/app/x.py\n"
        "+++ b/app/x.py\n"
        "@@ -1,3 +1,4 @@\n"
        " import os\n"
        "-removed = True\n"
        "+added = True\n"
        "+also_added = True\n"
        " def f():\n"
    )
    text = "\n".join("noise %d" % i for i in range(400)) + "\n" + diff
    out, _ = compress_tool_output("bash", text)

    for line in ["diff --git a/app/x.py b/app/x.py", "--- a/app/x.py",
                 "+++ b/app/x.py", "@@ -1,3 +1,4 @@", "-removed = True",
                 "+added = True", "+also_added = True"]:
        check(f"diff: {line[:28]!r} survives", line in out, "")


def test_grep_summary() -> None:
    """500 hits keep the first N per file and state the remainder."""
    text = _grep_output(files=7, per_file=72)  # 504 hits
    out, stats = compress_tool_output("grep", text)

    kept = [ln for ln in out.splitlines() if ":" in ln and "lanthorn" not in ln]
    check("grep: the first per-file hits are kept",
          len(kept) == 7 * compress_mod.SEARCH_PER_FILE, str(len(kept)))
    check("grep: the remainder is counted",
          "434 more matches in 7 files" in out, out.splitlines()[-1])
    check("grep: the count is exact",
          "434 more matches" in out, str(504 - 70))
    check("grep: mode is search", stats["mode"] == "search", stats["mode"])
    check("grep: every file still appears",
          all(f"src/unit_{f}.py" in out for f in range(7)), "")


def test_source_structure() -> None:
    """A long source file keeps its declarations and elides the bodies."""
    lines = [f"import module_{i}" for i in range(6)]
    lines.append("")
    lines.append("def solve(a, b):")
    lines += [f"    value_{i} = a + {i}" for i in range(400)]
    lines += ["", "class Engine:", "    def run(self):", "        return 1"]
    lines += [f"    filler_{i} = {i}" for i in range(300)]
    text = "\n".join(lines)

    out, stats = compress_tool_output("read_file", text)
    check("source: mode is source", stats["mode"] == "source", stats["mode"])
    check("source: imports survive", "import module_0" in out, "")
    check("source: a def signature survives", "def solve(a, b):" in out, "")
    check("source: a class signature survives", "class Engine:" in out, "")
    check("source: a method signature survives", "def run(self):" in out, "")
    check("source: the elided range is named",
          "elided" in out and "lines" in out, out[:200])
    check("source: it shrank", stats["saved_chars"] > 0, str(stats))


def test_json_summary() -> None:
    """A long JSON array is summarised with its keys stated."""
    payload = [{"id": i, "name": f"item{i}", "active": True} for i in range(200)]
    text = json.dumps(payload)
    out, stats = compress_tool_output("bash", text)

    check("json: mode is json", stats["mode"] == "json", stats["mode"])
    check("json: the item count is stated", "195 more items" in out, out[-160:])
    check("json: the keys are named", "keys: id, name, active" in out, out[-160:])
    check("json: the first items survive", '"id": 0' in out, out[:200])
    check("json: it shrank", stats["saved_chars"] > 0, str(stats))


def test_json_untouched_when_short() -> None:
    """Below the array threshold there is nothing to summarise."""
    payload = json.dumps([{"id": i} for i in range(5)])
    payload += "\n" + ("pad\n" * 600)
    out, _stats = compress_tool_output("bash", payload)
    check("json: a short array is not summarised",
          "more items" not in out, "")


# ---------------------------------------------------------------------------
# The safety rules
# ---------------------------------------------------------------------------

def test_idempotent() -> None:
    """compress(compress(x)) == compress(x), for every strategy."""
    samples = {
        "shell": _pytest_output(),
        "grep": _grep_output(),
        "list_dir": _ls_r_output(),
        "json": json.dumps([{"id": i} for i in range(300)]),
        "read_file": "\n".join(
            [f"import m{i}" for i in range(6)] + ["def f():"] +
            [f"    body_{i} = {i}" for i in range(500)]),
    }
    for name, text in samples.items():
        once, _ = compress_tool_output(name, text)
        twice, stats2 = compress_tool_output(name, once)
        check(f"idempotent: {name} is stable", once == twice,
              stats2["mode"])
        # "already" when the result is still long enough to be considered,
        # "short" when compression took it below the threshold. Both are the
        # same contract: a second pass changes nothing.
        check(f"idempotent: {name} is a no-op",
              stats2["mode"] in ("already", "short"), stats2["mode"])


def test_short_unchanged() -> None:
    """A result below the threshold is returned untouched, byte for byte."""
    text = "a short result\nwith two lines\n"
    out, stats = compress_tool_output("bash", text)
    check("short: unchanged", out == text, repr(out))
    check("short: mode says so", stats["mode"] == "short", stats["mode"])
    check("short: saved_chars is zero", stats["saved_chars"] == 0,
          str(stats["saved_chars"]))
    check("short: chars accounted for",
          stats["original_chars"] == stats["final_chars"] == len(text), str(stats))


def test_stats_accurate() -> None:
    """saved_chars is original minus final, for a real compression."""
    text = _pytest_output()
    out, stats = compress_tool_output("bash", text)
    check("stats: original_chars is the input length",
          stats["original_chars"] == len(text), str(stats["original_chars"]))
    check("stats: final_chars is the output length",
          stats["final_chars"] == len(out), str(stats["final_chars"]))
    check("stats: saved_chars is the difference",
          stats["saved_chars"] == stats["original_chars"] - stats["final_chars"],
          str(stats))
    check("stats: the difference is real",
          stats["saved_chars"] > 0, str(stats["saved_chars"]))


def test_elision_is_exact() -> None:
    """The marker states how many lines went and which range they occupied."""
    lines = ["line %d" % i for i in range(500)]
    text = "\n".join(lines)
    out, _ = compress_tool_output("bash", text)

    markers = [ln for ln in out.splitlines() if "elided" in ln]
    check("elision: a marker is emitted", bool(markers), str(len(markers)))
    if markers:
        # "… [lanthorn: elided N lines, lines A-B] …"
        import re as _re
        m = _re.search(r"elided (\d+) lines, lines (\d+)-(\d+)", markers[0])
        check("elision: the marker parses", m is not None, markers[0])
        if m:
            count, first, last = int(m.group(1)), int(m.group(2)), int(m.group(3))
            check("elision: the count matches the range",
                  count == last - first + 1, f"{count} vs {first}-{last}")
            check("elision: the range names real lines",
                  1 <= first <= last <= 500, f"{first}-{last}")


def test_config_switch() -> None:
    """The config switch turns compression off, and defaults on."""
    text = _pytest_output()
    on_cfg = _cfg(compress_output=True)
    off_cfg = _cfg(compress_output=False)

    on, _ = compress_tool_output("bash", text, on_cfg)
    off, stats = compress_tool_output("bash", text, off_cfg)

    check("config: compression happens when on", len(on) < len(text), str(len(on)))
    check("config: output is unchanged when off", off == text, repr(off[:40]))
    check("config: mode says disabled", stats["mode"] == "disabled", stats["mode"])
    check("config: the default is on", Config().compress_output is True, "")


def test_never_raises() -> None:
    """Pathological input returns rather than raises."""
    cases = {
        "binary-ish": "".join(chr(b % 256) for b in range(20000)),
        "enormous line": "x" * 500_000,
        "nul bytes": "\x00" * 30000,
        "cr only": "progress\r" * 5000,
        "square brackets": "[" * 10000,
        "deep-ish json": "[" * 2000 + "]" * 2000,
        "lone carriage": "\r" * 10000,
        "mixed newlines": ("a\r\nb\rc\n" * 3000),
        "empty": "",
        "only newlines": "\n" * 5000,
    }
    for label, text in cases.items():
        try:
            out, stats = compress_tool_output("bash", text)
            ok = isinstance(out, str) and isinstance(stats, dict)
        except Exception as e:  # noqa: BLE001 - that is the thing under test
            ok = False
            out, stats = "", {"error": repr(e)}
        check(f"robust: {label} does not raise", ok, stats.get("mode", ""))
        check(f"robust: {label} returned a string", isinstance(out, str), "")


def test_unknown_tool_and_types() -> None:
    """An unknown tool name and a non-string input are handled, not guessed at."""
    text = _ls_r_output()
    out, stats = compress_tool_output("some_mcp_tool", text)
    check("unknown: an unknown tool still compresses",
          len(out) < len(text), stats["mode"])
    out2, stats2 = compress_tool_output("bash", 12345)
    check("unknown: a non-string input does not raise",
          isinstance(out2, str), stats2["mode"])


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------

def test_wiring() -> None:
    """tools.execute compresses before it truncates.

    The order is the point: a result that fits after compression must reach
    the model whole rather than be cut at 20k and lose its middle.
    """
    text = _pytest_output()
    cfg = _cfg(compress_output=True, max_output_chars=20_000)
    finished = tools_mod._finish("bash", text, cfg)

    check("wiring: _finish compresses", len(finished) < len(text), str(len(finished)))
    check("wiring: no truncation marker when compression sufficed",
          "truncated" not in finished, "")
    check("wiring: the failure lines survive to the model",
          "FAILED tests/test_mod_000.py::test_case_0" in finished, "")
    check("wiring: the traceback survives to the model",
          "AssertionError" in finished, "")

    off = _cfg(compress_output=False, max_output_chars=20_000)
    raw = tools_mod._finish("bash", text, off)
    check("wiring: the switch reaches _finish",
          raw == tools_mod._truncate(text, 20_000), str(len(raw)))

    tight = _cfg(compress_output=True, max_output_chars=400)
    bounded = tools_mod._finish("bash", text, tight)
    check("wiring: truncation still bounds the result",
          len(bounded) <= 400 + 80, str(len(bounded)))
    check("wiring: the truncation marker is still honest",
          "truncated" in bounded, bounded[-80:])


def test_tools_path_end_to_end() -> None:
    """A real bash tool call through execute() comes back compressed."""
    with __import__("tempfile").TemporaryDirectory() as d:
        cfg = _cfg(workdir=Path(d), compress_output=True)
        body = "#!/bin/sh\n" + "for i in $(seq 1 400); do echo 'identical line'; done\n"
        path = Path(d) / "run.sh"
        path.write_text(body)
        result = tools_mod.execute("bash", {"command": "sh run.sh"}, cfg)
        check("e2e: the tool ran", result.meta.get("exit") == 0, str(result.meta))
        body_lines = [ln for ln in result.output.splitlines() if ln == "identical line"]
        check("e2e: the output collapsed to one line",
              len(body_lines) == 1, str(len(body_lines)))
        check("e2e: the count is stated",
              "identical lines omitted" in result.output, result.output[:80])


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> int:
    test_repeated_lines()
    test_ansi_stripped()
    test_traceback_survives()
    test_traceback_in_the_middle()
    test_pytest_context_survives()
    test_diff_survives()
    test_grep_summary()
    test_source_structure()
    test_json_summary()
    test_json_untouched_when_short()
    test_idempotent()
    test_short_unchanged()
    test_stats_accurate()
    test_elision_is_exact()
    test_config_switch()
    test_never_raises()
    test_unknown_tool_and_types()
    test_wiring()
    test_tools_path_end_to_end()

    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
