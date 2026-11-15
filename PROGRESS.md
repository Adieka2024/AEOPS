# PROGRESS

Last updated: 2026-11-15

## Phase status
| Phase | Status |
|---|---|
| P0 Bootstrap | done |
| P1 State, registry, router, intent, planner | done |
| P2 Gate, plugin graph, engine | done; safety suite green |
| P3 GitHub plugin, demo repo, CLI | done; TC1-TC5 in tests/plugins/test_github.py |
| P4 Persistence, audit | done; restart-while-waiting test passes |
| P5 API + WebSocket | done; 401/403/409/410 + WS tests |
| P6 Web UI | done; 7 Vitest tests; flow checked by hand in a browser at 375 and 1280 px incl. refresh with a pending approval |
| P7 Secrets | done; canary test; Vault tested only against a fake client |
| P8 LLM tiers + knowledge | done with HashEmbedder in tests |
| P9 AWS plugin | done on moto |
| P10 Database plugin | done; verified against a real local PostgreSQL 18 cluster |
| Commit-time validation (research contribution) | done; tests in tests/integration/test_engine.py |
| P11 Parallel stages, resource locks, branch delivery | done (tests/integration/test_parallel.py, test_github_branch.py); GitHub PR opening NOT done |
| P12 Evaluation | harness + 4-fault results done (docs/evaluation.md); SWE-bench subset and real-model runs NOT done |
| P13 Docker/deploy hardening | NOT done (no Docker daemon available during development) |

## Decisions (newest first)
- 2026-11-15: removed automatic verify retries (a retry reused stale diagnosis and could lose the original state); failed verify goes to the revert gate. Deviates from blueprint FR7 "limited retries" on purpose.
- 2026-11-15: database diagnosis uses read-only sessions and a single-SELECT validator (found by review: stacked statements in target.query could write before approval).
- 2026-11-15: approvals are bound to a proposal digest + state fingerprint, re-checked at execute (research contribution, docs/research.md).
- 2026-11-15: parallel stages deferred; multi-plugin plans run one plugin per stage in default order.
- 2026-11-15: build_plugin_graph lives in plugins/graph.py so base.py stays contracts-only for mypy.
- 2026-11-15: GitHub plugin edits a per-session workspace copy and writes fix.patch; the user's checkout is never edited.
- 2026-11-15: decisions are written by the framework's record node after resume (single write path).
- 2026-11-15: uv + Python 3.12; embeddings behind an interface (hash fake in tests); fastembed optional.

## Review fixes done (2026-11-15)
Sandboxed repo tests (macOS verified), repo allow-list, production config guard, encrypted file
secret store, no in-memory credential storage in production, approval expiry, patch guardrails,
recall off by default, UI restyled (sidebar, centred conversation, rounded composer; checked by hand at desktop and 375 px).
Later the same day: robust model-output parsing, typed confirmation for high-risk approvals, FR1-FR13
named tests (tests/test_requirements.py), scoped GitHub fingerprint, 10-fault evaluation with a false-void
metric, branch delivery (real git, hooks disabled), parallel stages with resource locks (engine, planner, API, CLI, UI).
Still NOT done: opening a GitHub PR, real Vault/Docker/real-LLM/real-AWS runs, Linux bwrap verification,
Playwright end-to-end, automatic workspace deletion, the long-term vision (docs/vision.md).

## Full-code review (2026-11-15) - fixed
A failing or raising `verify` now offers the revert (it used to abort the run with the change applied); a raising
`revert` is reported instead of crashing; AWS alarms are scoped to the target instance (an unrelated alarm used
to propose a reboot); opening a port to 0.0.0.0/0 is high risk; log masking no longer decrypts the secret file for
every log record; "don't fix, just diagnose" is no longer read as a fix request; `aeops create-user` added (there was
no way to create a non-admin login); sessions left "running" by a crash are reconciled at startup.

## Known issues / not verified (found in the review, NOT fixed)
- No per-user or per-resource authorisation: any logged-in user can point any plugin at any repo path under the allowed roots, any AWS instance or any table the plugin credentials can reach.
- No login rate limiting or lockout; no JWT revocation (12 h); WebSocket token is in the URL; the token is kept in localStorage.
- The admin password in the environment is only used when the admin row does not exist yet; changing it later has no effect.
- A failed *execute* still offers a revert, which for AWS "start" means stopping an instance that may have been running already. The card shows it, but it is a poor default.
- AWS verify after a reboot fails immediately if the alarm has not cleared yet (alarms lag); the keyword router over-selects plugins on ambiguous words (index, table, test, instance).
- `deliver=branch` commits the whole workspace copy of the file, which includes any uncommitted local edits to that file.
- The GitHub workspace copies the whole repository (including any .env or large files) under artifacts/ and nothing deletes it; no retention policy.
- Full original file content is stored in the ledger/checkpoint as the revert action (large data in state).
- Token usage in the audit log is cumulative per process, not per run. Recalled-fix store (off by default) saves raw user text.
- Second parallel approval clicked immediately returns 409; WebSocket re-emits still-pending approval events after each decision.
- Database revert drops the aeops-named index by name even if it pre-existed; blocker query text can appear on the card.
- Session `mode` is derived from per-plugin follow-ups; the global `mode` key is no longer written by plugins.
- Git operations for `deliver=branch` honour the repository's `.git/config` (hooks, fsmonitor and attributes are disabled, but custom filters are not): only use it on repositories you trust.
- Deciding a second parallel card while the first decision's run is still active returns 409; retry after the first run settles.
- Three local commits lack the Co-Authored-By trailer (history not rewritten).
- Scoped GitHub fingerprints resolve dotted, relative and src/-layout imports and always include the target file; dynamic imports (importlib, plugins loaded by name) are not followed.
- Not verified: real LLM path (no API key), fastembed model download, real Vault server, real AWS account, Docker Compose (no Docker daemon), Playwright end-to-end (not written).
- Fault coverage in eval is small (4 faults) and model-free; see docs/evaluation.md limits.
- GitHub plugin copies and runs pytest on a user-supplied path: only expose the API to trusted users, or add an allow-list of repo roots.
- JWT secret and admin password default to dev values: set them in `.env` for anything shared.
- Database `cancel` only helps for running statements, not idle-in-transaction sessions (documented in docs/plugins.md).

- Blueprint section 18 asks for a test named after each of FR1-FR13: NOT done (behaviour is covered by differently named tests).
- Repo is local only: no GitHub remote, no CI run, no branch protection.
- Commit-time validation has prior art (arXiv:2607.10487, abstract read only); see docs/research.md.

## Next steps (suggested owners in CONTRIBUTING.md)
1. Real-model runs and a SWE-bench Lite subset (needs an API key and budget).
2. Parallel stages with resource locks (design in docs/research.md section 7).
3. Docker Compose + production profile; Playwright happy path; CI on a Postgres service.
4. Literature review to finish docs/research.md section 3.
