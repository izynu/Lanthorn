"""The launch-time provider/model picker.

What is checked here is the part that must not be wrong: that a run with no
terminal never blocks or prints, that a catalog which cannot be fetched
degrades to a typed id instead of raising, that free-only is on by default and
really filters, and that a remembered choice is what the next launch offers.

No network. The catalog is injected through ``pick``'s own ``fetcher``
parameter, so what is tested is the picker's logic rather than anyone's
uptime.
"""

import io
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PASS = 0
FAIL = 0


def check(name, ok, extra=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"PASS  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}  {extra}")


# --- an isolated home, before anything imports it ---------------------------

HOME = Path(tempfile.mkdtemp(prefix="zz-pick-"))
os.environ["LANTHORN_HOME"] = str(HOME)
for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN",
            "OPENAI_API_KEY", "OPENAI_BASE_URL",
            "DEEPSEEK_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
            "NVIDIA_API_KEY", "NUMES_API_KEY"):
    os.environ.pop(var, None)

from lanthorn import pick as pick_mod  # noqa: E402
from lanthorn import providers as prov  # noqa: E402


class Tty(io.StringIO):
    """A stream that claims to be a terminal, and records what was written.

    ``isatty`` is the whole gate the picker uses, so this is the minimum a
    test needs to reach the menu without a real terminal.
    """

    def isatty(self):
        return True


def feed(*lines):
    """Input for one session: each argument is one answered line."""
    return Tty("\n".join(lines) + "\n")


def menu_for(provider_key, ids, free_ids, error=""):
    """A fetcher that answers for exactly one provider, and nothing else."""

    def fetcher(provider, key):
        if provider.key != provider_key:
            return [], [], "not under test"
        return ids, free_ids, error

    return fetcher


def test_series_labels() -> None:
    """Rows are numbered 1, 2, 3 - and a typed number selects that row."""
    check("series: row one is 1", pick_mod._series(1) == "1")
    check("series: row nineteen is 19", pick_mod._series(19) == "19")

    check("label: a number names its row", pick_mod._label_index("3", 19) == 3)
    check("label: zero is not a row", pick_mod._label_index("0", 19) is None)
    check("label: past the end is not a row",
          pick_mod._label_index("20", 19) is None)
    check("label: a word is not a row", pick_mod._label_index("free", 19) is None)
    # The previous letter menu is a habit, not a rule: one letter still lands.
    check("label: a single letter still resolves",
          pick_mod._label_index("C", 19) == 3)


def test_alphabetical_rows() -> None:
    """Providers are listed by key — the leftmost column — alphabetically."""
    out = Tty()
    pick_mod.pick(
        stream_in=feed("q"), stream_out=out,
        fetcher=menu_for("numes", ["free/b"], ["free/b"]),
    )
    plain = re.sub(r"\033\[[0-9;]*[A-Za-z]", "", out.getvalue())
    # Read the KEYS straight off the rendered rows instead of hardcoding an
    # order that a new provider would invalidate. The key is the first word
    # after "N." and it is the column the operator scans.
    # The last numbered row is the "back" affordance, which is not a provider.
    keys = [m.group(1) for m in
            re.finditer(r"^\s*(?:\u2726\s+)?\S?\s*\d+\.\s+(\S+)", plain, re.M)]
    keys = [k for k in keys if k != "back"]
    check("order: rows render as a numbered list", len(keys) > 5, str(len(keys)))
    check("order: the keys are alphabetical",
          keys == sorted(keys, key=str.casefold), str(keys[:6]))
    check("order: the first row is the alphabetically first key",
          keys[:1] == ["aihubmix"], str(keys[:3]))


