# CLAUDE.md - AEOps

## What this is
Governed, plugin-based agent platform (LangGraph). A Main Engine routes a problem to plugins
(github, aws, database). Each plugin: diagnose -> propose -> APPROVAL -> execute -> verify ->
(revert with APPROVAL). Design: docs/architecture.md.

## Non-negotiable rules
1. Nothing executes or reverts without an approved record. Never add auto-approve, bypass flags
   or "trusted" modes in src/aeops. The only auto-approver lives in eval/ and must never be
   importable from src/.
2. revert_action is stored BEFORE the approval interrupt.
3. Gate nodes: build payload + call interrupt() only. Nodes re-run from the top on resume, so no
   writes or tool calls before interrupt(). Never wrap interrupt() in a bare try/except.
4. Plugins write only to plugin_context[<their name>]. Large outputs go to artifacts/<thread_id>/;
   state keeps the path.
5. Secrets only via ToolContext.secret(). Never in state, prompts, logs, exceptions, fixtures.
6. Engine code never names a specific plugin. New plugin = folder + manifest.yaml + adapter.
7. Out of scope: Kubernetes, multi-tenant, billing, running without approval.

## Layout
backend/src/aeops/{core,plugins,persistence,api,llm,knowledge,secrets}, backend/tests,
frontend/src, eval/, docs/, infra/.

## Conventions
Python 3.12, full type hints, Pydantic v2 at boundaries, ruff, mypy strict on core/ and
plugins/base.py. Specific exceptions (NotApproved, SessionExpired, MissingCredential).

## Testing
Offline by default (FakeLLM, moto, temp dirs). Live tests: @pytest.mark.live. Safety suite
(tests/safety) must stay green. Commands: `make check`, `make test`.

## Git
Conventional Commits, one commit per phase locally. Do not push or open PRs unless asked.

## Working style
Read PROGRESS.md first. Extend, don't regenerate. Before finishing: make check, update PROGRESS.md.
