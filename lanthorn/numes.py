"""Numes — an OpenAI-only inference marketplace, reached directly.

Numes (``api.numes.ai``) is a marketplace: independent providers serve a shared
catalog of OpenAI-compatible chat models behind one key. It is a *direct*
source in the same sense NVIDIA and InferX are — the upstream speaks Chat
Completions itself, so there is no LiteLLM proxy, no port to start and no
health check. The route is declared in :mod:`lanthorn.sources`
(:data:`~lanthorn.sources.NUMES_DIRECT`) and the profile below is the whole
install.

Measured on this box, 2026-11-22, against the live endpoint:

* ``POST /api/v1/chat/completions`` answers a plain completion. Numes has **no
  ``/v1/messages``** route — an Anthropic-native client pointed at it 404s on
  every turn — which is exactly why this is routed through
  :mod:`lanthorn.openai_compat` rather than left to the Messages transport.
  The translation is real and already written: ``openai_compat`` builds the
  Chat Completions body, streams SSE, and maps ``tool_calls`` back to the
  harness's typed events, so nothing here re-implements a client.
* ``GET /api/v1/models`` is **key-gated**: it answers
  ``401 {"error": {"code": 401, "message": "invalid credentials"}}`` without a
  key and 200 with one. That is load-bearing for the switch —
  ``_switch_direct`` probes the Models route with the profile's token, so a bad
  key is refused at switch time rather than met as a 401 on the first turn.
* The catalog carries **308 chat ids**, each with a real ``context_length`` and
  a real ``pricing`` block (``prompt`` / ``completion`` per token). That is
  richer than any other catalog in this tree — most publish an id and nothing
  else — so this module reads both rather than guessing at a window or a price.
* Ids are ``vendor/model`` (``deepseek/deepseek-v4.1-flash``,
  ``anthropic/claude-sonnet-5``), and the ones with a free tier are suffixed
  ``:free`` (``deepseek/deepseek-v4.1-flash:free``, priced at 0). Nine ids
  carried the suffix when this was written.
* Numes caps ``max_tokens`` at 131,072 and rejects unknown fields per model
  rather than ignoring them, which is why the transport sends a core field set
  and nothing speculative.

**The catalog is priced, and that shapes this module.** ``free`` is a real
property here, not an account allowance: an id ending ``:free`` costs nothing,
and every other id has a measured per-token price. :func:`price_for` returns
the catalog's number, so ``/model`` and ``/cost`` bill a Numes model at Numes'
own rate instead of this harness's labelled estimate — and read ``free`` for the
``:free`` ids. A model the catalog does not know returns ``None``, which is the
honest "nothing here can price this" answer every other module gives.

The id goes on the wire unchanged — there is no alias half to translate, unlike
a proxy's renamed models — so a switch lands on the live catalog's own spelling
and ``/model`` offers exactly the ids this endpoint serves.

Nothing here echoes a key. The profile is written mode 600 and read back the
same way every other source's is.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

LANTHORN_HOME = Path(os.environ.get("LANTHORN_HOME") or (Path.home() / ".lanthorn"))

#: The API root. Numes appends nothing else: chat lives at ``/chat/completions``
#: and the catalog at ``/models``, both under this base. No proxy sits in front
#: of it, which is why it is a ``DirectRoute`` base URL and not a localhost port.
API_BASE_URL = "https://api.numes.ai/api/v1"

#: The model catalog. A key is required — see the module docstring — so a fetch
#: with no token answers 401 rather than a list.
MODELS_URL = f"{API_BASE_URL}/models"

#: The profile ``/numes-api-setup`` writes and every lookup reads.
PROFILE = LANTHORN_HOME / "numes" / "source"

#: Numes keys are issued as ``sk-numes-v1-<token>``. A hint for the confirmation
#: line, never a gate: the upstream is the authority on its own keys, and
#: refusing a real key of an unexpected shape would be worse than storing it and
#: letting one 401 say so.
KEY_PREFIX = "sk-numes-v1-"

#: The model a switch selects when the profile names none.
#:
#: The free id the operator's own Numes proxy defaults to, measured answering a
#: chat turn — 1M-token window, priced at 0 on both sides. Starting on a free
#: model is deliberate: a first switch should not spend anything.
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash:free"

#: A fetched catalog older than this is refetched rather than trusted. The
#: marketplace lineup moves (nine ``:free`` ids one week, a different nine the
#: next), so a stale list is exactly the wrong list this picker exists to avoid.
CACHE_TTL = 300.0

#: The window to plan against when the catalog did not send one.
#:
#: Every id in today's catalog carries ``context_length``, so this is a
#: backstop rather than a guess that matters — but the direction is still
#: deliberate. 256K is the modal measured value across Numes' catalog, not the
#: harness's 1M fallback: a window assumed too *small* compacts early and is
#: survivable, one assumed too *large* overflows mid-turn and is not.
DEFAULT_CONTEXT = 262_144

#: Families that cannot answer a chat turn, matched as substrings of the
#: lowercased id. Numes' catalog is mostly chat models but does list
#: ``deepseek/deepseek-ocr-2`` and image/audio endpoints beside them, so unlike
#: InferX's list this one filters today. Deliberately narrow, and it errs
#: toward **keeping** an unknown id: hiding one the operator could have used is
#: worse than showing one that 400s, because the error is immediate and
#: self-explanatory.
_NON_CHAT_MARKERS: tuple[str, ...] = (
    "embed", "bge", "rerank", "ranking", "reward",
    "clip", "vila", "kosmos", "deplot", "diffusion", "cosmos",
    "guard", "safety", "jailbreak", "detector", "pii",
    "parse", "whisper", "tts", "audio", "image", "ocr",
)


@dataclass(frozen=True)
class Model:
    """One entry from Numes' model catalog.

    Only the fields the catalog actually sends are stored. Unlike InferX the
    catalog publishes a window *and* a price, so both live here and neither is
    derived from a table: a number the upstream measured beats a number this
    module would have to invent.
    """

    id: str
    owned_by: str = ""
    created: int | None = None
    context: int | None = None
    #: ``(prompt, completion)`` per token, as the catalog sent them. ``None``
    #: when the catalog sent no pricing block at all — which is not the same as
    #: zero, and is why :func:`price_for` can tell "free" from "unpriced".
    price: tuple[float, float] | None = None

    @property
    def is_free(self) -> bool:
        """Whether this id costs nothing, by the catalog's own pricing.

        ``:free`` is Numes' own suffix and the authoritative signal; the price
        block is the corroborating one. Either saying zero is enough — an id
        can be listed free before its price row lands, and a price of zero is
        still free.
        """
        if self.id.endswith(":free"):
            return True
        return self.price == (0.0, 0.0)

    @property
    def free(self) -> bool:
        """Whether this model costs nothing to call — the harness's ``free`` flag.

        A priced model is not free, and billing it as free would understate
        ``/cost``. This is the one catalog in this tree that can answer the
        question honestly, so it does.
        """
        return self.is_free

    @property
    def chat(self) -> bool:
        """Whether this model can answer a text turn, by family."""
        lowered = self.id.lower()
        return not any(marker in lowered for marker in _NON_CHAT_MARKERS)

    @property
    def context_length(self) -> int:
        """The window to plan against, in tokens.

        The catalog's figure when it sent one, else :data:`DEFAULT_CONTEXT`.
        Never ``None``: a caller planning context needs a number, and the
        fallback direction is the recoverable one. See the module docstring.
        """
        return self.context or DEFAULT_CONTEXT

    @property
    def blurb(self) -> str:
        """A one-line description for the picker."""
        kind = "free" if self.is_free else "priced"
        return f"{kind} · {self.context_length // 1000}k ctx"


# ---------------------------------------------------------------------------
# keys and profiles
# ---------------------------------------------------------------------------


def is_numes(base_url: str | None) -> bool:
    """Whether *base_url* points at a Numes endpoint.

    Matched on host, because this route has no port to match on. The path is
    ``/api/v1`` in every configuration Numes publishes, but only the host is
    matched so a deployment that renames the API root still resolves.
    """
    return "api.numes.ai" in (base_url or "").strip().lower()


#: Generic name for the same test, so code that handles several sources
#: uniformly can call ``mod.active_endpoint(url)``.
active_endpoint = is_numes


def _read_exports(path: Path) -> dict[str, str]:
    """Parse ``export VAR="value"`` lines from a profile, without a shell."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("export "):
            continue
        body = line[len("export "):]
        if "=" not in body:
            continue
        name, _, value = body.partition("=")
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name:
            out[name] = value
    return out


