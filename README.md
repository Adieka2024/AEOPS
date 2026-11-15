# AEOps

**Governed automation for production incidents.** AEOps takes a problem in plain English
("the orders query is slow", "my EC2 instance is down", "tests fail after my change"), diagnoses it
with read-only tools, proposes one concrete fix together with its undo, and changes **nothing**
until a person approves that exact action. After approval it re-checks that the world still matches
what the person saw, executes, verifies, and offers a revert (which also needs approval).

BE Information Technology final-year project, PICT Pune, 2026-27. Guide: Mrs. Sumitra A. Jakhete.
Team: Parikshit Desai, Harsh Pawar, Ayush Dongre, Aditya Ekande.

## The problem it addresses

On-call engineers lose time on repetitive fixes (restart, re-add a rule, add an index), yet teams
do not let an autonomous agent touch production. Existing tools either only *suggest* (the human
still does everything) or *act* with coarse, one-off permission. AEOps sits between the two and is
built around three properties that are enforced in code and measured by tests:

1. **Nothing runs without an approved record**, for every action and every revert, at every risk level.
2. **Approval is bound to what was shown.** It covers a digest of the exact proposal and a
   fingerprint of the system state. If either changes between "card shown" and "button clicked",
   the approval is voided and a fresh one is required (*commit-time validation*).
3. **The undo is stored before the question is asked.** If no safe undo exists the card says
   `not_revertible` instead of hiding it.

The research framing, related work and evaluation method are in [docs/research.md](docs/research.md).

## How it works

```
user (CLI / React UI) -> FastAPI (REST + WebSocket) -> Main Engine (LangGraph)
   Main Engine: knowledge recall -> router -> planner -> dispatch -> plugin subgraph
   Plugin subgraph (same for every plugin, gates owned by the framework):
     preflight -> diagnose -> [followup] -> propose -> APPROVAL GATE -> record decision
       -> commit-time check -> execute -> verify -> [revert gate -> record -> revert]
```

Plugins implement six small methods (`diagnose, fingerprint, propose, execute, verify, revert`).
They cannot build their own approval step. Full diagrams: [docs/architecture.md](docs/architecture.md).

| Plugin | Diagnoses | Actions (each with a stored undo) |
|---|---|---|
| github | runs pytest in a sandboxed throwaway copy of the repo | patch one file (undo: restore original); optionally commit it to a local branch or open a **draft pull request** (undo: close it) |
| ci | reads a failed GitHub Actions run (API or log file), reproduces it locally | same as github, for reproducible pytest/syntax failures; other failures get advice only |
| aws | EC2 state, CloudWatch alarms, one security-group rule | start instance (stop), restore ingress rule (revoke), reboot (`not_revertible`). Terminate is never offered |
| database | blocking sessions, sequential scans of a named query (PostgreSQL) | create index (drop it), cancel blocking statement (`not_revertible`) |

## Quick start (offline, no API key needed)

