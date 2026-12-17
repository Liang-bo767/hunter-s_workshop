"""Study Buddy on the official MCP Python SDK (v2, `MCPServer`).

Phase 1: tools. Phase 2: resources + prompts. Phase 3: elicitation + sampling.
Phase 4: progress + completion.

Compare with ../00-raw-protocol/raw_server.py: the read loop, JSON-RPC framing,
initialize / server/discover, tools/list and tools/call dispatch are now all done
by the SDK. We only write plain Python functions.

Docs: https://py.sdk.modelcontextprotocol.io/
"""
import json
import logging
from pathlib import Path
from typing import Annotated

import anyio
from pydantic import BaseModel, Field

from mcp.server import MCPServer
from mcp.server.mcpserver import (
    AcceptedElicitation,
    Context,
    Elicit,
    ElicitationResult,
    Resolve,
    Sample,
)
from mcp.server.mcpserver.exceptions import ResourceNotFoundError, ToolError
from mcp.server.mcpserver.prompts.base import Message, UserMessage
from mcp.types import (
    Completion,
    CompletionArgument,
    CompletionContext,
    CreateMessageResult,
    EmbeddedResource,
    PromptReference,
    ResourceTemplateReference,
    SamplingMessage,
    TextContent,
    TextResourceContents,
)

# stdout is the protocol wire, so never print(). The logging module writes to stderr.
log = logging.getLogger("study-buddy")

NOTES_FILE = Path(__file__).parent / "notes.json"  # MVP: a JSON file is our database

mcp = MCPServer("study-buddy")


def load_notes() -> list[dict]:
    return json.loads(NOTES_FILE.read_text(encoding="utf-8")) if NOTES_FILE.exists() else []


def save_notes(notes: list[dict]) -> None:
    NOTES_FILE.write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8")


# The SDK builds the tool's inputSchema from the type hints, and its description
# from the docstring. Both are what the model reads, so write them for the model.
@mcp.tool()
def add_note(title: str, body: str) -> dict:
    """Save a short study note to the user's knowledge library."""
    notes = load_notes()
    note = {"id": max((n["id"] for n in notes), default=0) + 1, "title": title, "body": body}
    notes.append(note)
    save_notes(notes)
    log.info("saved note %s", note["id"])
    # A bare `dict` hint gives no outputSchema, so this is sent only as JSON text.
    # A precise hint (list[dict], a TypedDict, a Pydantic model) also gets structuredContent.
    return note


@mcp.tool()
def search_notes(query: str) -> list[dict]:
    """Find study notes whose title or body contains the query (case-insensitive)."""
    q = query.lower()
    hits = [n for n in load_notes() if q in n["title"].lower() or q in n["body"].lower()]
    if not hits:
        # ToolError = "the model could fix this": it becomes isError: true with this text,
        # so the model can read it and try again. Any other exception is hidden from the model.
        raise ToolError(f"No notes match {query!r}. Try a shorter or different keyword.")
    return hits


# ---------------------------------------------------------------- Phase 2: resources
# Resources are read-only data addressed by URI. The client/user decides when to read
# them (e.g. attaching one as context); the model can't call them like tools.


def find_note(note_id: str) -> dict | None:
    return next((n for n in load_notes() if str(n["id"]) == note_id), None)


@mcp.resource("notes://index", mime_type="application/json")
def notes_index() -> list[dict]:
    """List of all study notes (id and title only). Read notes://{id} for the full text."""
    return [{"id": n["id"], "title": n["title"]} for n in load_notes()]


# A URI with a {placeholder} becomes a resource *template*: it's listed under
# resources/templates/list, not resources/list. Placeholder name must equal the param name.
@mcp.resource("notes://{note_id}", mime_type="text/markdown")
def read_note(note_id: str) -> str:  # URI parts always arrive as strings
    """One study note as Markdown."""
    note = find_note(note_id)
    if note is None:
        # Becomes a JSON-RPC error (-32602), not a result: resources have no isError.
        raise ResourceNotFoundError(f"No note with id {note_id}")
    return f"# {note['title']}\n\n{note['body']}"


# ---------------------------------------------------------------- Phase 2: prompts
# Prompts are reusable message templates the *user* picks (slash commands in Claude Code).
# The server only builds the messages; the client sends them to the model.


