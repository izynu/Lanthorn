"""OpenCode bridge — a thin client for a local ``opencode serve`` HTTP API.

Why this exists
---------------
``opencode`` ships a daemon (``opencode serve``) that exposes its own model,
provider, session, agent and MCP registries over HTTP. That is a richer view of
the install than this harness can get by launching the CLI per turn, and it
costs nothing to read: the daemon is local, needs no account, and — unlike the
CLI path in :mod:`lanthorn.opencode` — has no free-tier IP ban to route around.

Measured on this box against ``opencode v2.3.2``, 2026-11-23:

* The daemon announces its credential on stdout as ``server password <TOKEN>``
  and requires it on every route. The scheme is **HTTP Basic**: username
  ``opencode``, password the token. Bearer is rejected with
  ``{"_tag":"UnauthorizedError"}`` and ``x-api-key`` is not honoured at all, so
  a Bearer-shaped client gets a 401 that looks like a bad token.
* Routes live under ``/api``. Bare ``/`` answers with the SPA's HTML, which is
  not JSON and therefore indistinguishable from an empty body to a JSON client —
  a base-URL typo reads as "the server has no data" rather than as a bug.
* ``/api/model``, ``/api/provider``, ``/api/session``, ``/api/agent`` and
  ``/api/mcp`` answer 200 and wrap their rows in ``{"data": [...]}``.
  ``/api/config`` answers a bare JSON list.

Two constraints shape the design. First, this is called from a Textual TUI on
the UI thread: **nothing public may raise**, and an unreachable daemon must read
as ``False`` or ``[]``, never as a traceback that takes the session down. Every
request therefore funnels through :meth:`OpenCodeBridge._get`, the one place
that builds the auth header, parses JSON and swallows failures.

Second, importing or constructing a bridge must do **no I/O**. The daemon may
not be running, and a module import should not touch the network or the
filesystem to find out. The token is resolved lazily on the first request, and
:class:`ServerProcess` only starts anything when :meth:`ServerProcess.start` is
called.

Nothing here logs the token.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "Endpoint",
    "OpenCodeBridge",
    "ServerProcess",
    "discover_token",
]

#: Where ``opencode serve`` listens unless told otherwise.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 4096

#: The API root. See the module docstring: bare ``/`` is the SPA, not the API.
API_PREFIX = "/api"

#: The Basic-auth username. Fixed by the daemon; only the password varies.
AUTH_USER = "opencode"

#: The environment variable a launcher may use to hand the token in.
PASSWORD_ENV = "OPENCODE_PASSWORD"

#: The daemon writes its runtime state here on some installs. Absent on this
#: box, which is why it is one source among several rather than the only one.
SERVER_STATE = Path.home() / ".local" / "share" / "opencode" / "server.json"

#: The per-user install path, checked when ``opencode`` is not on ``$PATH``.
OPENCODE_BIN = Path.home() / ".opencode" / "bin" / "opencode"

#: The startup line that carries the token.
_PASSWORD_RE = re.compile(r"server password\s+(\S+)", re.IGNORECASE)

#: How long startup may take before it is treated as failed.
STARTUP_TIMEOUT = 15.0

#: The health check is on the UI thread, so it gets a shorter leash than a fetch.
HEALTH_TIMEOUT = 2.0


@dataclass(frozen=True)
class Endpoint:
    """Where the daemon listens, and the two strings derived from that.

    A tiny frozen value object rather than a dict: the host/port pair is passed
    around by both :class:`OpenCodeBridge` and :class:`ServerProcess`, and the
    auth header construction is the one piece of protocol they must agree on.
    """

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def url(self, path: str) -> str:
        """The absolute URL for *path*, tolerating a missing leading slash."""
        if not path.startswith("/"):
            path = "/" + path
        return self.base_url + path

    @staticmethod
    def auth_header(token: str) -> dict[str, str]:
        """The header the daemon actually accepts: Basic, user ``opencode``."""
        raw = f"{AUTH_USER}:{token}".encode("utf-8")
        return {"Authorization": "Basic " + base64.b64encode(raw).decode("ascii")}


def _decode(raw: bytes | str | None) -> object | None:
    """Parse a response body as JSON, or ``None`` when it is not JSON.

    A non-JSON body (the SPA's HTML, a proxy's error page, an empty read) is the
    honest "no body" answer. Returning the raw text instead would push a type
    check onto every caller for no gain.
    """
    if raw is None:
        return None
    try:
        text = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else raw
        return json.loads(text)
    except ValueError:
        return None


def discover_token() -> str | None:
    """Find the password of a running daemon, or ``None``.

    Sources are checked in the order that costs least: the environment first
    (set by whatever launcher started the TUI), then the daemon's own state
    file. Every read is guarded — a missing, unreadable or malformed file is the
    same answer as "no token", never an exception.
    """
    value = (os.environ.get(PASSWORD_ENV) or "").strip()
    if value:
        return value

    payload: object = None
    try:
        if SERVER_STATE.is_file():
            payload = json.loads(SERVER_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    if isinstance(payload, dict):
        token = payload.get("password")
        if isinstance(token, str) and token.strip():
            return token.strip()
    return None


class OpenCodeBridge:
    """Read-only view of a local ``opencode serve`` daemon.

    Constructing one touches nothing. The token is resolved on the first
    request, so a bridge can be created at startup and only pay for discovery
    if something actually asks it a question.
    """

    def __init__(self, port: int = DEFAULT_PORT, token: str | None = None,
                 host: str = DEFAULT_HOST) -> None:
        self.endpoint = Endpoint(host=host, port=port)
        self._token = token
        self._token_resolved = token is not None

    @property
    def token(self) -> str | None:
        """The daemon password, resolved once and memoised."""
        if not self._token_resolved:
            self._token = discover_token()
            self._token_resolved = True
        return self._token

    def _get(self, path: str, timeout: float = 5.0) -> tuple[int, object | None]:
        """One GET, with Basic auth. Returns ``(status, parsed_body)``.

        Never raises. A status of ``0`` means nothing answered — connection
        refused, DNS failure, timeout — which is deliberately distinct from an
        HTTP status the daemon or a fronting proxy sent back.

        Error responses are still parsed: a 401 carries a JSON body explaining
        itself, and callers that only inspect the status are no worse off.
        """
        headers = {"Accept": "application/json", "User-Agent": "lanthorn-ocbridge"}
        token = self.token
        if token:
            headers.update(self.endpoint.auth_header(token))
        try:
            request = urllib.request.Request(self.endpoint.url(path), headers=headers)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return int(response.status), _decode(response.read())
        except urllib.error.HTTPError as exc:
            # HTTPError is a URLError; it must be caught first or the body and
            # the real status would be lost to the generic handler below.
            try:
                body = _decode(exc.read())
            except OSError:
                body = None
            return int(exc.code), body
        except (urllib.error.URLError, OSError, ValueError):
            return 0, None
        except Exception:  # noqa: BLE001 — a TUI must not take a traceback from I/O
            return 0, None

    def available(self) -> bool:
        """Whether the daemon answers ``/api/config`` with a 200.

        One GET on a deliberately short timeout, because callers use this to
        decide whether to show a live view at all.
        """
        status, _ = self._get(f"{API_PREFIX}/config", timeout=HEALTH_TIMEOUT)
        return status == 200

    def _rows(self, name: str, timeout: float = 5.0) -> list[dict]:
        """The ``data`` rows from ``/api/<name>``; ``[]`` on any failure.

        Rows are filtered to dicts so the declared return type holds even if a
        future daemon version puts a scalar where an object belongs.
        """
        status, body = self._get(f"{API_PREFIX}/{name}", timeout=timeout)
        if status != 200:
            return []
        rows = body.get("data") if isinstance(body, dict) else body
        if not isinstance(rows, list):
            return []
        return [row for row in rows if isinstance(row, dict)]

    def models(self) -> list[dict]:
        """The model catalog from ``/api/model``."""
        return self._rows("model")

    def providers(self) -> list[dict]:
        """Configured providers from ``/api/provider``."""
        return self._rows("provider")

    def sessions(self) -> list[dict]:
        """Stored sessions from ``/api/session``."""
        return self._rows("session")

    def agents(self) -> list[dict]:
        """Registered agents from ``/api/agent``."""
        return self._rows("agent")

    def mcp_servers(self) -> list[dict]:
        """Configured MCP servers from ``/api/mcp``; empty when there are none."""
        return self._rows("mcp")


class ServerProcess:
    """Optional auto-start helper for ``opencode serve``.

    Only ever manages a process *it* started: :meth:`stop` is a no-op when the
    daemon was already running before this object existed. That matters because
    the normal case is a server someone else launched, and killing it from a
    TUI would be a surprise.
    """

    def __init__(self, port: int = DEFAULT_PORT, host: str = DEFAULT_HOST, *,
                 binary: str | None = None,
                 startup_timeout: float = STARTUP_TIMEOUT) -> None:
        self.endpoint = Endpoint(host=host, port=port)
        self._binary = binary
        self._startup_timeout = startup_timeout
        self._proc: subprocess.Popen | None = None
        #: The password this helper read from the child's stdout, if any.
        self.token: str | None = None
        #: A bounded tail of the child's startup output, for diagnostics.
        self.output: list[str] = []

    def binary_path(self) -> str | None:
        """The ``opencode`` executable, or ``None`` when it is not installed."""
        if self._binary:
            if Path(self._binary).is_file() and os.access(self._binary, os.X_OK):
                return self._binary
            return shutil.which(self._binary)
        found = shutil.which("opencode")
        if found:
            return found
        # The official installer drops the binary here without editing $PATH.
        if OPENCODE_BIN.is_file() and os.access(OPENCODE_BIN, os.X_OK):
            return str(OPENCODE_BIN)
        return None

    def command_available(self) -> bool:
        """Whether an ``opencode`` binary can be found at all."""
        return self.binary_path() is not None

    @property
    def running(self) -> bool:
        """Whether this object owns a live child process."""
        return self._proc is not None and self._proc.poll() is None

    def start(self) -> bool:
        """Launch the daemon and wait for its token. Returns success.

        ``start_new_session=True`` is load-bearing: the daemon otherwise dies
        with the shell (or TUI) that spawned it, which looks like a server that
        vanished mid-session. stdout is piped because the token exists nowhere
        else at startup.
        """
        if self.running:
            return self.token is not None

        executable = self.binary_path()
        if executable is None:
            return False

        try:
            proc = subprocess.Popen(
                [executable, "serve", "--port", str(self.endpoint.port),
                 "--hostname", self.endpoint.host],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
        except OSError:
            return False

        self._proc = proc
        self.token = self._await_password(proc)
        if self.token is None:
            # We own a child that never became usable — do not leave it behind.
            self.stop()
            return False
        return True

    def _await_password(self, proc: subprocess.Popen) -> str | None:
        """Read the child's stdout until the token line lands or time runs out.

        A reader thread feeds a queue because the standard library offers no
        timeout on ``readline`` and blocking the UI thread on a pipe would hang
        the TUI. After the token is found the pump keeps draining (and
        discarding) output: if it stopped, a chatty daemon would eventually
        block on a full pipe.
        """
        lines: queue.Queue[str | None] = queue.Queue()
        drained = threading.Event()

        def pump() -> None:
            stream = proc.stdout
            if stream is None:
                lines.put(None)
                return
            try:
                for line in stream:
                    if not drained.is_set():
                        lines.put(line)
            except (OSError, ValueError):
                pass
            lines.put(None)

        threading.Thread(target=pump, name="ocbridge-stdout", daemon=True).start()
        deadline = time.monotonic() + self._startup_timeout

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                line = lines.get(timeout=remaining)
            except queue.Empty:
                return None
            if line is None:
                # The child exited, or its stdout closed, without a token.
                return None
            text = line.strip()
            if text:
                self.output.append(text[:500])
                if len(self.output) > 50:
                    del self.output[: len(self.output) - 50]
                match = _PASSWORD_RE.search(text)
                if match:
                    drained.set()
                    return match.group(1)

    def stop(self) -> None:
        """Terminate the child this object started, if it is still alive."""
        proc, self._proc = self._proc, None
        self.token = None
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        try:
            if proc.stdout is not None:
                proc.stdout.close()
        except (OSError, ValueError):
            pass
