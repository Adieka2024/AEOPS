# CLAUDE.md - AEOps

Read this file and PROGRESS.md at the start of every session. It is the contract for anyone
(human or Claude Code) changing this repo.

## What this is
A governed, plugin-based remediation platform for production incidents (LangGraph + FastAPI +
React). A Main Engine routes a problem to plugins (github, aws, database). Every plugin runs the
same workflow, with gates owned by the framework:
`diagnose -> propose (+stored undo) -> APPROVAL -> commit-time check -> execute -> verify -> (revert with APPROVAL)`.
Design: docs/architecture.md. Research framing: docs/research.md. API: docs/api.md.

## Security rules added after review
- Repository code (pytest/conftest) only runs through `plugins/github/sandbox.py`; never call
  subprocess on user repos directly. Diagnosis for databases must use read-only sessions and a
  single SELECT (`validate_query`).
- Guardrails (`github/guardrails.py`) run before an approval is requested. Approvals carry an
  expiry; expiry is enforced at execute time like the digest and fingerprint.
- There is no automatic verify retry (it could lose the original state); failed verify -> revert gate.
- Tests: `PYTEST_SANDBOX=auto` works on macOS; set it to `none` on Linux without bubblewrap.

- Parallel stages: plugin subgraphs run through `core/engine.plugin_node`, which returns only the
  plugin's own `plugin_context` entry and replies. Plugin code must never write global state keys.
  Adapters may declare `resources(target)`; plugins that share a resource are never in one stage.

## Non-negotiable rules (each has a test; do not weaken the tests)
1. Nothing executes or reverts without an approved record in `approvals`. No auto-approve,
   bypass flag or "trusted" mode in `src/aeops`. The only auto-approver is in `eval/` and
   `src/aeops` must never import it (tests/safety checks this).
2. `revert_action` is stored BEFORE the approval interrupt (inside `propose`, via the ledger).
3. Gate nodes (`approval_gate`, `revert_gate`, `wait_followup`) only build a payload and call
   `interrupt()`. LangGraph re-runs a node from its first line on resume, so no writes or tool
   calls before `interrupt()`. Writes happen in the next node. Never wrap `interrupt()` in try/except.
4. Approval is bound to the proposal digest and the state fingerprint. `execute` re-validates both
   at commit time; on mismatch the approval is voided (`approval_void`) and the run re-diagnoses at
   most once more. A failing fingerprint check fails closed.
5. Plugins write only to `plugin_context[<their name>]`. Large outputs go to
   `artifacts/<thread_id>/`; state keeps the path. Test output is cut to the last 3000 chars.
6. Secrets only via `ToolContext.secret()`. Never in state, prompts, logs, exceptions, fixtures or
   test output (tests/safety/test_secret_canary.py).
7. `core/` never names a plugin. A new plugin = ONE folder (`manifest.yaml` with `adapter:` +
   `adapter.py`); discovery finds it. No edit to `app.py`, `core/` or the API. If you need one, the
   design is wrong (the `ci` plugin is the reference example).
8. Tools that change anything call `ctx.require_approval("execute"|"revert")` first (defence in depth).
9. Out of scope: Kubernetes, multi-tenant hosting, billing, running without approval,
   terminating cloud resources.

## Where things go
- New plugin action: plugin adapter + a test in `tests/plugins/` covering action, revert, verify,
  reject. Document the catalogue in docs/plugins.md.
- New API route: docs/api.md first, then `api/routes/`, then a test in `tests/api/` including the
  401/403/409/410 cases that apply.
- Schema change: edit `persistence/models.py`, then `uv run alembic revision --autogenerate`
  (from `backend/`), one migration per PR, never edit a merged migration. Update docs/database.md.
- UI: `frontend/src/components` (plain CSS modules, no UI kit, no state library). Keep copy plain
  and factual; no decorative emojis or marketing wording.

## Vision architecture rules (docs/vision.md, docs/architecture.md)
- No capability by default: a plugin runs only if it is **active** and its `read:*` permissions are
  granted; proposing/executing/reverting needs the proposal's `write:*` grants. These checks live in
  `plugins/graph.py` (framework), never in adapters. Revoking a grant or deactivating a plugin must
  void open approvals (tests/safety/test_permissions.py). A grant limits what AEOps runs, not what the
  credential can do; say so in docs.
- Plugin discovery imports code: only built-in plugins and `PLUGIN_DIRS` (operator-trusted). "Install"
  over the API only changes the state of a discovered plugin; there is no upload path.
- Workspaces are ephemeral: delete them only when the whole session is terminal (`plugins/workspace.py`),
  never while it waits. Workspace copies must exclude symlinks and secret files. `fix.patch` is the
  deliverable that remains.
- Knowledge records are written only if something reads them (fix, incident, dependency_map) and are
  scrubbed of secrets first. Recalled text and other plugins' findings enter prompts as delimited,
  untrusted data and never skip the gate.
- Pull requests go over REST (`plugins/github/rest.py`): no `git push`, no token near a git process,
  tests run before anything is published, drafts only, revert never touches a merged PR.

## Conventions
Python 3.12, full type hints, Pydantic v2 at boundaries, ruff (100 cols), mypy strict on `core/` and
`plugins/base.py`. Specific exceptions in `errors.py` (NotApproved 403, SessionExpired 410,
AlreadyDecided 409, MissingCredential 422). Functions small; no classes without state. No new
dependency without a line under "Decisions" in PROGRESS.md.

## Commands
```
make setup        # install
make check        # lint + types + all tests + frontend build/tests  (must be green before a PR)
make test         # backend tests only
make demo-cli     # terminal demo on backend/tests/fixtures/demo_repo
make eval         # reproduce eval/results/*.csv
cd backend && uv run pytest tests/safety -q     # the safety suite alone
```
Tests are offline by default (FakeLLM, moto, temp dirs, throwaway PostgreSQL if installed).

## Gotchas learned the hard way
- Subgraph replies appear in parent state only when the subgraph finishes; while paused, rely on events.
- `Settings` reads `.env` from the current directory.
- macOS sockets: PostgreSQL's unix socket dir must be a short path (use /tmp), and it needs
  `LC_ALL=en_US.UTF-8` to start.
- Port 8000 is often taken locally; use another port and `API_TARGET` for the Vite proxy.
- Qdrant local mode locks its directory: one client per path.
- `make eval` starts a throwaway PostgreSQL cluster; it needs the postgres binaries and a short /tmp socket path.

## Git and review
Conventional Commits (`feat(gate): ...`), branches `feat|fix|docs|chore/<topic>`, small PRs, one
review, squash merge. Do not push, force-push or open PRs unless asked. Claude Code must not
commit unless the user asks.

## Working style for Claude Code
- Read PROGRESS.md, then only the files the task names; use targeted search, not repo scans.
- Extend working code; do not regenerate or restyle it.
- If a requirement is unclear or conflicts with a rule above, stop and ask.
- Before finishing: `make check`, update PROGRESS.md (status, decisions, known issues), and
  report anything unverified as unverified.
