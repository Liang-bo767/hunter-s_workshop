# MCP notes

Concepts and Q&A collected while building Study Buddy. For commands, see [README.md](README.md).

## Files in `00-raw-protocol/`

| File | What it is |
|---|---|
| `raw_server.py` | The hand-written MCP server (standard library only). Reads JSON-RPC lines from stdin, writes responses to stdout. Has the `add_note` tool and supports both the legacy and the modern handshake. |
| `modern_session.jsonl` | A pre-written client session in the 2026-07-28 style: `server/discover`, then requests that each carry `_meta`. Line 5 calls a tool that doesn't exist, to test the error path. |
| `legacy_session.jsonl` | The same idea in the 2025-11-25 style: `initialize` → `notifications/initialized` → normal calls. |
| `notes.json` | The MVP "database". Created by running the sessions, so it holds test data. |

## Replaying a session: `Get-Content file | python raw_server.py`

- `Get-Content` reads the file and outputs it line by line. `|` connects that output to the server's **stdin**. The `.jsonl` file plays the part of the MCP client.
- A real client does the same thing: it launches the server as a subprocess and writes JSON lines to its stdin.
- PowerShell has no `<` input redirection. That's why we pipe instead of `python raw_server.py < file` (bash).
- Gotcha: piping from PowerShell can add a UTF-8 BOM in front of the first line. Handle it with `sys.stdin.reconfigure(encoding="utf-8-sig")`.

## JSON-RPC 2.0 rules (the session files follow all of them)

- Every message has `"jsonrpc": "2.0"` and a string `method` (requests and notifications).
- **Request** = has an `id` and gets exactly one response with the same `id`. **Notification** = no `id`, never answered (e.g. `notifications/initialized`).
- `id` is a string or number, unique within the session. `params` is optional and must be an object or an array if present.
- MCP stdio framing: **one message per line**, no embedded newlines. JSON-RPC batches (arrays) aren't used.
- `_meta` is MCP's own convention inside `params`. JSON-RPC itself doesn't care about it.

## Why `initialize` / `server/discover` exist

Both come from the spec, not from our design. Before calling any tool, a client needs to know:
1. **Which protocol version** do we both speak?
2. **Which capabilities** (feature groups) does the server have? `{"tools": {}}` means "only tools", so the client won't call `resources/list`.
3. **Who are you?** That's `serverInfo` (name, version).

| | `initialize` (legacy, ≤ 2025-11-25) | `server/discover` (modern, 2026-07-28) |
|---|---|---|
| Style | Stateful handshake, once per connection | Stateless, optional lookup |
| Version | Negotiated once: the server echoes the client's version or offers one it supports | Sent on every request in `_meta` |
| Ends with | Client sends `notifications/initialized` | Nothing, any request can go anywhere |
| Why it changed | The server must remember the session, which breaks behind an HTTP load balancer | No server memory needed |

Servers support both because real clients (Inspector, at least through v2.16) still send `initialize`. The SDK handles both for you.

## Tools vs. resources vs. prompts

The three server primitives differ in **who decides when they're used**.

| | Tool | Resource | Prompt |
|---|---|---|---|
| Controlled by | The **model** (calls it on its own) | The **app/user** (attaches it as context) | The **user** (picks it, e.g. a slash command) |
| Think of it as | A function call with side effects | A read-only GET at a URI | A saved message template |
| Methods | `tools/list`, `tools/call` | `resources/list`, `resources/templates/list`, `resources/read` | `prompts/list`, `prompts/get` |
| Arguments | JSON Schema (`inputSchema`) | Placeholders in the URI (`notes://{note_id}`) | Flat named strings, no schema |
| Errors | `isError: true` result (model reads it) | JSON-RPC error | JSON-RPC error |
| In Claude Code | Called by the model | `@` mention | `/mcp__<server>__<prompt>` |

- **Why resources aren't just tools:** they let the *user* put data in front of the model without the model having to ask for it, and the client can show, cache or subscribe to them because each has a stable URI.
- **Resource vs. resource template:** `notes://index` is one fixed resource. `notes://{note_id}` describes a whole family of them, so it's listed separately (`resources/templates/list` with a `uriTemplate`) and can't be enumerated.
- **A prompt doesn't call the model.** The server only returns messages; the client puts them into the conversation. A prompt can tell the model to use tools (`summarize_topic`) or embed a resource directly (`make_flashcards`).

