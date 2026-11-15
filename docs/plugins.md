# Plugins

A plugin is a folder with `manifest.yaml` and an adapter. The framework (`plugins/graph.py`) wraps
it in the shared workflow and owns the approval gates; the adapter cannot skip them.

## Adapter contract (plugins/base.py)
| Method | Must |
|---|---|
| `diagnose(ctx, state)` | read only; return `Diagnosis` (`healthy=True` ends the run) |
| `fingerprint(ctx, state)` | stable hash of everything the fix depends on; used for stale-diagnosis recheck and commit-time validation |
| `propose(ctx, diagnosis)` | return a `Proposal` with `revert_action` (or `revertible=False`) or `None` |
| `execute(ctx, proposal)` | call `ctx.require_approval("execute")` first, then change the system |
| `verify(ctx, proposal)` | re-read the system and report `passed` |
| `revert(ctx, proposal)` | call `ctx.require_approval("revert")`, then apply the stored inverse |

## Catalogue
**github** - target `{repo}`. Runs pytest in `artifacts/<thread>/workspace` (a copy; the checkout is never edited),
chooses the culprit file (imports and traceback; skips conftest/tests), asks the model for a JSON patch.
Revert restores the original file. Writes `fix.patch`.

**aws** - target `{instance_id, region?, expected_ingress?: {group_id, port, cidr}}`; credentials
`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`. Actions: start instance (undo: stop), restore ingress rule
(undo: revoke), reboot when an alarm fires (`not_revertible`). Terminate is never offered. In a real
account use a read-only IAM policy for diagnosis and a separate policy for the actions above.

**database** - target `{query?}`; credential `DB_DSN` (PostgreSQL). Diagnoses blocking sessions
(`pg_blocking_pids`) and sequential scans in `EXPLAIN` of the named query. Actions: create index
(undo: drop it), cancel the blocking statement (`not_revertible`; effective for a running statement,
not for an idle-in-transaction session). Use a read-only role for diagnosis in production.