def load_credentials() -> tuple[str, str, str] | None:
    """The Numes key, however the operator supplied it.

    Resolved in order, first hit wins:

      1. ``ANTHROPIC_AUTH_TOKEN``/``ANTHROPIC_API_KEY`` in the environment,
         when ``ANTHROPIC_BASE_URL`` points at a Numes host — i.e. the operator
         sourced a profile before launching.
      2. ``NUMES_API_KEY`` in the environment — the name Numes' own tooling
         exports, so a shell already set up for it needs no second copy.
      3. Lanthorn's own profile, written by ``/numes-api-setup``.

    Returns ``(token, model, origin)`` or ``None``. The token is never logged
    or returned to the transcript — only ``origin`` (a path, or "environment").
    """
    if is_numes(os.environ.get("ANTHROPIC_BASE_URL")):
        token = (os.environ.get("ANTHROPIC_AUTH_TOKEN")
                 or os.environ.get("ANTHROPIC_API_KEY") or "")
        if token:
            return token, os.environ.get("ANTHROPIC_MODEL", ""), "environment"

    env_token = (os.environ.get("NUMES_API_KEY") or "").strip()
    if env_token:
        return env_token, "", "environment (NUMES_API_KEY)"

    exports = _read_exports(PROFILE)
    token = exports.get("ANTHROPIC_AUTH_TOKEN") or exports.get("ANTHROPIC_API_KEY")
    if token:
        return token, exports.get("ANTHROPIC_MODEL", ""), str(PROFILE)

    return None


