"""Phase 0: a hand-written MCP server. No SDK, standard library only.

MCP over stdio is just:
  - the client launches this script as a subprocess
  - each line on stdin is one JSON-RPC message (request or notification)
  - each line we print to stdout is one JSON-RPC response
Everything the official SDK does is built on top of this loop.

Spec: https://modelcontextprotocol.io/specification/latest
"""
import json
import sys
from pathlib import Path

NOTES_FILE = Path(__file__).parent / "notes.json"  # MVP: a JSON file is our database

SERVER_INFO = {"name": "study-buddy-raw", "version": "0.0.1"}
# Modern (2026-07-28) clients send their version on every request.
# Legacy (2025-11-25 and earlier) clients negotiate it once via `initialize`.
SUPPORTED_VERSIONS = ["2026-07-28", "2025-11-25"]
# Capabilities = "which feature groups I implement". We only do tools for now.
CAPABILITIES = {"tools": {}}

# A tool is described to the LLM by a name, a description, and a JSON Schema for its arguments.
# The model reads the description to decide WHEN to call it, so write it for the model.
ADD_NOTE_TOOL = {
    "name": "add_note",
    "description": "Save a short study note to the user's knowledge library.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short title"},
            "body": {"type": "string", "description": "The note content"},
        },
        "required": ["title", "body"],
        "additionalProperties": False,
    },
}


class RpcError(Exception):
    """A *protocol* error (bad method, bad params). Sent as a JSON-RPC `error`."""

    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def log(msg):
    # stdout is reserved for protocol messages; one stray print() there breaks the client.
    # stderr is the spec-approved place for logs.
    print(f"[raw_server] {msg}", file=sys.stderr, flush=True)


def send(msg):
    # One message per line, no embedded newlines (json.dumps without indent guarantees that).
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()  # without flush the client waits forever on a buffered reply


def add_note(args):
    notes = json.loads(NOTES_FILE.read_text()) if NOTES_FILE.exists() else []
    note = {"id": len(notes) + 1, "title": args["title"], "body": args["body"]}
    notes.append(note)
    NOTES_FILE.write_text(json.dumps(notes, indent=2))
    return f"Saved note #{note['id']}: {note['title']}"


def handle(method, params):
    """Return the `result` object for a request, or raise RpcError."""
    # Modern requests carry the protocol version in _meta on every call.
    version = params.get("_meta", {}).get("io.modelcontextprotocol/protocolVersion")
    if version and version not in SUPPORTED_VERSIONS:
        raise RpcError(-32022, "Unsupported protocol version",
                       {"supported": SUPPORTED_VERSIONS, "requested": version})

    if method == "server/discover":  # modern: "what can you do?" (stateless, no handshake)
        return {
            "resultType": "complete",
            "supportedVersions": SUPPORTED_VERSIONS,
            "capabilities": CAPABILITIES,
            "_meta": {"io.modelcontextprotocol/serverInfo": SERVER_INFO},
        }

    if method == "initialize":  # legacy: one-time handshake that pins a version for the session
        requested = params.get("protocolVersion")
        # Rule: echo the client's version if we support it, otherwise offer one we do.
        chosen = requested if requested in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[-1]
        return {"protocolVersion": chosen, "capabilities": CAPABILITIES, "serverInfo": SERVER_INFO}

    if method == "ping":
        return {"resultType": "complete"}

    if method == "tools/list":
        return {"resultType": "complete", "tools": [ADD_NOTE_TOOL]}

    if method == "tools/call":
        if params.get("name") != "add_note":
            raise RpcError(-32602, f"Unknown tool: {params.get('name')}")
        try:
            text = add_note(params.get("arguments", {}))
            is_error = False
        except Exception as e:
            # A tool *execution* failure is NOT a protocol error: it's a normal result with
            # isError=true, so the LLM can read the message and try again.
            text, is_error = f"add_note failed: {e!r}", True
        return {"resultType": "complete", "content": [{"type": "text", "text": text}], "isError": is_error}

    raise RpcError(-32601, f"Method not found: {method}")


def main():
    # Windows gotcha: text-mode stdout turns "\n" into "\r\n". Harmless for JSON, but keep it pure.
    sys.stdout.reconfigure(newline="\n")
    # Windows gotcha #2: piping from PowerShell prepends a UTF-8 BOM (EF BB BF) to stdin,
    # which breaks json.loads on the first line. "utf-8-sig" silently drops it.
    sys.stdin.reconfigure(encoding="utf-8-sig")
    log("started, waiting for JSON-RPC on stdin")

    for line in sys.stdin:  # loop ends when the client closes stdin = shutdown
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue

        method = msg.get("method")
        log(f"<- {method}")

        # No "id" = notification (e.g. notifications/initialized). Fire-and-forget: never reply.
        if "id" not in msg:
            continue

        try:
            result = handle(method, msg.get("params") or {})
            send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
        except RpcError as e:
            error = {"code": e.code, "message": e.message}
            if e.data is not None:
                error["data"] = e.data
            send({"jsonrpc": "2.0", "id": msg["id"], "error": error})

    log("stdin closed, exiting")


if __name__ == "__main__":
    main()
