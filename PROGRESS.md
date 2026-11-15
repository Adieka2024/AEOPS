# PROGRESS

Last updated: 2026-11-15

## Phase status
| Phase | Status |
|---|---|
| P0 Bootstrap | done |
| P1 State, registry, router | done |
| P2 Gate + plugin graph + engine | done (safety suite green) |
| P3 GitHub plugin + CLI | done (TC1-TC5 as tests/plugins/test_github.py) |
| P4 Persistence + audit | done (restart-resume test passes) |
| P5 API + WS | done (401/403/409/410 + WS tests) |
| P6 Web UI | done (Vitest 7 tests; manually verified in browser pane at 375px and 1280px incl. refresh while approval pending; Playwright e2e NOT written) |
| P7 Secrets | done (canary test; Vault verified only against a fake hvac client) |
| P8 Tiers + knowledge | done (hash embedder in tests; fastembed unverified) |
| P9-P13 | not started |

## Decisions
- 2026-11-15: uv + Python 3.12; embeddings behind an interface (fake in tests); Postgres tests behind a marker.
- build_plugin_graph lives in plugins/graph.py (not base.py) so base.py stays contracts-only for mypy.
- GitHub plugin edits a per-session workspace copy (artifacts/<thread>/workspace) and writes fix.patch; the user's checkout is never edited (PR mode deferred).
- Approval decisions are written by the framework's `record_*` node after the interrupt resumes (one write path).

## Known issues / not verified
- Docker daemon not running: Postgres/Vault/Qdrant-server paths are unverified.