Requirements: macOS or Linux, [uv](https://docs.astral.sh/uv/), Node 20+.

```bash
make setup        # backend (uv, Python 3.12) and frontend (npm)
make check        # ruff, mypy, pytest, frontend build and tests
make demo-cli     # fixes the planted bug in the demo repo from the terminal
```

Run the web app (two terminals):

```bash
cd backend && BOOTSTRAP_PLUGINS=github APP_ENV=dev ADMIN_PASSWORD=choose-one JWT_SECRET=$(openssl rand -hex 32) \
  ALLOWED_REPO_ROOTS=$PWD/tests/fixtures uv run uvicorn aeops.api.main:create_app --factory --port 8000
cd frontend && npm run dev          # http://localhost:5173, proxies /api to :8000
```

Create logins for teammates (there is no sign-up page; the admin account comes from the environment):

```bash
cd backend && uv run aeops create-user alice            # prompts for a password
cd backend && uv run aeops create-user bob --admin
```

If port 8000 is taken, start the API on another port and run the frontend with
`API_TARGET=http://localhost:<port> npm run dev`. Sign in as `admin` with the password you set.
In the Session page give a repository path (for example `backend/tests/fixtures/demo_repo`) and
describe the problem. Without an API key a deterministic fake model is used; it only knows the demo
bug. Set `LLM_PROVIDER=anthropic` (or `openai`) plus the key in `.env` to use a real model.

Reproduce the evaluation: `make eval` (writes `eval/results/*.csv`).

## Plugin lifecycle (nothing is active by default)

A plugin must be **installed -> given credentials -> granted permissions -> validated -> activated**
(Plugins page, admin only). Permissions are `read:*` (diagnose) and `write:*` (actions); AEOps will
only run what is granted, and revoking a grant or deactivating a plugin voids any open approval. A
grant does not limit the credential itself: give each plugin least-privilege credentials too.
Plugins are discovered from folders (`manifest.yaml` + adapter) in the package and in `PLUGIN_DIRS`
(trusted directories only). For a quick local start set `BOOTSTRAP_PLUGINS=github` (or `github,ci`);
the CLI activates every plugin because it runs as you.

## GitHub Actions and pull requests

```bash
# a failed CI run (needs the GITHUB_TOKEN credential on the ci plugin; read access is enough)
target = {"repo": "/path/to/checkout", "ci_run": "https://github.com/OWNER/REPO/actions/runs/123"}
# or offline: {"repo": ..., "ci_log": "/path/to/job.log"}  (path must be under ALLOWED_REPO_ROOTS)
# deliver as a draft PR (token needs Contents and Pull requests read+write): add
#   "deliver": "pr", "pr_repo": "OWNER/REPO"
```
The failure must reproduce locally at the run's commit, otherwise no fix is proposed. Not verified
against the live GitHub API (no token or failed run was available); the client is tested against a
mock written from GitHub's REST docs.

## Delivery and parallel stages

- `target.deliver = "branch"` (GitHub): after approval the fix is also committed to a new branch
  `aeops/<session>` in your repository (your checkout and working tree are untouched, repository git
  hooks are never run). Reverting deletes the branch. Opening a pull request is not built; push
  the branch and open it yourself.
- `target.parallel = true`: when a problem needs several plugins, independent ones run at the same
  time and each shows its own approval card; plugins that declare the same resource (a repo, an
  instance, a table) are run one after another. Default is one plugin at a time.
- High-risk actions (those that cannot be undone) need a typed confirmation code on the card.

## Configuration

Copy `.env.example` to `.env`. Never commit `.env`. Important keys: `LLM_PROVIDER`,
`LLM_SMALL_MODEL`, `LLM_LARGE_MODEL`, `JWT_SECRET`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`,
`DATABASE_URL`, `CHECKPOINT_PATH`, `QDRANT_PATH`, `SECRET_PROVIDER` (`env` or `vault`),
`VAULT_ADDR`, `VAULT_TOKEN`, `SESSION_TTL_HOURS`. Plugin credentials are entered on the Plugins page
(admin only) and go to the secret provider; they are never returned by the API.

## Security defaults (read before exposing the API)

- `APP_ENV` defaults to `production`: the API refuses to start with the default `JWT_SECRET` or
  `ADMIN_PASSWORD`, refuses repository paths outside `ALLOWED_REPO_ROOTS`, and refuses to store
  plugin credentials in memory (use `SECRET_PROVIDER=file` with a Fernet `SECRETS_KEY`, or `vault`).
  Set `APP_ENV=dev` only on your own machine.
- The GitHub plugin runs a repository's tests, which is arbitrary code. `PYTEST_SANDBOX=auto`
  runs them with no network, no writes outside the workspace, no access to `~/.ssh` and a scrubbed
  environment (macOS `sandbox-exec`, verified; Linux `bwrap`, written but NOT verified here) and
  fails closed if no sandbox exists. `PYTEST_SANDBOX=none` is an explicit opt-in for trusted repos
  (CI uses it).
- Approvals expire after `APPROVAL_TTL_MINUTES` (default 60) and are then void. Patches that touch
  tests, protected paths (workflows, lockfiles, pyproject), exceed 80 changed lines or add secrets
  are refused before a human is asked. Recalled past fixes are off unless `KNOWLEDGE_ENABLED=true`.

## Repository layout

```
backend/src/aeops/
  core/         state, intent, router, planner, engine        (never names a plugin)
  plugins/      base.py contracts, graph.py shared workflow + gates, context.py ToolContext,
                registry.py (lifecycle state), discovery.py, workspace.py, ledger.py,
                github/ ci/ aws/ database/  (one folder each)
  persistence/  SQLAlchemy models, repos, sessions (TTL), SqliteSaver checkpointer
  api/          FastAPI app, routes, auth (bcrypt+JWT), runner, WebSocket hub
  llm/          small/large tiers, offline fake, small-tier router classifier
  knowledge/    Qdrant store of past verified fixes (suggestions only)
  secrets/      provider interface, env + Vault providers, log masking
backend/tests/  unit, integration, api, plugins, safety, fixtures/demo_repo
backend/alembic/  migrations
frontend/       React + Vite + TypeScript (no UI kit, no state library)
eval/           fault-injection evaluation (contains the only auto-approver)
docs/           architecture, api, database, plugins, research, evaluation
```

## Testing

`make check` runs everything. Notable suites:

- `tests/safety`: executors are spied on every path (approve, reject, revert, verify failure,
  recalled fix); a canary secret must not appear in prompts, logs, checkpoints, audit, events or API
  responses; `src/aeops` contains no auto-approve and never imports `eval/`.
- `tests/integration/test_persistence.py`: a run paused at an approval survives a process restart.
- `tests/plugins/test_database.py`: starts a throwaway PostgreSQL cluster (needs the `postgres`
  binaries; auto-skips if absent). `test_aws.py` uses moto.
- `pytest -m live` is reserved for tests against real services and is skipped by default.

## Status and limitations (honest list)

Done and tested: engine, shared plugin workflow, approval gate, commit-time validation, three
plugins, SQLite persistence + audit, REST + WebSocket API, React UI, secret providers, knowledge
recall, CLI, evaluation harness.
Not done or not verified: see `PROGRESS.md` ("Known issues"). Highlights: opening a GitHub PR and the long-term vision in docs/vision.md are future work; Vault is only tested against a fake client; the real-LLM path
and fastembed embeddings are untested here (no key / model download); no Playwright end-to-end test
(the UI flow was verified by hand in a browser at 375 px and 1280 px).

## Collaborating

Read [CLAUDE.md](CLAUDE.md) (rules for humans and for Claude Code) and
[CONTRIBUTING.md](CONTRIBUTING.md) before your first change. Current phase and owners are in
[PROGRESS.md](PROGRESS.md).
