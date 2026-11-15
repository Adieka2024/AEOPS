# Contributing

Everything here is also true for Claude Code sessions: see CLAUDE.md for the rules.

## First hour
1. `make setup && make check` must pass on your machine (macOS/Linux; Windows via WSL).
2. Read README.md, CLAUDE.md, docs/architecture.md, then PROGRESS.md for the current state.
3. `make demo-cli` to see the whole flow once.

## Areas and suggested owners
| Area | Owner | Reviewer |
|---|---|---|
| core/ (engine, router, planner), knowledge, LLM tiers | Parikshit | Ayush |
| GitHub plugin, AWS plugin, evaluation | Harsh | Parikshit |
| Gate, persistence, sessions, secrets, Database plugin | Ayush | Harsh |
| Frontend, CLI, docs, CI | Aditya | Ayush |
Shared files (`plugins/graph.py`, `core/state.py`, `persistence/models.py`) are changed by their
owner or with the owner's review.

## Workflow
- Branch from `main`: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`. Rebase on `main` before review.
- Conventional Commits, present tense, under 72 chars. PRs under about 400 changed lines.
- PR template checklist: `make check`, new tests, safety boxes, docs updated.
- One migration per PR at most. If two PRs add one, the second regenerates after rebasing.
- Squash merge only; `main` stays green.

## Definition of done
Behaviour has tests; safety suite green; the one doc that owns the topic is updated;
PROGRESS.md updated; anything not verified is written down as such.

## Adding a plugin (the usual contribution)
1. `plugins/<name>/manifest.yaml` (name, keywords, required_credentials, default_order).
2. `adapter.py` implementing `diagnose, fingerprint, propose, execute, verify, revert`.
   `fingerprint` must change whenever the thing you are about to change has changed; execute and
   revert must call `ctx.require_approval(...)`; propose must supply `revert_action` or set
   `revertible=False`.
3. Register in `app.build_registry`. Tests in `tests/plugins/test_<name>.py`.
4. Add a fault scenario in `eval/run.py` if it can be injected offline.