def test_numbers_select_rows() -> None:
    """A number picks that provider, and row 1 is the first listed name."""
    out = Tty()
    result = pick_mod.pick(
        stream_in=feed("1", ""), stream_out=out,
        fetcher=menu_for("numes", ["free/b"], ["free/b"]),
    )
    check("numbers: row 1 selects the first listed provider",
          isinstance(result, tuple) and result[0] == "aihubmix", str(result))
    plain = re.sub(r"\033\[[0-9;]*[A-Za-z]", "", out.getvalue())
    check("numbers: the menu lists numbered rows",
          re.search(r"^\s*\S+\s+1\.\s", plain, re.M) is not None,
          plain[:200])


def test_selection_has_no_background() -> None:
    """The marked row is coloured text; only the accent foreground is written."""
    pick_mod._init_colour(Tty())
    sel = pick_mod._c("sel")
    check("selection: no background sequence", "\033[48;" not in sel, repr(sel))
    check("selection: the accent carries it", "255;143;216" in sel, repr(sel))
    check("selection: and it is still marked bold", "\033[1m" in sel, repr(sel))


def test_rows_have_no_background() -> None:
    """Nothing anywhere in a rendered menu paints a background."""
    out = Tty()
    pick_mod.pick(
        stream_in=feed("q"), stream_out=out,
        fetcher=menu_for("numes", ["free/b"], ["free/b"]),
    )
    rendered = out.getvalue()
    check("selection: no row sets a background",
          "\033[48;" not in rendered, "background found")
    check("selection: and colour is actually on", "\033[38;2;" in rendered,
          "no foreground colour")


def test_colour_gating() -> None:
    """ANSI only on a terminal - never into a pipe."""
    pick_mod._init_colour(Tty())
    check("colour: a terminal gets ANSI", pick_mod._COLOUR_ON)
    check("colour: the accent is Zynu's", "255;143;216" in pick_mod._c("accent"))

    class Pipe:
        def write(self, _s): pass
        def flush(self): pass
        def isatty(self): return False

    pick_mod._init_colour(Pipe())
    check("colour: a pipe gets none", not pick_mod._COLOUR_ON)
    check("colour: and the helpers emit nothing", pick_mod._c("accent") == "")


def test_model_menu_back_row() -> None:
    """The back row of the model list returns to the provider menu.

    It used to raise UnboundLocalError: the index was assigned only on the
    branch that picked a model, and the back branch compared an unbound name.
    """
    out = Tty()
    # Two models means the back row is 3. An earlier version of this test fed
    # a key that picked a model, so it returned before touching the back row
    # and passed while the crash was still there.
    result = pick_mod.pick(
        stream_in=feed("13", "3", "q"),
        stream_out=out,
        fetcher=menu_for("numes", ["free/a", "free/b"], ["free/a", "free/b"]),
    )
    check("model back: the back row leaves without raising", result is None,
          repr(result))
    text = out.getvalue()
    check("model back: and it lands back on the provider menu",
          text.count("select a provider") == 2, str(text.count("select a provider")))
    check("model back: after having shown the model menu",
          "select a model" in text, "model menu never rendered")


def test_prompts_are_numbered() -> None:
    """The prompt names the numbers the rows actually carry."""
    out = Tty()
    pick_mod.pick(
        stream_in=feed("q"), stream_out=out,
        fetcher=menu_for("numes", ["a"], []),
    )
    text = out.getvalue()
    check("prompt: the provider prompt is numbered", "choose 1–" in text, text[:200])
    check("prompt: and no letter range survives",
          "choose A–" not in text, text[:200])