### What makes a good resource?

A resource isn't necessarily *stored* on the server. It's a window onto data that lives elsewhere (files, DB, API): the server gives it a URI and returns its contents on `resources/read`.

- **Good:** documents/files (`notes://42`), schemas (`db://schema/users`), specific records (`github://issues/123`), indexes (`notes://index`), config/reference docs, current state or logs.
- **Traits:** read-only with no side effects · stable identity · sized to attach whole · something a *user* would pick from a list.
- **Make it a tool instead:** free-form search/filter (`search_notes(query)`), anything with side effects, and data the model must fetch on its own. In most clients the model can't read resources by itself, so offer a tool too if the model needs that data mid-task. That's why Study Buddy has both `search_notes` and `notes://{id}`.
- **Don't expose:** secrets (`.env`, tokens), data beyond what the user may see (check access at read time), or huge unbounded lists (use index + template, or paginate).
- **Rule of thumb:** would it make sense as a GET with a stable URL? → resource. A POST, or needs a search box? → tool.

### Why would a server provide prompts?

Optional, and many servers skip them. Worth it when **the author knows a good way to use the server that the user wouldn't come up with on their own**.

- **Expert workflows, packaged:** e.g. `/review_pr` = fetch diff → read linked issue → check CI → comment.
- **User decides, not the model:** an explicit command gives predictable behavior for repeated tasks; tools rely on the model guessing when to call them.
- **Fresh data built in:** the prompt runs on the server when invoked, so it can embed current data (`make_flashcards` embeds the note).
- **Easy to find, takes arguments:** they show up as slash commands with named arguments, so they show what the server is *for*.
- **Works in any client:** written once on the server, the same in every MCP client.
- **Skip when:** the tools are self-explanatory, there's no repeated workflow, or the target client handles prompts poorly (tools are the best-supported feature).

| | Who writes it | Who triggers it |
|---|---|---|
| Typing a request yourself | You | You, each time |
| Your own saved command / skill | You | You |
| **MCP prompt** | **Server author** | **You** |
| Tool | Server author | The model |

→ An MCP prompt is **a slash command that ships with the server**. Tools give the model abilities; prompts show the user good ways to use them.

**Prompts are public, not internal.** The server never runs them itself; anyone connecting the server sees them in their client's menu. The model can't see or trigger them; only the user can.

```
1. Client → server  prompts/list              → client shows them as slash commands
2. User picks /make_flashcards note_id=3
3. Client → server  prompts/get {name, args}  → server builds the messages (reads + embeds note 3)
4. Client puts the messages into the chat → model answers (may call tools)
```

Docs: [Resources](https://py.sdk.modelcontextprotocol.io/servers/resources/) · [Prompts](https://py.sdk.modelcontextprotocol.io/servers/prompts/) · [Spec: server features](https://modelcontextprotocol.io/specification/latest/server)

## Client features: elicitation, sampling, roots

**In plain words:** both mean the server asks the client side for help while a tool is running. The difference is *who* it asks.

- **Elicitation** ("elicit" = draw out an answer) = the server asks the **human** through a small form. Use it for confirmations before destructive actions, missing info, or input that must come from the user (a quiz answer). Without it, the server could only ask the model, which might guess or answer for you.
- **Sampling** (= generating text from an LLM) = the server asks the **client's LLM** to write something. The server has no AI of its own, so it borrows the user's model: no API key, no cost, no model choice on the server. It's deprecated, and it was a bit odd anyway: the calling model could usually do the work itself (that's why `quiz_me` hands grading back in its result).

The server can't do either alone: it has no screen to ask you on and no model to think with. The client has both, hence "client features". In `client.py`, `on_elicit` stands in for the human and `on_sample` for the LLM.

The server sometimes needs something **only the client side has**:

| Feature | The server wants… | Study Buddy | Status (2026-07-28) |
|---|---|---|---|
| Elicitation | …the **user** to answer a question (form) | `delete_note` confirm, `quiz_me` | Current |
| Sampling | …a reply from the **client's LLM** (no API key needed) | `suggest_tags` | Deprecated: call your LLM provider's API instead |
| Roots | …the **folders** the client allows | skipped | Deprecated: take paths as normal arguments |

### Old vs. new wire flow