def save_key(token: str, model: str = "") -> Path:
    """Write the key to Lanthorn's own Numes profile, mode 600.

    Same ``source`` format as every other profile, so it can be sourced by a
    shell as well as read by the harness. ``ANTHROPIC_BASE_URL`` names the API
    root itself — there is no proxy to name — and ``ANTHROPIC_MODEL`` carries
    the model the operator was on, so setting a key does not silently reset it.
    """
    token = (token or "").strip()
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(PROFILE.parent, 0o700)
    except OSError:
        pass
    body = (
        "# Lanthorn — Numes profile (written by /numes-api-setup)\n"
        "# Treat this file as a credential. Never commit it.\n"
        f'export ANTHROPIC_BASE_URL="{API_BASE_URL}"\n'
        f'export ANTHROPIC_AUTH_TOKEN="{token}"\n'
        f'export ANTHROPIC_MODEL="{model or DEFAULT_MODEL}"\n'
        'export ANTHROPIC_API_KEY=""\n'
    )
    # Create with 600 from the outset, then rewrite in place: never a window in
    # which the key sits in a world-readable file.
    fd = os.open(PROFILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(body)
    try:
        os.chmod(PROFILE, 0o600)
    except OSError:
        pass
    return PROFILE


def has_key() -> bool:
    return load_credentials() is not None


def looks_like_key(value: str) -> bool:
    """A cheap sanity check before writing a key, so a typo fails loudly.

    Deliberately loose — the upstream decides what is valid, not us — but
    strict enough to catch a pasted shell line or a bare word. The
    ``sk-numes-v1-`` prefix is *not* required: a real key of an unexpected
    shape is worth more stored than rejected, and a wrong one only costs a
    single 401.
    """
    value = (value or "").strip()
    if len(value) < 20 or any(c.isspace() for c in value):
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9._:\-]+", value))


