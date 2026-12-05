#!/usr/bin/env python3
"""Tests for the zynu-claude translation proxy engine.

Run directly:

    python3 tests/test-proxy-engine.py

Two layers. Unit tests import the engine and check the translation tables and
each provider profile. Integration tests start a fake upstream that can be told
to answer 429s, reject optional fields, or stream, then drive the real proxy
over loopback the way Claude Code does.
"""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.machinery import SourceFileLoader

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ENGINE = os.path.join(REPO, "scripts", "zynu-claude-proxy")

loader = SourceFileLoader("zl_engine", ENGINE)
spec = importlib.util.spec_from_loader("zl_engine", loader)
engine = importlib.util.module_from_spec(spec)
loader.exec_module(engine)


def anthropic_body(stream=False, model="claude-sonnet-4-5", **over):
    body = {
        "model": model,
        "max_tokens": 4096,
        "system": [{"type": "text", "text": "You are a test."}],
        "messages": [
            {"role": "user", "content": "read a.txt"},
            {"role": "assistant", "content": [
                {"type": "text", "text": "Reading it."},
                {"type": "tool_use", "id": "call_0", "name": "read_file",
                 "input": {"path": "a.txt"}},
            ]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "call_0",
                 "content": "hello"}]},
        ],
        "tools": [{"name": "read_file", "description": "read",
                   "input_schema": {"type": "object", "properties": {}}}],
        "stream": stream,
    }
    body.update(over)
    return body


# ---------------------------------------------------------------------------
# unit — translation
# ---------------------------------------------------------------------------

class TestTranslation(unittest.TestCase):
    def test_tool_roundtrip(self):
        payload = engine.build_payload(anthropic_body(), "m/x", profile=engine.PROFILES["numes"])
        roles = [m["role"] for m in payload["messages"]]
        self.assertEqual(roles, ["system", "user", "assistant", "tool"])
        self.assertEqual(payload["messages"][2]["tool_calls"][0]["function"]["name"],
                         "read_file")

    def test_tier_name_maps_to_session_model(self):
        payload = engine.build_payload(anthropic_body(model="claude-sonnet-4-5"),
                                       "provider/real-id", profile=engine.PROFILES["numes"])
        # A tier name has no "/", so it is replaced by the session model.
        self.assertEqual(payload["model"], "provider/real-id")

    def test_real_id_is_honoured(self):
        payload = engine.build_payload(anthropic_body(model="vendor/model-1"),
                                       "provider/real-id", profile=engine.PROFILES["numes"])
        self.assertEqual(payload["model"], "vendor/model-1")


# ---------------------------------------------------------------------------
# unit — profiles
# ---------------------------------------------------------------------------

