# Hunter's Workshop

> In *Bloodborne*, the Hunter's Workshop is where hunters return between hunts to upgrade their weapons.
> This repo is mine: a place to pick up new technologies, take them apart, and come back sharper.

A playground for **learning how a technology works** and **getting a working prototype fast**. Each experiment is a small MVP, not production code.

## Workshop

| Tech | What I built | Status |
|---|---|---|
| [`mcp/`](mcp/) | **Study Buddy**: a notes and flashcards server for the Model Context Protocol. It starts as a hand-written JSON-RPC server, then uses the official SDK for tools, resources, prompts, elicitation, progress, completion and Streamable HTTP. | ✅ Done |

## How it's organized

Each technology gets its own self-contained folder with its own dependencies:

```
<tech-name>/
├── README.md   # Goal, how to run it, learnings
├── NOTES.md    # concepts and Q&A collected along the way
└── ...         # the MVP itself
```

Start with a tech's `README.md` to run it, and read its `NOTES.md` to understand it.

## Conventions

- Windows 11 first (PowerShell / Git Bash). Python uses a per-project venv (`uv`), Node installs locally.
- Shortcuts are marked with `MVP:` comments.
- Secrets go in a local `.env` (git-ignored); an `.env.example` shows what's needed.