@mcp.prompt(title="Summarize a topic")
def summarize_topic(topic: str) -> str:
    """Summarize everything in my study notes about a topic."""
    # Returning a str = a single user message. The model can still call our tools.
    return (
        f"Use the search_notes tool to find my study notes about '{topic}'. "
        "Summarize them in at most 5 bullet points, then list anything that looks "
        "contradictory or missing."
    )


@mcp.prompt(title="Make flashcards")
def make_flashcards(note_id: str, count: str = "5") -> list[Message]:
    """Turn one study note into question/answer flashcards."""
    # Prompt arguments are always flat strings on the wire (no JSON Schema), hence count: str.
    note = find_note(note_id)
    if note is None:
        raise ValueError(f"No note with id {note_id}")
    return [
        # Embed the note as a resource instead of pasting text: the client knows where it came from.
        UserMessage(
            EmbeddedResource(
                type="resource",
                resource=TextResourceContents(
                    uri=f"notes://{note_id}",
                    mime_type="text/markdown",
                    text=f"# {note['title']}\n\n{note['body']}",
                ),
            )
        ),
        UserMessage(f"Write {count} flashcards from this note, as 'Q: ... / A: ...' pairs."),
    ]


# ---------------------------------------------------------------- Phase 3: elicitation
# Elicitation = the server asks the *user* a question in the middle of a tool call.
# `Annotated[T, Resolve(fn)]` marks a parameter the SDK fills in itself (it's hidden from
# the tool's inputSchema). If `fn` returns Elicit(...), the SDK asks the user first:
#   - 2026-07-28 clients: tools/call returns "input required"; the client asks the user and
#     calls the same tool again with the answer (stateless, no server→client request).
#   - legacy clients: the server sends an elicitation/create request back to the client.
# The tool body below only runs once the answer is in, so it never acts before the user agrees.
# The answer schema must be flat: str / int / float / bool / string enums only.


class ConfirmDelete(BaseModel):
    ok: bool = Field(description="Yes, delete this note")


def ask_delete(note_id: str) -> ConfirmDelete | Elicit[ConfirmDelete]:
    # Resolver parameters are matched to the tool's arguments by name.
    note = find_note(note_id)
    if note is None:
        return ConfirmDelete(ok=False)  # nothing to delete: don't bother the user
    return Elicit(f"Delete note {note_id} \"{note['title']}\"? This can't be undone.", ConfirmDelete)


@mcp.tool()
def delete_note(
    note_id: str,
    # ElicitationResult[T] lets us branch on accept/decline/cancel. A bare ConfirmDelete
    # here would make the SDK abort the whole call when the user declines.
    confirm: Annotated[ElicitationResult[ConfirmDelete], Resolve(ask_delete)],
) -> str:
    """Delete a study note. The user is asked to confirm first."""
    notes = load_notes()
    if not any(str(n["id"]) == note_id for n in notes):
        raise ToolError(f"No note with id {note_id}. Read notes://index for valid ids.")
    if not (isinstance(confirm, AcceptedElicitation) and confirm.data.ok):
        return f"The user did not confirm. Note {note_id} was kept."
    save_notes([n for n in notes if str(n["id"]) != note_id])
    return f"Deleted note {note_id}."


class QuizAnswer(BaseModel):
    answer: str = Field(description="Your answer, in your own words")


def ask_quiz_question(note_id: str) -> Elicit[QuizAnswer]:
    note = find_note(note_id)
    if note is None:
        raise ToolError(f"No note with id {note_id}. Read notes://index for valid ids.")
    return Elicit(f"Quiz time! What do you remember about \"{note['title']}\"?", QuizAnswer)


@mcp.tool()
def quiz_me(
    note_id: str,
    reply: Annotated[ElicitationResult[QuizAnswer], Resolve(ask_quiz_question)],
) -> str:
    """Quiz the user on one study note: asks them a question, then returns their answer
    together with the note so you can grade it and give feedback."""
    # Takes note_id instead of picking a random note: on 2026 clients the tool runs twice
    # (ask, then answer), so a random pick would differ between the two calls.
    note = find_note(note_id)
    if not isinstance(reply, AcceptedElicitation):
        return "The user skipped the quiz question."
    # Grading is left to the calling model: it's already in the loop and is good at this.
    return (
        f"User's answer: {reply.data.answer}\n\n"
        f"Reference note \"{note['title']}\":\n{note['body']}\n\n"
        "Grade the answer (correct / partly / wrong) and explain what was missed."
    )


