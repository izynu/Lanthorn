"""Prompt caching and history aging: the two things that stop the re-billing.

Run:  python tests/test_token_economy.py   (from an activated venv)

Measured before this existed: a 20-turn session made ~60 requests and billed
3,517,020 input tokens, of which only 114,000 were new — 96.8% was an identical
prefix sent again at full price. Two mechanisms fix that, and both are easy to
break silently, so they are pinned here:

* **A cache breakpoint**, which only pays if the prefix in front of it is
  byte-identical between turns. A prompt that embeds a timestamp, a turn counter
  or a compaction recap *ahead of* the stable doctrine would miss on every
  request and still look like it was working.
* **History aging**, which has to be idempotent (it runs before every request),
  must never touch the newest turns, and must never remove a `tool_use` block —
  an unmatched use is a hard API error, so getting this wrong does not degrade
  the session, it kills it.

Everything here is offline: nothing is sent anywhere.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lanthorn.agent import Agent  # noqa: E402
from lanthorn.config import Config  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    RESULTS.append((name, ok, extra))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {extra}")


def _agent(**kw) -> Agent:
    wd = Path(tempfile.mkdtemp())
    kw.setdefault("base_url", "http://x")
    return Agent(Config(workdir=wd, api_key="k", **kw))


def _turn(agent: Agent, i: int, size: int = 5_000) -> None:
    agent.messages.append({"role": "user", "content": f"turn {i}"})
    agent.messages.append({"role": "assistant", "content": [
        {"type": "tool_use", "id": f"t{i}", "name": "bash", "input": {}}]})
    agent.messages.append({"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": f"t{i}", "content": "X" * size}]})


# ---------------------------------------------------------------------------
# Caching
# ---------------------------------------------------------------------------

def test_cache_markers() -> None:
    a = _agent()
    check("cache: the anthropic route is cacheable", a._cache_ok())

    system = a._system_blocks()
    check("cache: the system prompt is a block list", isinstance(system, list))
    check("cache: the system block carries a breakpoint",
          isinstance(system, list)
          and system[0].get("cache_control") == {"type": "ephemeral"})

    tools = a._cached_tools()
    check("cache: the breakpoint is on the LAST tool",
          "cache_control" in tools[-1])
    check("cache: no other tool is marked",
          not any("cache_control" in t for t in tools[:-1]))
    check("cache: tool_schemas() is not mutated by the marker",
          not any("cache_control" in t for t in a.tool_schemas()))


def test_prefix_is_stable() -> None:
    """The whole point: the cacheable head cannot change between turns."""
    a = _agent()
    first = a.system_prompt()
    for i in range(5):
        _turn(a, i)
    check("cache: the system prompt is byte-identical across turns",
          a.system_prompt() == first)

    # A recap is appended at the TAIL. If it were a head, every turn after a
    # compaction would change the prefix and miss the cache.
    a._summary = "earlier work was summarised"
    check("cache: a recap is appended as a tail, leaving the head intact",
          a.system_prompt().startswith(first))

    messages = a._cached_messages()
    newest = messages[-1]["content"]
    check("cache: the newest message carries the breakpoint",
          isinstance(newest, list)
          and any(isinstance(b, dict) and b.get("cache_control") for b in newest))
    check("cache: self.messages keeps its own shape",
          a.messages[-1] is not messages[-1])


def test_openai_route_is_untouched() -> None:
    """cache_control is an Anthropic field; an OpenAI body must not carry it."""
    a = _agent(base_url="https://api.example/v1", protocol="openai")
    check("cache: the openai route is not cacheable", not a._cache_ok())
    check("cache: its system prompt stays a bare string",
          isinstance(a._system_blocks(), str))
    check("cache: its tools are unmarked",
          not any("cache_control" in t for t in a._cached_tools()))


# ---------------------------------------------------------------------------
# Aging
# ---------------------------------------------------------------------------

def _results(messages: list[dict]) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    out[b["tool_use_id"]] = b["content"]
    return out


def test_aging_protects_recent_turns() -> None:
    a = _agent()
    for i in range(6):
        _turn(a, i)
    aged = a._age_history(a.messages)
    res = _results(aged)
    keep = a.AGE_KEEP_TURNS
    check("age: results older than the window are stubbed",
          all("elided" in res[f"t{i}"] for i in range(6 - keep)), f"keep={keep}")
    check("age: the newest turns are byte-identical",
          all("elided" not in res[f"t{i}"] for i in range(6 - keep, 6)))
    check("age: the saving is counted", a._history_elided_chars > 0,
          str(a._history_elided_chars))


def test_aging_is_idempotent() -> None:
    a = _agent()
    for i in range(6):
        _turn(a, i)
    once = a._age_history(a.messages)
    twice = a._age_history(once)
    check("age: a second pass changes nothing", _results(once) == _results(twice))


def test_aging_keeps_tool_pairs() -> None:
    """Removing a tool_use orphans its result and the API rejects the turn."""
    a = _agent()
    for i in range(6):
        _turn(a, i)
    aged = a._age_history(a.messages)
    uses = sum(1 for m in aged if isinstance(m["content"], list)
               for b in m["content"] if b.get("type") == "tool_use")
    check("age: every tool_use survives", uses == 6, str(uses))
    check("age: every tool_result survives", len(_results(aged)) == 6,
          str(len(_results(aged))))


def test_aging_does_not_mutate_input() -> None:
    a = _agent()
    for i in range(6):
        _turn(a, i)
    before = _results(a.messages)
    a._age_history(a.messages)
    check("age: the input history is untouched", _results(a.messages) == before)


def test_aging_switch() -> None:
    a = _agent()
    a.cfg.age_history = False
    for i in range(6):
        _turn(a, i)
    aged = a._age_history(a.messages)
    check("age: the switch off returns everything verbatim",
          all("elided" not in v for v in _results(aged).values()))


# ---------------------------------------------------------------------------

def main() -> int:
    test_cache_markers()
    test_prefix_is_stable()
    test_openai_route_is_untouched()
    test_aging_protects_recent_turns()
    test_aging_is_idempotent()
    test_aging_keeps_tool_pairs()
    test_aging_does_not_mutate_input()
    test_aging_switch()

    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