def main():
    # --- a non-terminal is nobody to ask ----------------------------------
    # Both directions matter: a piped stdin and a captured stdout each mean a
    # script, and a menu printed into a captured stream is noise in a log.
    empty = io.StringIO("")
    out = io.StringIO()
    result = pick_mod.pick(stream_in=empty, stream_out=out,
                           fetcher=menu_for("numes", ["a"], []))
    check("a non-tty stdin returns None", result is None, repr(result))
    check("a non-tty run prints nothing", out.getvalue() == "",
          repr(out.getvalue()[:80]))

    result = pick_mod.pick(stream_in=Tty("\n"), stream_out=io.StringIO(),
                           fetcher=menu_for("numes", ["a"], []))
    check("a non-tty stdout returns None", result is None, repr(result))

    # A stream with no isatty at all must not raise.
    class NoTty:
        def readline(self):
            return "\n"

        def write(self, _text):
            return None

        def flush(self):
            return None

    check("a stream with no isatty is not a terminal",
          pick_mod.pick(stream_in=NoTty(), stream_out=NoTty()) is None)

    # --- the state file round-trips ---------------------------------------
    check("nothing remembered at first", pick_mod.read_last() is None,
          repr(pick_mod.read_last()))
    pick_mod.write_last("numes", "deepseek/deepseek-v4.1-flash:free", True)
    check("a pick is remembered", pick_mod.read_last()
          == ("numes", "deepseek/deepseek-v4.1-flash:free", True),
          repr(pick_mod.read_last()))
    check("free-only was stored as on",
          pick_mod.state_file().read_text(encoding="utf-8").splitlines()[2] == "1")
    check("the file lives in the state dir",
          pick_mod.state_file() == HOME / "pick", str(pick_mod.state_file()))

    # An explicit "off" survives, and a truncated file does not turn spending on.
    pick_mod.write_last("numes", "paid/model", False)
    check("free-only off round-trips", pick_mod.read_last()[2] is False)
    pick_mod.state_file().write_text("numes\npaid/model\n", encoding="utf-8")
    check("a missing third line means free-only on",
          pick_mod.read_last() == ("numes", "paid/model", True),
          repr(pick_mod.read_last()))

    # --- a remembered choice is the default -------------------------------
    pick_mod.write_last("numes", "free/b", True)
    out = Tty()
    result = pick_mod.pick(
        stream_in=feed("", ""), stream_out=out,
        fetcher=menu_for("numes", ["paid/a", "free/b"], ["free/b"]),
    )
    check("enter on the menu takes the remembered provider and model",
          result == ("numes", "free/b"), repr(result))
    check("the remembered provider is marked last used",
          "(last used)" in out.getvalue(), out.getvalue()[:400])

    # --- free-only is on by default, and really filters --------------------
    try:
        pick_mod.state_file().unlink()
    except OSError:
        pass
    out = Tty()
    result = pick_mod.pick(
        stream_in=feed("numes", ""), stream_out=out,
        fetcher=menu_for("numes", ["paid/a", "free/b"], ["free/b"]),
    )
    check("free-only defaults on, so a paid model is not offered",
          result == ("numes", "free/b"), repr(result))
    shown = out.getvalue()
    check("the paid id is absent from a free-only menu",
          "paid/a" not in shown, shown[-400:])

    # "*" toggles the filter off, and the paid rows come back. It is not "f":
    # rows are labelled A, B, C … now, so F is the sixth provider.

    out = Tty()
    result = pick_mod.pick(
        stream_in=feed("numes", "*", "1"), stream_out=out,
        fetcher=menu_for("numes", ["paid/a", "free/b"], ["free/b"]),
    )
    check("* shows the paid catalogue", "paid/a" in out.getvalue(),
          out.getvalue()[-600:])
    check("a paid pick is returned when the filter is off",
          result == ("numes", "paid/a"), repr(result))
    check("the toggle is remembered", pick_mod.read_last()[2] is False,
          repr(pick_mod.read_last()))

    # --- a provider with no free tier still lists something ---------------
    # Free-only on, and a catalog with nothing free: the rows still appear,
    # because a provider with no free tier must not be unreachable from the
    # launcher. The sub-heading says why, so the listing is not a silent lie.
    pick_mod.write_last("numes", "", True)
    out = Tty()
    result = pick_mod.pick(
        stream_in=feed("openrouter", ""), stream_out=out,
        fetcher=menu_for("openrouter", ["paid/only-model"], []),
    )
    check("an empty free list falls back to the whole catalog",
          result == ("openrouter", "paid/only-model"), repr(result))
    check("and says why", "no free models listed" in out.getvalue(),
          out.getvalue()[-500:])

    # --- an unreadable catalog degrades to a typed id ---------------------
    out = Tty()
    result = pick_mod.pick(
        stream_in=feed("deepseek", "deepseek-chat-x"), stream_out=out,
        fetcher=menu_for("deepseek", [], [], error="could not reach host"),
    )
    check("an empty catalog falls back to a typed id",
          result == ("deepseek", "deepseek-chat-x"), repr(result))
    check("the fallback names the failure", "could not reach host" in
          out.getvalue(), out.getvalue()[-500:])

    # A fetcher that raises is the same case: no catalog, not a crash.
    def exploding(provider, key):
        raise RuntimeError("boom")

    result = pick_mod.pick(
        stream_in=feed("deepseek", ""), stream_out=Tty(), fetcher=exploding,
    )
    check("a raising fetcher does not crash the picker",
          result is not None and result[0] == "deepseek", repr(result))

    # A filter turned off on the provider screen survives the degraded path:
    # the toggle is the operator's, and a catalog failure is not a reason to
    # quietly re-enable it.
    pick_mod.write_last("numes", "", True)
    pick_mod.pick(
        stream_in=feed("*", "deepseek", "typed-model"), stream_out=Tty(),
        fetcher=menu_for("deepseek", [], []),
    )
    check("a toggle off survives the typed-id fallback",
          pick_mod.read_last() == ("deepseek", "typed-model", False),
          repr(pick_mod.read_last()))

    # --- a typed catalog falls back to the provider's own default ---------
    out = Tty()
    result = pick_mod.pick(
        stream_in=feed("deepseek", ""), stream_out=out,
        fetcher=menu_for("deepseek", [], []),
    )
    default = getattr(prov.BY_KEY["deepseek"].mod(), "DEFAULT_MODEL", "")
    check("enter on an empty catalog takes the provider default",
          result == ("deepseek", default), f"{result!r} vs {default!r}")

    # --- back from the model menu returns to the provider menu ------------
    out = Tty()
    result = pick_mod.pick(
        stream_in=feed("deepseek", "b", "openai", ""), stream_out=out,
        fetcher=menu_for("deepseek", ["ds-1"], []),
    )
    check("b goes back to the provider menu rather than aborting",
          result is not None and result[0] == "openai", repr(result))

    # --- q leaves without starting anything -------------------------------
    check("q on the provider menu leaves nothing chosen",
          pick_mod.pick(stream_in=feed("q"), stream_out=Tty(),
                        fetcher=menu_for("numes", ["a"], [])) is None)
    check("eof leaves nothing chosen",
          pick_mod.pick(stream_in=Tty(""), stream_out=Tty(),
                        fetcher=menu_for("numes", ["a"], [])) is None)

    # --- the launcher's exports -------------------------------------------
    os.environ["DEEPSEEK_API_KEY"] = "sk-test-key-1234"
    exports = pick_mod.shell_exports("deepseek", "deepseek-chat-x")
    check("exports name the provider's endpoint",
          "export ANTHROPIC_BASE_URL=" in exports, exports[:300])
    check("exports carry the model",
          "export ANTHROPIC_MODEL='deepseek-chat-x'" in exports, exports[:300])
    check("exports carry the key",
          "'sk-test-key-1234'" in exports, exports[:300])
    check("every export line is quoted",
          all("='" in line for line in exports.splitlines()), exports[:300])
    os.environ.pop("DEEPSEEK_API_KEY")

    check("an unknown provider exports nothing",
          pick_mod.shell_exports("nope", "m") == "")

    # A quote in a value must not break out of the shell word.
    quoted = pick_mod._shell_quote("it's")
    check("a single quote is escaped for the shell",
          quoted == "'it'\\''s'", quoted)

    test_series_labels()
    test_alphabetical_rows()
    test_numbers_select_rows()
    test_selection_has_no_background()
    test_rows_have_no_background()
    test_colour_gating()
    test_model_menu_back_row()
    test_prompts_are_numbered()

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
