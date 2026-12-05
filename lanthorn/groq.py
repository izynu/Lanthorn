"""Groq — the fast Llama host, reached directly.

Groq (``api.groq.com/openai/v1``) serves the **OpenAI** Chat Completions API, so
it goes through :mod:`lanthorn.openai_compat` like Numes: no LiteLLM hop and no
local port to start, but the request body is translated rather than passed
through. zynu-claude routes Groq the same way — it is the one provider in that
wrapper's menu that is deliberately *not* native Anthropic.

Why a module rather than only a registry entry: the credential has to be
resolvable from three places in a fixed order, written back to a mode-600
profile, and probed before a switch lands. That logic is per-host, which is why
Numes and Coarena each have one of these too.

Resolution order, first hit wins:

  1. ``ANTHROPIC_AUTH_TOKEN`` / ``ANTHROPIC_API_KEY`` when
     ``ANTHROPIC_BASE_URL`` points at Groq — i.e. a sourced profile.
  2. ``GROQ_API_KEY`` in the environment — the name Groq's own docs export.
  3. Lanthorn's own profile, written by ``/groq-api-setup``.

The token is never handed to a caller that might print it: the origin (a path or
"environment") travels alongside it and is what callers show.
"""

from __future__ import annotations

import os
from pathlib import Path

from .providers import LANTHORN_HOME

#: The API root. Groq serves ``/api`` and the OpenAI-shaped routes hang off
#: it; ``/api/v1`` is what every client here expects to append to.
API_BASE_URL = "https://api.groq.com/openai/v1"

#: The bare host, for the "is this a Groq session?" test.
HOST = "api.groq.com"

#: Where the key is stored, in the same ``source`` format every other profile
#: uses so a shell can source it as well as the harness reading it.
PROFILE = LANTHORN_HOME / "groq" / "source"

#: A model to start on when the catalog cannot be read. Groq publishes a
#: paid catalog; this is the id its gateway documents for examples, so a session
#: started offline still has something legal to send.
DEFAULT_MODEL = "llama-3.3-70b-versatile"


def is_groq(base_url: str | None) -> bool:
    """Whether *base_url* points at Groq."""
    return bool(base_url) and HOST in str(base_url)


def _read_exports(path: Path) -> dict[str, str]:
    """Parse a ``source``-style file into ``{NAME: value}``.

    Deliberately not ``os.environ``-mutating and not executing the file: this
    reads a credential, and sourcing an arbitrary shell file to get one would
    run whatever else it contains.
    """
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
    """The Groq key, however the operator supplied it.

    Returns ``(token, model, origin)`` or ``None``. ``origin`` is a path or
    ``"environment"`` — never the token.
    """
    if is_groq(os.environ.get("ANTHROPIC_BASE_URL")):
        token = (os.environ.get("ANTHROPIC_AUTH_TOKEN")
                 or os.environ.get("ANTHROPIC_API_KEY") or "")
        if token:
            return token, os.environ.get("ANTHROPIC_MODEL", ""), "environment"

    env_token = (os.environ.get("GROQ_API_KEY") or "").strip()
    if env_token:
        return env_token, "", "environment (GROQ_API_KEY)"

    exports = _read_exports(PROFILE)
    token = exports.get("ANTHROPIC_AUTH_TOKEN") or exports.get("ANTHROPIC_API_KEY")
    if token:
        return token, exports.get("ANTHROPIC_MODEL", ""), str(PROFILE)

    return None


def save_key(token: str, model: str = "") -> Path:
    """Write the key to Lanthorn's Groq profile, mode 600.

    Created with 0600 from the outset rather than written then chmoded, so
    there is never a window in which the key sits in a world-readable file.
    """
    token = (token or "").strip()
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(PROFILE.parent, 0o700)
    except OSError:
        pass
    body = (
        "# Lanthorn — Groq profile (written by /groq-api-setup)\n"
        "# Treat this file as a credential. Never commit it.\n"
        f'export ANTHROPIC_BASE_URL="{API_BASE_URL}"\n'
        f'export ANTHROPIC_AUTH_TOKEN="{token}"\n'
        f'export ANTHROPIC_MODEL="{model or DEFAULT_MODEL}"\n'
        'export ANTHROPIC_API_KEY=""\n'
    )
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


def clear_key() -> bool:
    """Remove the stored profile. Returns whether anything was removed."""
    try:
        PROFILE.unlink()
        return True
    except OSError:
        return False
