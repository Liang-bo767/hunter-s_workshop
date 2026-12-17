"""Phase 3 test client: the *other* side of MCP.

It launches server.py over stdio and calls a tool. When the server asks the user something
(elicitation) or wants an LLM reply (sampling), these callbacks answer from the terminal:
you play both the user and the LLM.

    uv run client.py quiz_me note_id=1
    uv run client.py delete_note note_id=1
    uv run client.py suggest_tags note_id=1
    uv run client.py quiz_me note_id=1 --legacy    # old initialize handshake + server→client requests
    uv run client.py quiz_me note_id=1 --http      # Phase 5: talk to `uv run server.py --http` instead
    uv run client.py reindex_notes                 # Phase 4: shows progress notifications
    uv run client.py complete make_flashcards note_id=      # Phase 4: autocomplete a prompt argument
    uv run client.py complete "notes://{note_id}" note_id=1 # ...or a resource template parameter

Docs: https://py.sdk.modelcontextprotocol.io/client/
"""
import sys

import anyio

from mcp import Client, StdioServerParameters, types


async def ask(prompt: str) -> str:
    # input() blocks; run it in a thread so the event loop keeps handling protocol messages.
    return await anyio.to_thread.run_sync(input, prompt)


# Passing a callback is what tells the server "this client supports elicitation".
async def on_elicit(context, params: types.ElicitRequestParams) -> types.ElicitResult:
    print(f"\n[server asks the user] {params.message}")
    answers = {}
    for name, field in params.requested_schema["properties"].items():
        raw = await ask(f"  {name} ({field.get('description', field['type'])}), or empty to decline: ")
        if not raw:
            return types.ElicitResult(action="decline")
        answers[name] = raw.lower() in ("y", "yes", "true") if field["type"] == "boolean" else raw
    return types.ElicitResult(action="accept", content=answers)


async def on_sample(context, params: types.CreateMessageRequestParams) -> types.CreateMessageResult:
    # MVP: a real host would send these messages to its LLM. Here you type the reply.
    print("\n[server wants an LLM reply to]")
    for m in params.messages:
        print(f"  {m.role}: {m.content.text}")
    text = await ask("  your 'LLM' reply: ")
    return types.CreateMessageResult(
        role="assistant", content=types.TextContent(type="text", text=text), model="human-in-the-loop"
    )


# Passing a progress callback makes the SDK attach a progressToken to the request; the
# server's notifications/progress messages for that token are routed here.
async def on_progress(progress: float, total: float | None, message: str | None) -> None:
    print(f"  [progress] {progress:g}/{total:g}  {message or ''}" if total else f"  [progress] {progress:g}")


async def main() -> None:
    args = [a for a in sys.argv[1:] if a not in ("--legacy", "--http")]
    tool, tool_args = args[0], dict(a.split("=", 1) for a in args[1:] if "=" in a)
    # stdio: the client launches its own private server process.
    # HTTP: connect to an already-running server (start it first with `uv run server.py --http`).
    server = (
        "http://127.0.0.1:8000/mcp"
        if "--http" in sys.argv
        else StdioServerParameters(command="uv", args=["run", "server.py"])
    )
    async with Client(
        server,
        mode="legacy" if "--legacy" in sys.argv else "auto",
        elicitation_callback=on_elicit,
        sampling_callback=on_sample,
    ) as client:
        print(f"connected, protocol {client.protocol_version}")
        if tool == "complete":  # `complete <prompt name | uri template> <arg>=<partial value>`
            target, (arg, partial) = args[1], args[2].split("=", 1)
            ref = (
                types.ResourceTemplateReference(type="ref/resource", uri=target)
                if "://" in target
                else types.PromptReference(type="ref/prompt", name=target)
            )
            result = await client.complete(ref, {"name": arg, "value": partial})
            print(f"suggestions for {arg}={partial!r}: {result.completion.values}")
            return
        result = await client.call_tool(tool, tool_args, progress_callback=on_progress)
        print(f"\n[tool result] isError={result.is_error}")
        for block in result.content:
            print(block.text if isinstance(block, types.TextContent) else block)


if __name__ == "__main__":
    anyio.run(main)
