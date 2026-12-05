# OpenCode Bridge — verified API contract

Measured against `opencode serve` on this machine, 2026-11-23. Every line below was
executed, not read from docs. Anything marked ✗ is a path or scheme that does **not**
work, recorded so it is not tried again.

Referenced from the `lanthorn/ocbridge.py` module docstring.

## Starting the server

```
opencode serve --port 4096 --hostname 127.0.0.1
```

First lines on stdout:

```
server listening on http://127.0.0.1:4096
server password <43-char token, per-process>
```

The password is per-process, random, 43 chars, and must be parsed from that line.
The process dies with its parent shell, so it needs `nohup … &` or
`Popen(..., start_new_session=True)`.

## Authentication — Basic, and only Basic

| Scheme | Result |
|---|---|
| `Authorization: Basic base64("opencode:" + password)` | **200** ✓ |
| `Authorization: Bearer <password>` | 401 `{"_tag":"UnauthorizedError"}` ✗ |
| `x-opencode-password: <password>` | 401 ✗ |
| `x-api-key: <password>` | 401 ✗ |

## The API base is `/api`

Bare `/`, `/config`, `/session` and `/v2/*` all return the web app's HTML. Only
`/api/*` is the JSON API.

| Endpoint | Status | Shape |
|---|---|---|
| `GET /api/config` | 200 | `[{"type":"directory","path":"/root/.config/opencode"}]` |
| `GET /api/session` | 200 | `{"data":[{"id":"ses_…","projectID":…,"cost":0,"tokens":{…}}]}` |
| `POST /api/session` | 200 | body `{"title":"…"}` → `{"data":{"id":"ses_…",…}}` |
| `GET /api/session/<id>/message` | 200 | `{"data":[…]}` — see below |
| `POST /api/session/<id>/prompt` | 200 | **`{"text": "…", "model": {"providerID":"…","modelID":"…"}}`** |
| `GET /api/provider` | 200 | `{"location":{…},"data":[{"id":…,"name":…}]}` |
| `GET /api/model` | 200 | `{"location":{…},"data":[{"id":…,"modelID":…,"providerID":…}]}` |
| `GET /api/agent` | 200 | `{"location":{…},"data":[{"id":"build","name":"Build"}]}` |
| `GET /api/mcp` | 200 | `{"location":{…},"data":[]}` |
| `GET /api/app` | **404** ✗ | |
| `GET /api/tool` | **404** ✗ | |
| `POST /api/session/<id>/message` | 404 ✗ | |
| `POST /api/session/<id>/chat` | 404 ✗ | |

### The prompt body — the shape that actually works

A `parts: [{type:"text",...}]` body is rejected:

```
{"_tag":"InvalidRequestError","message":"Missing key\n  at [\"text\"]","kind":"Payload"}
```

`text` is a **top-level string**. The accepted body:

```json
{"text": "Say OK", "model": {"providerID": "opencode", "modelID": "tidepool-alpha-free"}}
```

Response:

```json
{"data":{"id":"msg_…","sessionID":"ses_…","type":"user",
         "payload":{"text":"Say OK"},"delivery":"steer"}}
```

### Message history shape

`GET /api/session/<id>/message` returns entries of several types. A completed turn is
three of them, in this order:

```jsonc
// user
{"id":"msg_…","type":"user","text":"Say OK","time":{"created":…}}

// assistant
{"id":"msg_…","type":"assistant","agent":"build",
 "model":{"id":"tidepool-alpha-free","providerID":"opencode"},
 "content":[{"type":"reasoning","text":"…"}, {"type":"text","text":"OK"}],
 "time":{"created":…,"firstToken":…,"streamed":…,"completed":…}}

// idle — the turn is over
{"id":"msg_…","type":"idle","outcome":"succeeded","time":{"created":…}}
```

**Completion is signalled by a `type:"idle"` message, not by the POST returning.**

## What is actually configured here

Measured on this machine with the keys that exist:

```
total models: 30
  nvidia:   20
  opencode: 10
free (modelID contains "free"): 9
```

The brief's "75+ providers" is what OpenCode *can* reach given credentials, not what is
present. Two providers are configured (`opencode`, `nvidia`). A UI that claims 75 will
be wrong on this box; it should report what `/api/model` returns.

## Model ids seen

`tidepool-alpha-free`, `hy4-flash-free`, `iceman-free`, `flint-40b-free`,
`minimaxai/minimax-m3.1-flash`, … — 30 total. `providerID` is `opencode` or `nvidia`.