**Legacy (≤ 2025-11-25): the server pushes a request back to the client in the middle of a call.**
```
client → tools/call delete_note
         server → client  elicitation/create {message, requestedSchema}   ← server-initiated request
         client → server  {action: "accept", content: {ok: true}}
client ← result "Deleted note 1."
```
This needs a live two-way session, which breaks stateless servers behind load balancers.

**2026-07-28: the server answers "input required", and the client calls again.**
```
client → tools/call delete_note
client ← InputRequiredResult {input_requests: {...question...}, request_state: <opaque>}
         (client asks the user)
client → tools/call delete_note + input_responses + request_state      ← same tool, second call
client ← result "Deleted note 1."
```
Every message is client → server, so the server stays stateless. `request_state` carries what the server needs between the two calls.
**Consequence:** the tool is invoked twice, so the question must be deterministic (no random picks before asking).

**In SDK v2 you write neither by hand:** `Annotated[T, Resolve(fn)]` + `Elicit(...)` / `Sample(...)` produces whichever flow the connected client speaks.

### Under the hood (captured traffic + SDK internals)

Real `quiz_me` traffic (trimmed), captured with a logging proxy between client and server:

**Legacy:** the original call stays open while the server sends its *own* request (each side numbers its own ids, so the two `id:1`s don't clash):
```
C→S {"id":4,"method":"tools/call","params":{"name":"quiz_me","arguments":{"note_id":"1"}}}
S→C {"id":1,"method":"elicitation/create","params":{"mode":"form","message":"Quiz time! ...","requestedSchema":{...}}}
C→S {"id":1,"result":{"action":"accept","content":{"answer":"read-only data at a URI"}}}
S→C {"id":4,"result":{"content":[{"text":"User's answer: ..."}]}}
```
**2026:** call 1 *completes* with "input required"; the same question rides inside the result. Call 2 carries the answer + the echoed state:
```
C→S {"id":4,"method":"tools/call","params":{"name":"quiz_me","arguments":{"note_id":"1"}}}
S→C {"id":4,"result":{"resultType":"input_required",
       "inputRequests":{"__main__:ask_quiz_question":{"method":"elicitation/create","params":{...}}},
       "requestState":"v1.KbCO...(encrypted)"}}
C→S {"id":5,"method":"tools/call","params":{"name":"quiz_me","arguments":{"note_id":"1"},
       "inputResponses":{"__main__:ask_quiz_question":{"action":"accept","content":{"answer":"..."}}},
       "requestState":"v1.KbCO...(same token)"}}
S→C {"id":5,"result":{"resultType":"complete","content":[...]}}
```
- The `inputRequests` key (`module:resolver`) matches answers to questions; one call can ask several things.
- `requestState` = the server's notes, **sealed and handed to the client to hold** (a coat-check ticket). Default `RequestStateSecurity.ephemeral()`: AES-256-GCM, random key per process (`os.urandom(32)`), 600 s TTL. A restart or another worker rejects it, so multi-instance HTTP deployments need a shared key (`keys=[...]`). "Stateless" = the state moves to the client, encrypted.

**What the SDK does:**
1. *At registration:* finds `Annotated[..., Resolve(fn)]` params, hides them from `inputSchema`, and builds `requestedSchema` from the Pydantic model.
2. *Per call:* validates args → runs resolvers (tool args passed by name) → resolver returns `Elicit` → legacy: send `elicitation/create` and await the reply; 2026: return `InputRequiredResult` and forget the call.
3. *On the 2026 retry:* unseal `requestState` → match `inputResponses` by key → validate with Pydantic → wrap as `AcceptedElicitation` / `DeclinedElicitation` / `CancelledElicitation` → run the tool body. The body never knows which path was used.
4. *Client side:* `Client.call_tool` loops automatically: sees `input_required` → calls `elicitation_callback` → re-sends (max 10 rounds).

### Elicitation answers
- `accept` (with `content` matching the schema), `decline` (user said no), or `cancel` (dismissed).
- The schema must be flat (primitives + string enums). It's a form, not arbitrary JSON.
- Never use it to ask for secrets (passwords, API keys). The spec has a separate URL mode for those flows.

Docs: [Elicitation](https://py.sdk.modelcontextprotocol.io/handlers/elicitation/) · [Multi-round-trip](https://py.sdk.modelcontextprotocol.io/handlers/multi-round-trip/) · [Sampling and roots](https://py.sdk.modelcontextprotocol.io/handlers/sampling-and-roots/) · [Deprecated features](https://py.sdk.modelcontextprotocol.io/deprecated/)

## How stdio works: two OS pipes

When the client launches the server as a subprocess, the OS connects them with **pipes** (one-way byte channels):

```
client writes requests  ── pipe 1 ──►  server stdin
client reads responses  ◄── pipe 2 ──  server stdout   (responses + notifications)
client shows/ignores    ◄── stderr ──  server stderr   (logs; never mixed into the protocol)
```
- The server doesn't know a client exists: it just reads stdin and writes stdout. `Get-Content file | python raw_server.py` works for the same reason (the shell creates the pipe).
- **Buffering:** stdout may be buffered; a server must flush after each message or the client waits forever. The SDK does it; Phase 0's `send()` did it by hand.
- **Framing:** a pipe is a byte stream with no boundaries; "one JSON message per line" is what splits it back into messages.
- **Lifetime:** client closes pipe 1 → server sees EOF on stdin → exits (the Phase 1 "replies dropped on EOF" gotcha).
- stdio transport = two pipes + a newline per message. HTTP swaps the pipes for TCP/HTTP; the JSON-RPC on top is identical.

## Transports: stdio vs Streamable HTTP

The **transport** is only how JSON-RPC messages travel. Every MCP feature works the same over both.

| | stdio | Streamable HTTP |
|---|---|---|
| Who runs the server | The **client** launches it as a subprocess | It runs **on its own** at a URL (`/mcp`) |
| Clients per server | One (private process) | Many, possibly on other machines |
| Messages | One JSON line each on stdin / stdout | HTTP `POST` body in; JSON or SSE response out |
| Typical use | Local tools (files, CLI wrappers) | Remote/shared services, SaaS integrations |
| Security | Inherits the user's local permissions | Needs auth (OAuth), HTTPS, Origin checks |

### A 2026 request on the wire (captured)
```
POST /mcp
Content-Type: application/json
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call          ← repeats body.method
Mcp-Name: search_notes          ← repeats body.params.name

{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search_notes",...,"_meta":{...}}}
→ 200 OK, Content-Type: application/json, {"jsonrpc":"2.0","id":1,"result":{...}}
```
- **Routing headers** let load balancers and gateways route and filter (e.g. "block tool X") without parsing JSON. A mismatch with the body → `400` + `-32020`.
- **SSE (Server-Sent Events)** = a response that stays open and sends `event: message` / `data: {...}` chunks. The server switches to it when it has notifications (progress) before the result; otherwise the response is plain JSON.
- **Without SSE, progress is dropped.** Plain HTTP = one request → one response body, and the server can't send anything mid-request except by streaming that body, so SSE is the *only pipe* for progress. In `json_response` mode the SDK's `notify()` has no sink and returns silently (`_streamable_http_modern.py`): `report_progress()` doesn't fail, the client just gets the final result. Default mode starts as JSON and upgrades to SSE when the tool first emits a notification. (stdio needs none of this: stdout is an always-open pipe.)

  | Transport | How progress travels |
  |---|---|
  | stdio | Extra JSON lines on stdout before the result |
  | HTTP + SSE | `event: message` chunks in the still-open response |
  | HTTP, JSON only | Dropped; only the result arrives |
- Elicitation over HTTP is just the `input_required` result + a second POST. That's why the 2026 design suits HTTP: no server → client channel is needed.

### What each failed probe taught (curl, step by step)
| Request | Response | Lesson |
|---|---|---|
| `GET /mcp` | `400` | 2026 is POST only |
| POST without `Accept` | `400`/`406` | Must accept both JSON and SSE |
| POST without version header | `400` "Missing session ID" | No version → treated as **legacy**, which needs a session |
| + version, no `Mcp-Method` | `400` `-32020` | Routing headers are mandatory |
| + `Mcp-Method`, tools/call without `Mcp-Name` | `400` `-32020` | Name header required for tools/prompts/resources |

### Legacy HTTP: sessions
`initialize` returns an `Mcp-Session-Id` response header; the client resends it on every request. All requests must reach the same process (sticky sessions), which is exactly what 2026 removed.

Docs: [Spec: transports](https://modelcontextprotocol.io/specification/latest/basic/transports) · [SDK: run](https://py.sdk.modelcontextprotocol.io/run/) · [MDN: Server-Sent Events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events)

## Utilities: progress, completion, logging

| Utility | What | Direction | Status |
|---|---|---|---|
| Progress | "3/10 done…" updates during a slow request | server → client **notification** | Current (server → client only in 2026) |
| Completion | Autocomplete for prompt args + resource template params | client → server `completion/complete` | Current |
| Logging | Server log lines shown in the client | server → client `notifications/message` | Deprecated, no replacement: log to stderr |

### Progress on the wire (captured)
```
C→S {"id":2,"method":"tools/call","params":{"name":"reindex_notes","_meta":{"progressToken":2, ...}}}
S→C {"method":"notifications/progress","params":{"progressToken":2,"progress":1,"total":2,"message":"note 1: Resources"}}
S→C {"method":"notifications/progress","params":{"progressToken":2,"progress":2,"total":2,"message":"note 2: Prompts"}}
S→C {"id":2,"result":{"content":[{"text":"Reindexed 2 notes."}]}}
```
- **The client opts in** by attaching a `progressToken`. No token → `ctx.report_progress()` is a no-op.
- Notifications have no `id` and get no reply; the token ties them to the pending request. `total` can be omitted for unknown lengths.
- This is why clients read stdout continuously (see "Why the client is async"): messages arrive *between* sending a request and getting its result.
- **End to end:** (1) client passes `progress_callback` → SDK adds `progressToken` (= request id) and remembers token → callback. (2) `ctx.report_progress()` builds `notifications/progress` and hands it to the **transport**: stdio writes a JSON line to stdout immediately; HTTP sends an SSE chunk. Same tool code for both. (3) The client's background reader sorts incoming messages: has `id` → wakes the matching `call_tool`; progress notification → token lookup → `on_progress(...)`. (4) The result line arrives, `call_tool` returns.
- **stdio needs no SSE:** stdout is an always-open pipe, so the server can write progress lines whenever it likes. SSE exists only to give HTTP the same ability (see "Transports").

### Completion
- Like tab-completion in a shell: as the user types a prompt argument or template parameter, the client asks `completion/complete` with `{ref, argument: {name, value: "partial"}}` and shows the returned `values`.
- Not for tool arguments: the model fills those, using `inputSchema`.
- Suggestions only: the server must still validate what finally arrives.
- **Completion helps fill in a prompt; `prompts/get` runs it.** Two separate requests, linked by `ref` (which prompt or template) + `argument.name`:
  ```
  typing "/summarize_topic s"  → completion/complete {ref:{type:"ref/prompt",name:"summarize_topic"}, argument:{name:"topic",value:"s"}}
                               ← {values:["sampling","server/discover","stateless","stdout"]}   (repeats per keystroke)
  pick "sampling" + Enter      → prompts/get {name:"summarize_topic", arguments:{topic:"sampling"}}
                               ← messages → into the chat → model runs
  ```
  `client.py complete …` only simulates the first step (what the dropdown would show).
- Branch on `ref` *and* `argument.name` if different prompts reuse an argument name with different meanings.

Docs: [Spec: utilities](https://modelcontextprotocol.io/specification/latest/server/utilities/completion) · [SDK context](https://py.sdk.modelcontextprotocol.io/handlers/context/)

## Why the client is async

A client must wait on several things at once. Legacy elicitation shows why: the client is waiting for the reply to `tools/call` (id 4) when the server sends *its own* request (`elicitation/create`, id 1). With blocking code, `call_tool` would wait for id 4 while nobody reads id 1 → **deadlock**. With async, `await client.call_tool(...)` pauses only that task; the SDK's background reader keeps reading stdout, runs `on_elicit` and sends the answer.

- **This happens inside a single tool call**, so even the one-call-per-run `client.py` needs it. One `call_tool` ≠ one message exchange.
- **On the 2026 path, a blocking client would actually work:** every step is "send, read the matching reply" (`input_required` → ask → call again). That simplicity is part of why the spec changed. The SDK stays async because it also speaks legacy, notifications (progress, list-changed) can arrive between responses, and **real hosts are long-running**: Claude Code keeps one connection for the whole session with many, sometimes parallel, tool calls.
- `client.py` is a one-call test tool (like `curl` for MCP): fresh server process + connection per run. A real host is one long-lived connection with many calls.
- `main()` is async because it uses `async with Client(...)` and `await`. `anyio.run(main)` starts the event loop.
- Callbacks (`on_elicit`, `on_sample`) are async because the SDK awaits them.
- **Gotcha:** never call blocking code directly in async code (`input()`, `time.sleep()`, `requests.get()`): it freezes the whole loop. Use `await anyio.to_thread.run_sync(input, prompt)` or an async library.
- On the server, tools can be plain `def`: the SDK runs the loop and calls them. Use `async def` when a tool itself awaits something (e.g. an HTTP call).
- `anyio` runs on top of `asyncio`; the MCP SDK uses it. Docs: [anyio](https://anyio.readthedocs.io/)

## Pydantic: what it does for MCP

[Pydantic](https://docs.pydantic.dev/) turns type hints into **runtime validation** and **JSON Schema**. MCP describes everything with JSON Schema, so the SDK uses it throughout.

```python
class ConfirmDelete(BaseModel):
    ok: bool = Field(description="Yes, delete this note")
```
1. **Class → JSON Schema:** `{"type":"object","properties":{"ok":{"type":"boolean","description":"Yes, delete this note"}},"required":["ok"]}`. Sent as the elicitation's `requestedSchema`; the client builds its form from it.
2. **Raw JSON → checked object:** `{"ok": "yes"}` → `ConfirmDelete(ok=True)`; `{"ok": "maybe"}` → `ValidationError`. So `confirm.data.ok` is guaranteed to be a `bool`.

| Where | What Pydantic does |
|---|---|
| Tool type hints (`title: str, body: str`) | Hidden model → `inputSchema` (hence `"title": "add_noteArguments"`); arguments validated before the function runs |
| Return hints (`-> list[dict]`) | `outputSchema` + `structuredContent` |
| Elicitation models | Form schema + answer validation |
| `mcp.types` (`CreateMessageResult`, …) | Every protocol message is a Pydantic model |

Mental model: **like TypeScript types that exist at runtime.** Plain hints do nothing while the program runs; Pydantic enforces them and exports them. `Field(...)` adds a description (shown to the user or model), defaults and limits.

## Three different "names"

| Name | Where it's set | Who uses it |
|---|---|---|
| Logger name | `logging.getLogger("study-buddy")` | Python logging, on our side only |
| Server name | `MCPServer("study-buddy")` → `serverInfo.name` | Sent to the client during the handshake, used for display |
| Registration name | `claude mcp add study-buddy -- ...` | The client's own label. Shows in `/mcp` and in tool names: `mcp__study-buddy__add_note` |

They're independent. The client trusts its own registration name over the server's `serverInfo.name`.

**Logger names:** `getLogger(name)` returns the same object for the same name. Dots form a tree (`study-buddy.notes` is a child of `study-buddy`), so you can set levels per source. The usual idiom is `getLogger(__name__)`, but in a script run directly `__name__` is `"__main__"`, so a fixed name is clearer. A named logger doesn't print by itself; a handler has to be attached somewhere (the SDK attaches one to stderr).

## MCP Inspector: how it works

It's a **dev/debug client** with a web UI, but the browser can't be the whole client: a stdio server must be launched as a subprocess, and web pages can't start programs.

```
Browser UI  ⇄  Inspector proxy (local Node process)  ⇄  your server (stdio subprocess)
  (HTTP on localhost)          launches `uv run server.py`
```

- **Proxy:** started by `npx @modelcontextprotocol/inspector` or `uv run mcp dev server.py`. It launches the server and passes messages between the browser and the server's stdin and stdout. The localhost URL includes an **auth token**, because the proxy can launch programs.
- **Browser UI:** connect, list and call tools, and see the raw JSON-RPC traffic.
- **No LLM inside.** You play the model: you choose the tool and type the arguments. Use it to check schemas, results and errors before a model touches them.
- **`--cli` mode:** no browser. It connects, sends one request, prints the result and exits. Good for scripted checks.
- **HTTP servers** (Streamable HTTP) need no proxy-launched subprocess; Inspector just connects to the URL.
- Gotcha: a bare `npx @modelcontextprotocol/inspector` can pick up a deprecated v1 from the npm cache. Use `@latest`.

Docs: [Inspector](https://modelcontextprotocol.io/docs/tools/inspector) · [Lifecycle](https://modelcontextprotocol.io/specification/latest/basic/lifecycle) · [Transports](https://modelcontextprotocol.io/specification/latest/basic/transports) · [JSON-RPC 2.0](https://www.jsonrpc.org/specification)
