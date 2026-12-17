# CLAUDE.md

## What this folder is

A **test playground** for learning new technologies and building quick MVPs. The goals are to **understand how a tech works**
and to **get a working prototype fast**.

## How to work with me here

### Learning comes first

- When we start on a new tech, **explain the core concepts briefly** before or while writing code: what it is, why it exists, and the mental model.
- Add short comments in the code for the _non-obvious_ parts: why something is done, not what the line does.
- When there are several ways to do something, name the idiomatic one, say why, and use it.
- Point out common gotchas and things that differ from what I might expect.
- Link to the official docs for anything worth reading more about. Check them for current APIs instead of relying on memory, since new tech changes fast.

### MVP mindset

- **Make it work first, then make it better.** Get the simplest end-to-end version running before adding features.
- Keep the scope small. Don't add auth, tests, CI, Docker, logging frameworks, or abstractions unless I ask or the experiment needs them.
- Prefer a few dependencies and the default tooling (the official CLI or starter template).
- Hardcoding config and using local or in-memory storage is fine. Mark shortcuts with `// MVP:` (or `# MVP:`) comments so they're easy to find later.
- After each meaningful step, tell me how to run it and what I should see.

### Don't over-engineer

- No speculative generality, premature abstraction, or "enterprise" patterns.
- Small, readable files beat clever code.
- If something gets complicated, stop and check with me instead of piling on workarounds.

## Folder structure

**Each technology gets its own top-level directory.** All learning and MVP work for that tech lives inside it.

```
kowledge_library/
├── CLAUDE.md
├── <tech-name>/                 # one directory per technology, e.g. langgraph/, supabase/, htmx/
│   ├── README.md                # what the tech is, how to run things, what I learned
│   ├── NOTES.md                 # concepts, Q&A, gotchas, open questions
│   └── ...source...             # the MVP / experiments for this tech
└── ...
```

- Name directories after the tech in kebab-case, e.g. `langgraph`, `supabase`, `htmx`, `claude-agent-sdk`.
- Before creating a new directory, check whether one already exists for that tech and work inside it.
- If a tech ends up with several separate MVPs, put each in its own subfolder inside the tech's directory (e.g. `supabase/todo-app/`).
- Keep each tech directory self-contained, with its own dependencies (`package.json`, `requirements.txt` or `pyproject.toml`, a venv, etc.). Don't share dependencies between directories.
- Each tech's `README.md` should have:
  1. **Goal**: what I'm trying to learn or build with this tech
  2. **Run**: exact commands to set up and start it
  3. **Learnings**: key takeaways, gotchas, and what I'd do differently
- Each tech also gets a `NOTES.md`, created with the directory and linked from its `README.md`. It's my study notebook:
  - When I ask a concept question ("what is X", "why does Y exist", "how does Z work"), answer me, then add the explanation to `NOTES.md`. Don't wait for me to ask.
  - Organize it by topic (one `##` section per concept), not by date or question order. Update an existing section instead of adding a duplicate.
  - Keep it brief: short paragraphs, tables and diagrams, with links to the official docs.
  - Split: `README.md` = goal, how to run, learnings per step. `NOTES.md` = concepts and Q&A.

## Environment

- OS: **Windows 11**. Shells: PowerShell and Git Bash. Give commands that work on Windows, and note any differences from macOS/Linux.
- Python: use a per-project virtual environment (`python -m venv .venv`). Never install packages globally.
- Node: install dependencies locally per project.
- Secrets go in a `.env` file inside the tech's directory, with a `.env.example` committed alongside it. Never hardcode real API keys in source files.

## When an MVP wraps up

Update the tech's `README.md` with a short **Learnings** section: what worked, what was surprising, and whether the tech is worth using for real projects.
