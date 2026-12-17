# MCP (Model Context Protocol)

## Goal

Learn how MCP works under the hood by building **Study Buddy**, a local notes and flashcards MCP server that uses every main MCP feature.

What was built (✅) and what was skipped (⏭):

| MCP feature | Study Buddy usage |
|---|---|
| ✅ Tools (model-controlled) | `add_note`, `search_notes`, `delete_note`, `quiz_me`, `suggest_tags`, `reindex_notes` |
| ✅ Resources (app-controlled) | `notes://index`, template `notes://{note_id}` |
| ✅ Prompts (user-controlled) | `summarize_topic`, `make_flashcards` |
| ✅ Elicitation (server → user) | confirm before `delete_note`; `quiz_me` asks the question, the calling model grades the answer |
| ✅ Sampling (server → client LLM) | `suggest_tags` (deprecated in the 2026-07-28 spec; kept as a demo) |
| ✅ Utilities | progress (`reindex_notes`), argument completion (note ids, topics) |
| ✅ Transports | stdio and Streamable HTTP (`--http`) |
| ⏭ Roots | deprecated in 2026-07-28; the replacement is plain path arguments |
| ⏭ MCP logging | deprecated in 2026-07-28; logs go to stderr instead |

Stack: Python 3.12 + official `mcp` SDK v2.3 (`MCPServer`, formerly FastMCP), managed with `uv`. Notes are stored in one JSON file (MVP).

### Layout

```
mcp/
├── README.md, NOTES.md
├── 00-raw-protocol/        # Phase 0: hand-written server, standard library only
│   ├── raw_server.py
│   ├── modern_session.jsonl, legacy_session.jsonl   # pre-written client messages to pipe in
│   └── notes.json
└── 01-sdk-server/          # Phases 1–5: one server that grew phase by phase
    ├── server.py           # tools, resources, prompts, elicitation, sampling, progress, completion; --http
    ├── client.py           # test client: you play the user and the LLM; --legacy, --http
    ├── notes.json          # 12 fake study notes
    └── pyproject.toml, uv.lock
```

Concepts and Q&A (handshakes, JSON-RPC rules, how Inspector works, …) are in [NOTES.md](NOTES.md).

## Plan