# ---------------------------------------------------------------------------
# the live catalog
# ---------------------------------------------------------------------------

#: Fetched catalogs, keyed by the token they were fetched with. The catalog is
#: **key-gated** — a keyless fetch answers 401 — so the keyless entry is the
#: empty catalog's error rather than a shared list.
_CACHE: dict[str, tuple[list[Model], float]] = {}


def _price_of(entry: dict) -> tuple[float, float] | None:
    """``(prompt, completion)`` per token from a catalog row, or ``None``.

    Numes sends prices as strings. A row with no ``pricing`` block is *unpriced*
    — not free — so this returns ``None`` rather than ``(0, 0)``; conflating the
    two would bill an unknown model at zero.
    """
    pricing = entry.get("pricing")
    if not isinstance(pricing, dict):
        return None
    try:
        return (float(pricing.get("prompt") or 0.0),
                float(pricing.get("completion") or 0.0))
    except (TypeError, ValueError):
        return None


def _parse_models(payload: dict) -> list[Model]:
    """Every row in the catalog payload, in catalog order.

    A malformed payload yields an empty catalog rather than an exception: this
    runs inside a TUI command.
    """
    out: list[Model] = []
    data = payload.get("data")
    if not isinstance(data, list):
        return out
    for entry in data:
        if not isinstance(entry, dict):
            continue
        mid = str(entry.get("id") or "").strip()
        if not mid:
            continue
        created = entry.get("created")
        context = entry.get("context_length")
        out.append(Model(
            id=mid,
            owned_by=str(entry.get("owned_by") or ""),
            created=created if isinstance(created, int) else None,
            context=context if isinstance(context, int) and context > 0 else None,
            price=_price_of(entry),
        ))
    return out