# ---------------------------------------------------------------- Phase 3: sampling
# Sampling = the server borrows the *client's* LLM, so it needs no API key of its own.
# DEPRECATED as of spec 2026-07-28 (kept >= 12 months): the docs say to call your LLM
# provider's API directly instead. Kept in its own tool so clients without sampling
# support only lose this one feature.


def tag_request(note_id: str) -> Sample:
    note = find_note(note_id)
    if note is None:
        raise ToolError(f"No note with id {note_id}. Read notes://index for valid ids.")
    prompt = (
        "Suggest 3 short lowercase tags for this study note. "
        f"Reply with the tags only, comma-separated.\n\n# {note['title']}\n{note['body']}"
    )
    return Sample(
        [SamplingMessage(role="user", content=TextContent(type="text", text=prompt))],
        max_tokens=50,
    )


@mcp.tool()
def suggest_tags(
    note_id: str,
    reply: Annotated[CreateMessageResult, Resolve(tag_request)],
) -> list[str]:
    """Ask the client's LLM to suggest tags for a note, and save them on the note."""
    text = reply.content.text if isinstance(reply.content, TextContent) else ""
    tags = [t.strip().lower() for t in text.split(",") if t.strip()][:3]
    notes = load_notes()
    for n in notes:
        if str(n["id"]) == note_id:
            n["tags"] = tags
    save_notes(notes)
    return tags


# Roots (client tells the server which folders it may touch) are skipped: deprecated as of
# 2026-07-28, and the docs' replacement is plain path arguments. Our store is one JSON file.


# ---------------------------------------------------------------- Phase 4: progress
# A `ctx: Context` parameter gives the tool access to the current request. The SDK finds it
# by its type hint and hides it from inputSchema, like a Resolve parameter.


@mcp.tool()
async def reindex_notes(ctx: Context) -> str:
    """Clean up all notes (trim whitespace, add missing fields). Reports progress."""
    notes = load_notes()
    for i, note in enumerate(notes, start=1):
        note["title"], note["body"] = note["title"].strip(), note["body"].strip()
        note.setdefault("tags", [])
        await anyio.sleep(0.5)  # MVP: pretend each note is slow work, so progress is visible
        # Sends notifications/progress, but only if the client attached a progressToken to
        # this call; otherwise it's a no-op. total=None would mean "unknown length".
        await ctx.report_progress(i, len(notes), f"note {note['id']}: {note['title']}")
    save_notes(notes)
    return f"Reindexed {len(notes)} notes."


# ---------------------------------------------------------------- Phase 4: completion
# completion/complete = autocomplete for *prompt arguments* and *resource template params*
# (not tool arguments: those are filled in by the model). One handler serves them all; it
# gets what's being completed (ref), the argument name + partial value, and earlier arguments.


@mcp.completion()
async def complete(
    ref: PromptReference | ResourceTemplateReference,
    argument: CompletionArgument,
    context: CompletionContext | None,
) -> Completion | None:
    notes = load_notes()
    if argument.name == "note_id":  # make_flashcards(note_id) and notes://{note_id}
        ids = [str(n["id"]) for n in notes if str(n["id"]).startswith(argument.value)]
        return Completion(values=ids[:100], total=len(ids), has_more=len(ids) > 100)
    if argument.name == "topic":  # summarize_topic(topic): suggest words from note titles
        words = sorted({w.lower() for n in notes for w in n["title"].split()})
        hits = [w for w in words if w.startswith(argument.value.lower())]
        return Completion(values=hits[:100], total=len(hits), has_more=len(hits) > 100)
    return None  # nothing to suggest for this argument


# Logging (notifications/message) is skipped: deprecated as of 2026-07-28 with no in-protocol
# replacement. Server logs go to stderr via the `logging` module, which every client can show.


if __name__ == "__main__":
    import sys

    # The guard matters: `mcp dev` / `mcp run` import this file and call run() themselves.
    if "--http" in sys.argv:
        # Phase 5: same server, different transport. It's now a long-running web server
        # (Starlette + uvicorn) that many clients can reach at http://127.0.0.1:8000/mcp,
        # instead of a subprocess owned by one client.
        mcp.run(transport="streamable-http", port=8000)  # MVP: fixed port, localhost only
    else:
        mcp.run()  # default transport is stdio