- [x] **Phase 0: raw protocol.** A hand-written stdio server with no SDK (`00-raw-protocol/`).
- [ ] **Phase 1: SDK + first tool.** `MCPServer` (FastMCP's new name in SDK v2) server; test in MCP Inspector; connect to Claude Code (`01-sdk-server/`). Server and Inspector are done; the Claude Code connection is still to do.
- [x] **Phase 2: resources + prompts.** Added to the same server (`01-sdk-server/server.py`).
- [x] **Phase 3: client features.** Elicitation (`delete_note`, `quiz_me`) and sampling (`suggest_tags`), plus a test client (`01-sdk-server/client.py`). Roots skipped: deprecated in the 2026-07-28 spec.
- [x] **Phase 4: utilities.** Progress (`reindex_notes`) and completion (note ids, topics). MCP logging skipped: deprecated in 2026-07-28.
- [x] **Phase 5:** Streamable HTTP transport (`server.py --http`, `client.py --http`). The hand-written client option was skipped.
- [x] **Phase 6:** Learnings write-up (summary at the top of Learnings).

## Run

### Phase 0: raw protocol (Python standard library only)

```powershell
cd mcp/00-raw-protocol

# 1. Pipe hand-written JSON-RPC into the server (PowerShell: use Get-Content, since `<` isn't supported)
Get-Content modern_session.jsonl | python raw_server.py   # 2026-07-28 style: server/discover + _meta
Get-Content legacy_session.jsonl | python raw_server.py   # 2025-11-25 style: initialize handshake
#    Git Bash / macOS / Linux:  python raw_server.py < modern_session.jsonl

# 2. Talk to it interactively: run the server, then paste one JSON line at a time, Ctrl+Z+Enter to quit (Ctrl+D on mac/linux)
python raw_server.py

# 3. Use a real MCP client against it
npx @modelcontextprotocol/inspector --cli python raw_server.py --method tools/list
npx @modelcontextprotocol/inspector python raw_server.py   # web UI, opens a browser
```

What you should see: `[raw_server] ...` log lines (stderr) mixed with one JSON response per request (stdout). Notes are saved to `notes.json`.

### Phase 1: official SDK (`mcp` v2.3, managed by uv)

```powershell
cd mcp/01-sdk-server
uv sync                      # creates .venv from pyproject.toml / uv.lock

# 1. Inspector web UI: `mcp dev` launches the server under Inspector and opens a browser
uv run mcp dev server.py
#    Then Connect → Tools → List Tools → run add_note, then search_notes

# 2. Inspector CLI (no browser). Pin @latest, or npx may reuse a cached, deprecated v1
npx @modelcontextprotocol/inspector@latest --cli uv run server.py --method tools/list
npx @modelcontextprotocol/inspector@latest --cli uv run server.py --method tools/call --tool-name add_note --tool-arg title=Hi --tool-arg body=World

# 3. Register with Claude Code (run from the kowledge_library folder; default scope = local, this project only)
claude mcp add study-buddy -- uv --directory "C:/Users/Lijia Jiang/Desktop/kowledge_library/mcp/01-sdk-server" run server.py
#    Restart Claude Code, check with /mcp, then ask: "save a note about X", "search my notes for Y"
```

What you should see: `tools/list` returns `add_note` and `search_notes` with input schemas generated from the type hints. A search with no matches returns `isError: true` and a hint the model can act on. Notes are saved to `01-sdk-server/notes.json`.

### Phase 2: resources + prompts (same server)

```powershell
cd mcp/01-sdk-server
$I = "npx @modelcontextprotocol/inspector@latest --cli uv run server.py"   # or use the web UI: uv run mcp dev server.py
Invoke-Expression "$I --method resources/list"                 # notes://index
Invoke-Expression "$I --method resources/templates/list"       # notes://{note_id}
Invoke-Expression "$I --method resources/read --uri notes://1"
Invoke-Expression "$I --method prompts/list"
Invoke-Expression "$I --method prompts/get --prompt-name make_flashcards --prompt-args note_id=1 count=3"
```

What you should see: the template appears only in `resources/templates/list`. Reading an unknown id (`notes://99`) gives a JSON-RPC error. `make_flashcards` returns two user messages: the note as an embedded resource, then the instruction. In Claude Code, prompts show up as slash commands (`/mcp__study-buddy__make_flashcards`) and resources as `@` mentions.

### Phase 3: elicitation + sampling (test client: you play the user and the LLM)

```powershell
cd mcp/01-sdk-server
uv run client.py add_note title=Resources "body=Read-only data at a URI"
uv run client.py quiz_me note_id=1          # type an answer (empty = decline)
uv run client.py suggest_tags note_id=1     # type the "LLM" reply, e.g. mcp, resources, uri
uv run client.py delete_note note_id=1      # y = delete, empty = keep
uv run client.py quiz_me note_id=1 --legacy # same flow over the old initialize handshake
```

What you should see: `connected, protocol 2026-07-28` (or `2025-11-25` with `--legacy`), then the server's question, then the tool result. The flow looks the same in both modes even though the wire traffic is different (see NOTES.md).

### Phase 4: progress + completion

```powershell
cd mcp/01-sdk-server
uv run client.py reindex_notes                            # progress lines, then the result
uv run client.py complete make_flashcards note_id=        # all note ids
uv run client.py complete "notes://{note_id}" note_id=1   # ids starting with 1
uv run client.py complete summarize_topic topic=re        # title words starting with "re"
```

What you should see: `[progress] 1/3  note 1: ...` lines arriving while the tool is still running, then `Reindexed 12 notes.`. For completion, `suggestions for note_id='1': ['1', '10', '11', '12']`.

### Phase 5: Streamable HTTP

```powershell
cd mcp/01-sdk-server
uv run server.py --http                    # terminal 1: long-running server at http://127.0.0.1:8000/mcp (Ctrl+C to stop)

uv run client.py quiz_me note_id=7 --http  # terminal 2: same client, now over HTTP
uv run client.py reindex_notes --http      # progress arrives as an SSE stream
uv run client.py quiz_me note_id=7 --http --legacy   # legacy: initialize + Mcp-Session-Id

# Raw HTTP with curl (Git Bash; in PowerShell use curl.exe and escape the JSON quotes)
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2026-07-28' -H 'Mcp-Method: tools/call' -H 'Mcp-Name: search_notes' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search_notes","arguments":{"query":"sampling"},"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}}}'

# Other clients connect by URL instead of launching a command
npx @modelcontextprotocol/inspector@latest --cli http://127.0.0.1:8000/mcp --transport http --method tools/list
claude mcp add --transport http study-buddy-http http://127.0.0.1:8000/mcp
```

What you should see: the server logs one `POST /mcp` line per request. Results match the stdio runs. `reindex_notes` comes back as `Content-Type: text/event-stream` with one `event: message` per progress update, then the result.

## Learnings

### Summary

**What MCP is, in one paragraph.** A standard way for an AI app (the *host/client*) to plug into outside capabilities (a *server*). Underneath it's just JSON-RPC 2.0 messages over a pipe (stdio) or HTTP POSTs. The server offers three things: **tools** the model calls, **resources** the user attaches, and **prompts** the user runs. It can also ask the client for help (**elicitation** asks the user; deprecated **sampling** asks the LLM). Everything else (handshakes, capabilities, progress, completion) is plumbing around that.

**What worked**
- **Writing the protocol by hand first (Phase 0) made everything else clear.** After hand-typing JSON-RPC lines, the SDK was no longer magic: every feature in later phases was "a few more message types on the same pipe".
- **The SDK is very productive.** A tool is a typed Python function. Pydantic turns type hints into schemas and validates input. One `Resolve(...)` parameter handled elicitation for both protocol eras.
- **The transport really is separate from the features.** Switching to HTTP was one line, and every feature worked unchanged.
- **Watching real traffic** (the logging proxy, raw curl requests) answered "how does it work underneath" faster than docs did.

**What was surprising**
- **The spec is moving fast.** The 2026-07-28 revision removed the handshake and sessions (stateless), turned server → client requests into an "input required + call again" loop, deprecated sampling, roots and logging, and added HTTP routing headers. SDK v2 renamed `FastMCP` to `MCPServer` and removed the old import. **Most tutorials and blog posts are now out of date**, so check the official docs and the installed package.
- **Real clients lag the spec.** Inspector still sent the legacy `initialize`. Servers have to speak both eras for now (the SDK does).
- **"Stateless" doesn't mean no state:** it's sealed (AES-GCM) into `requestState` and handed to the client to hold.
- **Who controls what** is the real design question: model (tools) vs. user/app (resources, prompts) vs. human-in-the-loop (elicitation). Getting that right matters more than code.
- **Small SDK rough edges:** a missing prompt argument returned error code `0` with a full traceback; piping a file to a stdio server drops replies at EOF.

**Is it worth using for real projects?** Yes, for exposing your own data or actions to AI apps (Claude Code, Claude Desktop, IDEs). One server works in every MCP client, and a basic tools-only server takes an afternoon. Caveats:
- Start with **tools**. Client support for prompts, resources, completion and elicitation is uneven, so check your target client.
- Avoid deprecated features (sampling, roots, MCP logging) in new code. Call your own LLM API if the server needs one.
- **stdio for local, personal tools; Streamable HTTP for shared or remote services.** HTTP needs real auth (OAuth), HTTPS and Origin checks before leaving localhost.
- Budget for spec churn: pin the SDK version and re-test after upgrades.

**What I'd do differently**
- **Connect to a real host earlier.** The Claude Code connection (Phase 1, step 3) never happened, so every test was with Inspector or our own client, never a model actually picking tools. That's the next thing to try: `claude mcp add` from the Phase 1 Run section.
- Check the spec's changelog *before* planning: the original plan (roots, logging, push sampling) was partly obsolete on arrival.
- Use a SQLite file instead of `notes.json` for anything beyond a demo (concurrent HTTP clients can overwrite each other's writes).

### Phase 0
- **MCP is just JSON-RPC 2.0 over a pipe.** On stdio, each line is one message. There are three kinds: request (has `id`, needs a reply), response (same `id`), and notification (no `id`, never answered).
- **stdout is sacred.** Anything printed to stdout that isn't a protocol message corrupts the stream. Logs go to **stderr**, which clients show or ignore.
- **Two kinds of errors.** A *protocol* error (unknown method or tool, bad version) is a JSON-RPC `error`. A *tool execution* failure is a normal `result` with `isError: true`, so the LLM can read it and retry.
- **The tool `description` and `inputSchema` are the prompt.** They're all the model knows about when and how to call the tool.
- **The spec moved recently.** The 2026-07-28 spec removed the `initialize` handshake. Clients now call `server/discover`, and every request carries `_meta` (protocol version and client capabilities), so servers can be stateless. But **real clients still use the legacy `initialize`**: even Inspector v2.16 sent `initialize` and never sent `server/discover`. Supporting both costs about 10 lines.
- Windows gotcha: when you pipe from PowerShell, it adds a UTF-8 BOM in front of the first line, so `json.loads` fails with a parse error. Fix: `sys.stdin.reconfigure(encoding="utf-8-sig")`. Real clients don't send a BOM, but hand-testing does.
- Gotcha: Inspector v2 wants Node ≥ 22.23. It ran on 22.13 with warnings, but upgrade Node if the web UI misbehaves.

### Phase 1
- **The SDK replaces the whole Phase 0 loop.** Framing, `initialize`/`server/discover`, and `tools/list`/`tools/call` dispatch are built in. A tool is a plain function with `@mcp.tool()`: type hints become `inputSchema`, the docstring becomes `description`.
- **SDK v2 renamed `FastMCP` to `MCPServer`** (`from mcp.server import MCPServer`). The old `mcp.server.fastmcp` import is gone, so most tutorials online are out of date.
- **Errors:** raise `ToolError` (`mcp.server.mcpserver.exceptions`) for problems the model can fix; it gets `isError: true` and your message. Any other exception reaches the model only as "Error executing tool X", and the traceback goes to the server log.
- **Return type hints matter:** `list[dict]`, a TypedDict, or a Pydantic model adds an `outputSchema` and `structuredContent`. A bare `dict` is sent only as JSON text.
- **Gotcha: requests run concurrently.** Responses can come back out of order (matched by `id`), and if stdin closes (EOF) the server exits and drops replies still in flight. When you pipe a file in, nothing comes back for `tools/call`. Real clients keep stdin open, so it only affects hand tests.
- **One connection, one protocol era.** After a legacy `initialize`, a request with the 2026 `_meta` envelope is rejected with `-32600`.
- Keep the `if __name__ == "__main__": mcp.run()` guard: `mcp dev`/`mcp run` import the file and call `run()` themselves. Never `print()`, since stdout is the protocol wire; use `logging` (stderr).

### Phase 2
- **Resources are addressed by URI, and the server only reads them when asked.** The function runs on `resources/read`, never on `resources/list`. Return a `str` (sent as is), a list/dict (sent as JSON text), or `bytes` (sent base64 in `blob`). Set `mime_type=`; the SDK doesn't guess it.
- **A `{placeholder}` in the URI turns a resource into a template.** It moves from `resources/list` to `resources/templates/list`. The placeholder name must match the function parameter, or the decorator fails at import time. URI values arrive as `str`.
- **Resource errors are protocol errors.** `ResourceNotFoundError` → JSON-RPC `-32602`. There's no `isError` like tools have, since the model isn't the one reading them.
- **Prompt arguments are flat strings with no JSON Schema** (just `name` + `required`). A parameter with a default is optional. Return a `str` (one user message) or `list[Message]`. Messages can embed a resource (`EmbeddedResource`) so the client knows where the content came from.
- Gotcha: a missing required prompt argument fails the whole `prompts/get` and logs a full traceback. The error code came back as `0`, not the documented `-32602`.
- Gotcha: don't end a prompt with an `AssistantMessage` "prefill". Newer Claude models reject a request whose last message is from the assistant.
- **Heads-up for Phase 3:** SDK v2 docs say roots, sampling and MCP-level logging are deprecated, and the 2026-07-28 spec removed server-initiated requests. Phase 3 was adapted accordingly (see below).

### Phase 3
- **Elicitation and sampling are declared on tool parameters:** `Annotated[T, Resolve(fn)]`. The resolver returns a value, `Elicit(message, Model)` or `Sample(messages, max_tokens=...)`. The parameter is hidden from `inputSchema`, and the tool body only runs once the answer is in. One tool works for both 2026 and legacy clients.
- **Avoid `ctx.elicit()` in new code:** it only works on legacy connections and fails with `NoBackChannelError` on 2026 ones. Most older tutorials use it.
- **Use `ElicitationResult[T]`** to branch on accept/decline/cancel. A bare `T` makes the SDK abort the call when the user declines.
- **Elicitation schemas must be flat:** str / int / float / bool / string enums. A nested model raises `TypeError`.
- **`ToolError` raised inside a resolver** reaches the model like one raised in the tool body. Handy for "note not found" before asking the user anything.
- **Gotcha: on 2026 clients the tool is called twice** (ask, then answer), so anything the question depends on must be deterministic. `quiz_me` takes a `note_id` instead of picking a random note.
- **Let the calling model do the "smart" part.** `quiz_me` returns the answer and the reference note for the model to grade. No sampling needed.
- **Sampling is deprecated** (kept ≥ 12 months). The docs' advice is to call your own LLM provider's API. That's why it lives in its own tool (`suggest_tags`) instead of inside `add_note`: clients without sampling support would otherwise break `add_note`.
- **Roots skipped:** deprecated, and the official replacement is plain path arguments. They were only ever "guidance, not access control".
- **The client side is small:** `Client(StdioServerParameters(...), elicitation_callback=..., sampling_callback=...)`. Passing a callback is what declares the capability.

### Phase 4
- **Progress is opt-in by the client.** The client puts a `progressToken` in the request's `_meta` (the SDK does it when you pass `progress_callback=`). The server sends `notifications/progress` tagged with that token, *before* the final result. Without a token, `ctx.report_progress()` does nothing.
- **`ctx: Context`** is injected by type hint and hidden from `inputSchema`, like a `Resolve` parameter. A tool that awaits (`report_progress`, `anyio.sleep`) must be `async def`.
- **Completion is only for prompt arguments and resource template parameters**, not tool arguments (the model fills those). One `@mcp.completion()` handler serves everything; branch on `argument.name` (or `ref`). It returns values the user picks from; it doesn't validate anything.
- **MCP logging skipped:** deprecated in 2026-07-28 with no in-protocol replacement. Use Python `logging` to stderr; hosts show or store stderr.
- Progress and completion work the same on 2026 and legacy connections: both are client → server request + server → client notification/response, with no server-initiated *request*.

### Phase 5
- **Same server code, different transport:** `mcp.run(transport="streamable-http", port=8000)`. Tools, resources, prompts, elicitation, progress and completion all worked unchanged.
- **stdio vs HTTP is about who owns the process.** stdio: each client launches its own private server. HTTP: one long-running server at a URL that many clients can share (and that can run on another machine).
- **2026 HTTP = one self-contained POST per request.** No `initialize`, no session. The response is plain JSON, or an SSE stream (`text/event-stream`) when the server sends notifications such as progress first.
- **Routing headers repeat the body:** `MCP-Protocol-Version`, `Mcp-Method`, and `Mcp-Name` (tool/prompt name or resource URI). Load balancers and gateways can route and filter without parsing JSON. A mismatch with the body → `400` + error `-32020`.
- **The server guesses the era from the headers.** Without `MCP-Protocol-Version: 2026-07-28` it assumes legacy and demands an `Mcp-Session-Id` from a prior `initialize`.
- **Legacy HTTP is stateful:** `initialize` returns an `Mcp-Session-Id` header that the client resends on every request, so all requests must reach the same server process (sticky sessions).
- **Required:** `Accept: application/json, text/event-stream`, and `POST` only (a `GET` got `400`).
- Gotcha: the HTTP server is long-running, so stop it with Ctrl+C. Code changes need a restart (no auto-reload).
- Security (not covered by this MVP): it binds to `127.0.0.1` only, and the SDK has DNS-rebinding protection (`allowed_hosts`/`allowed_origins`). Anything beyond localhost needs auth (the spec uses OAuth) and HTTPS.