def fetch_models(token: str = "", *, timeout: float = 20.0,
                 use_cache: bool = True) -> tuple[list[Model] | None, str]:
    """Fetch Numes' model catalog. Returns ``(models, error)``.

    A key is required — the route answers 401 without one — so the error for a
    missing or rejected key names the command that fixes it rather than
    reporting a bare status. ``models`` is ``None`` on failure and ``[]`` for a
    genuinely empty catalog; the caller can tell the two apart.

    A network failure is returned, never raised: the caller is a TUI command
    that must say "could not reach the endpoint" rather than take the session
    down.
    """
    token = (token or "").strip()
    if use_cache:
        hit = _CACHE.get(token)
        if hit and (time.monotonic() - hit[1]) < CACHE_TTL:
            return hit[0], ""

    headers = {"Accept": "application/json", "User-Agent": "lanthorn"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(MODELS_URL, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            # The "HTTP 401" prefix is load-bearing: `_switch_direct` keys its
            # refusal on it, so this wording is what makes a bad key stop the
            # switch instead of landing on a route that 401s on the first turn.
            return None, (f"HTTP {e.code} — key rejected; check it with "
                          "/numes-api-setup")
        return None, f"HTTP {e.code} from api.numes.ai"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return None, f"could not reach api.numes.ai: {e}"

    models = _parse_models(payload)
    _CACHE[token] = (models, time.monotonic())
    return models, ""


def chat_models(token: str = "", **kw) -> tuple[list[Model] | None, str]:
    """Only the entries that can answer a chat turn."""
    models, err = fetch_models(token, **kw)
    if models is None:
        return None, err
    return [m for m in models if m.chat], ""


def usable_free_models(token: str = "", **kw) -> tuple[list[Model] | None, str]:
    """The chat models, free ids first.

    Numes' catalog mixes priced and free ids, so unlike InferX the two filters
    do *not* coincide. Ordering rather than filtering is the honest choice: the
    free ids are what a first session should land on, but the priced ones are
    equally drivable and hiding them would make ``/numes-models`` lie about the
    catalog.
    """
    models, err = chat_models(token, **kw)
    if models is None:
        return None, err
    return sorted(models, key=lambda m: (not m.is_free, m.id)), ""


def model_ids(token: str = "", **kw) -> tuple[list[str] | None, str]:
    """Every chat model id, free ids first — what ``/model`` offers."""
    models, err = usable_free_models(token, **kw)
    if models is None:
        return None, err
    return [m.id for m in models], ""


def catalog_age() -> float | None:
    """Seconds since the newest cache entry was filled, or ``None`` if none was."""
    if not _CACHE:
        return None
    newest = max(entry[1] for entry in _CACHE.values())
    return time.monotonic() - newest


def cached_models() -> list[Model] | None:
    """The last-fetched catalog as :class:`Model` objects, or ``None``.

    ``/model`` runs on the UI thread and must not block on a fetch, so it reads
    whatever the last fetch left behind — and an entry past :data:`CACHE_TTL`
    reads as ``None``, which callers already handle as "no catalog", rather
    than a stale list being called live.
    """
    newest: tuple[list[Model], float] | None = None
    for entry in _CACHE.values():
        if newest is None or entry[1] > newest[1]:
            newest = entry
    if newest is None or (time.monotonic() - newest[1]) >= CACHE_TTL:
        return None
    return list(newest[0])


def cached_ids() -> list[str] | None:
    """The last-fetched chat model ids, without touching the network."""
    models = cached_models()
    return [m.id for m in models if m.chat] if models is not None else None


def clear_cache() -> None:
    """Drop every cached catalog. Called when the key changes."""
    _CACHE.clear()


def model_for(model: str, models: list[Model] | None) -> Model | None:
    """The catalog's entry for *model*, if the catalog knows it."""
    if not models:
        return None
    base = (model or "").strip()
    for m in models:
        if m.id == base:
            return m
    return None


def price_for(model: str, models: list[Model] | None) -> tuple[float, float] | None:
    """``(in, out)`` per **Mtok** for *model*, when the catalog knows it.

    The catalog's per-token prices scaled to the unit the harness bills in, so
    ``/model`` and ``/cost`` can read a Numes rate instead of a labelled
    estimate. ``None`` for an id the catalog does not know, or one it listed
    without a price block — the honest answer for a name nothing here can price.
    """
    found = model_for(model, models)
    if found is None or found.price is None:
        return None
    return (found.price[0] * 1_000_000, found.price[1] * 1_000_000)


def default_free_model() -> str:
    """The model to fall back to when the chosen one is gone from the catalog."""
    return DEFAULT_MODEL


# ---------------------------------------------------------------------------
# error shapes
# ---------------------------------------------------------------------------


def explain_error(status: int, body: str) -> str:
    """A sentence for a Numes failure, from the shape it came back in.

    Shapes measured against the live endpoint:

    * ``401`` with ``invalid credentials`` — the key is wrong, missing, or not
      the one this endpoint was issued for. The fix is ``/numes-api-setup``,
      not a retry.
    * ``402`` — the account has no credit for a *priced* model. The key is
      fine; switching to a ``:free`` id works immediately.
    * ``429`` — rate limited, or the free tier's capacity for that model is
      spent. Retry, or pick another id.
    """
    text = (body or "").strip()
    detail = ""
    try:
        payload = json.loads(text) if text else {}
    except ValueError:
        payload = {}
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or "")
        detail = detail or str(payload.get("detail") or payload.get("message") or "")
    lowered = (detail or text).lower()

    if status in (401, 403):
        return "key rejected — check it with /numes-api-setup"
    if status == 402:
        return ("no credit for this model (402) — the key is fine; pick a "
                ":free model with /numes-models")
    if status == 429:
        return "rate limited (429) — retry shortly, or try another model"
    if status == 404:
        return ("this model is not served by Numes — pick another with "
                "/numes-models")
    if status == 503:
        return "Numes is at capacity for this model (503) — retry shortly"
    if detail:
        return f"HTTP {status}: {detail[:200]}"
    if text and not payload:
        return f"HTTP {status}: {text[:200]}"
    return f"HTTP {status}"