class TestProfiles(unittest.TestCase):
    def test_every_provider_has_a_profile(self):
        for name in ("numes", "nvidia", "groq", "logfare", "coarena",
                     "tokenharbor", "openrouter", "kenari", "crowllm"):
            self.assertIn(name, engine.PROFILES)

    def test_groq_drops_top_k(self):
        body = anthropic_body(top_k=5)
        payload = engine.build_payload(body, "x", profile=engine.PROFILES["groq"])
        self.assertNotIn("top_k", payload)

    def test_groq_caps_max_tokens(self):
        payload = engine.build_payload(anthropic_body(max_tokens=999999),
                                       "x", profile=engine.PROFILES["groq"])
        self.assertLessEqual(payload["max_tokens"], 32768)

    def test_nvidia_no_parallel_flag(self):
        body = anthropic_body(tool_choice={"type": "auto",
                                           "disable_parallel_tool_use": True})
        payload = engine.build_payload(body, "x", profile=engine.PROFILES["nvidia"])
        self.assertNotIn("parallel_tool_calls", payload)

    def test_native_profiles_are_passthrough(self):
        for name in ("logfare", "coarena", "tokenharbor", "openrouter",
                     "kenari", "crowllm"):
            self.assertTrue(engine.PROFILES[name]["passthrough"], name)

    def test_openai_profiles_are_not_passthrough(self):
        for name in ("numes", "nvidia", "groq"):
            self.assertFalse(engine.PROFILES[name]["passthrough"], name)

    def test_retry_after_seconds(self):
        self.assertEqual(engine.retry_after_seconds({"Retry-After": "7"}), 7.0)
        self.assertIsNone(engine.retry_after_seconds({}))
        # An HTTP-date in the past is zero, not negative.
        self.assertEqual(
            engine.retry_after_seconds(
                {"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}), 0.0)


# ---------------------------------------------------------------------------
# integration — a fake upstream the proxy talks to
# ---------------------------------------------------------------------------

class FakeUpstream(BaseHTTPRequestHandler):
    """Configurable upstream. Class attrs are set by the test."""
    plan = []          # statuses to return, in order, then 200
    reject_fields = () # if the JSON body contains any, answer 400
    seen = []          # captured requests

    def log_message(self, *a):
        pass

    def _send_json(self, status, obj, extra=None):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        FakeUpstream.seen.append((self.path, raw, dict(self.headers)))
        if FakeUpstream.plan:
            status, extra = FakeUpstream.plan.pop(0)
        else:
            status, extra = 200, {}
        if status == 429:
            self._send_json(429, {"error": {"message": "slow down"}}, extra)
            return
        if status >= 500:
            self._send_json(status, {"error": {"message": "boom"}}, extra)
            return
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = {}
        for field in FakeUpstream.reject_fields:
            if field in body:
                self._send_json(400, {"error": {"message": "unexpected field %s" % field}})
                return
        # Native (Anthropic) vs OpenAI reply is decided by the path.
        if self.path.endswith("/v1/messages"):
            if body.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for frame in (
                    b'event: message_start\ndata: {"type":"message_start"}\n\n',
                    b'event: content_block_delta\ndata: {"type":"content_block_delta"}\n\n',
                    b'event: message_stop\ndata: {"type":"message_stop"}\n\n'):
                    self.wfile.write(frame)
                return
            self._send_json(200, {"type": "message", "role": "assistant",
                                  "content": [{"type": "text", "text": "native ok"}]})
            return
        self._send_json(200, {
            "id": "chatcmpl-1", "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant",
                                                 "content": "ok"},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2}})

    def do_GET(self):
        self._send_json(200, {"data": [{"id": "vendor/model-1"}]})


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ProxyHarness:
    def __init__(self, provider, upstream_port):
        self.provider = provider
        self.port_file = tempfile.mktemp()
        with open(self.port_file, "w") as f:
            f.write("")
        self.proc = subprocess.Popen(
            [sys.executable, ENGINE, "--provider", provider, "--port", "0",
             "--port-file", self.port_file,
             "--upstream", "http://127.0.0.1:%d" % upstream_port,
             "--model", "vendor/model-1"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = time.time() + 10
        while time.time() < deadline:
            if os.path.getsize(self.port_file):
                break
            if self.proc.poll() is not None:
                raise RuntimeError("proxy exited: %s" %
                                   self.proc.stderr.read().decode())
            time.sleep(0.05)
        with open(self.port_file) as f:
            self.port = int(f.read().strip())

    def post(self, body, path="/v1/messages", timeout=30):
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (self.port, path),
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer sk-test"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        try:
            os.unlink(self.port_file)
        except OSError:
            pass


class TestIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeUpstream)
        cls.thread = threading.Thread(target=cls.upstream.serve_forever, daemon=True)
        cls.thread.start()
        cls.upstream_port = cls.upstream.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.upstream.shutdown()
        cls.upstream.server_close()

    def setUp(self):
        FakeUpstream.plan = []
        FakeUpstream.reject_fields = ()
        FakeUpstream.seen = []

    def test_translation_round_trip(self):
        h = ProxyHarness("numes", self.upstream_port)
        try:
            status, raw = h.post(anthropic_body())
            self.assertEqual(status, 200)
            out = json.loads(raw)
            self.assertEqual(out["content"][0]["text"], "ok")
        finally:
            h.stop()

    def test_429_is_absorbed(self):
        FakeUpstream.plan = [(429, {}), (429, {}), (200, {})]
        h = ProxyHarness("numes", self.upstream_port)
        try:
            status, raw = h.post(anthropic_body(), timeout=60)
            self.assertEqual(status, 200, raw[:200])
            self.assertEqual(len(FakeUpstream.seen), 3)
        finally:
            h.stop()

    def test_retry_after_is_honoured(self):
        FakeUpstream.plan = [(429, {"Retry-After": "1"}), (200, {})]
        h = ProxyHarness("numes", self.upstream_port)
        try:
            t0 = time.monotonic()
            status, raw = h.post(anthropic_body(), timeout=60)
            elapsed = time.monotonic() - t0
            self.assertEqual(status, 200)
            self.assertGreaterEqual(elapsed, 0.9)
        finally:
            h.stop()

    def test_server_error_is_retried(self):
        FakeUpstream.plan = [(503, {}), (200, {})]
        h = ProxyHarness("numes", self.upstream_port)
        try:
            status, raw = h.post(anthropic_body(), timeout=60)
            self.assertEqual(status, 200)
        finally:
            h.stop()

    def test_dropped_fields_never_reach_upstream(self):
        # Groq profile drops top_k; a fake upstream that rejects top_k must
        # still see a clean 200.
        FakeUpstream.reject_fields = ("top_k",)
        h = ProxyHarness("groq", self.upstream_port)
        try:
            status, raw = h.post(anthropic_body(top_k=7), timeout=60)
            self.assertEqual(status, 200, raw[:200])
        finally:
            h.stop()

    def test_passthrough_streams_native_sse(self):
        h = ProxyHarness("logfare", self.upstream_port)
        try:
            status, raw = h.post(anthropic_body(stream=True), timeout=60)
            self.assertEqual(status, 200)
            self.assertIn(b"message_stop", raw)
            # Native path, so the upstream must have been called on /v1/messages.
            self.assertTrue(FakeUpstream.seen[-1][0].endswith("/v1/messages"))
        finally:
            h.stop()

    def test_passthrough_absorbs_429(self):
        FakeUpstream.plan = [(429, {}), (200, {})]
        h = ProxyHarness("logfare", self.upstream_port)
        try:
            status, raw = h.post(anthropic_body(), timeout=60)
            self.assertEqual(status, 200, raw[:200])
            self.assertEqual(len(FakeUpstream.seen), 2)
        finally:
            h.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
