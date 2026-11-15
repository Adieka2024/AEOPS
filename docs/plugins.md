# Writing a plugin

A plugin is **one folder**: `manifest.yaml` plus an adapter. Put it under `backend/src/aeops/plugins/`
(built-in) or in a directory listed in `PLUGIN_DIRS` (operator-trusted: discovery imports its code).
No edit to `app.py`, `core/` or the API is needed. See `plugins/ci/` for a complete small example.

```yaml
name: myplugin
version: 0.1.0
description: "what it diagnoses and fixes"
adapter: aeops.plugins.myplugin.adapter:MyAdapter    # external dirs: adapter:MyAdapter (adapter.py in the folder)
keywords: [words, that, route, here]
exclude_keywords: []          # never selected if any of these match (avoids routing overlap)
required_credentials: []      # runs are blocked until set
optional_credentials: []      # for example a token only needed for the API mode
permissions_requested: [read:thing, write:thing.change]
default_order: 10
```

## Adapter contract (`plugins/base.py`)
| Method | Must |
|---|---|
| `diagnose(ctx, state)` | read only; return `Diagnosis` (`healthy=True` ends the run) |
| `fingerprint(ctx, state)` | stable hash of everything the fix depends on; used for the stale-diagnosis recheck and commit-time validation |
| `propose(ctx, diagnosis)` | return a `Proposal` with `revert_action` (or `revertible=False`) and `permissions` (`write:*` it needs), or `None`; may raise `ProposalRefused` |
| `execute(ctx, proposal)` | call `ctx.require_approval("execute")` first, then change the system |
| `verify(ctx, proposal)` | re-read the system and report `passed` |
| `revert(ctx, proposal)` | call `ctx.require_approval("revert")`, then apply the stored inverse |
| optional `tools()` | `ToolSpec` list shown in the UI/API (declarative) |
| optional `validate(ctx)` | read-only connection check; return `ValidationResult(ok, detail)`; report the error TYPE only |
| optional `resources(target)` | resources touched, so parallel stages never share one |

## Lifecycle and permissions
`available -> needs_credentials -> needs_permissions -> needs_validation -> ready -> active`
(admin only). The framework checks the grants before diagnose (`read:*`), at propose and at execute
and revert (`write:*` of the proposal, or all of the manifest's if it lists none). Revoking a grant
or deactivating a plugin while an approval card is open voids that approval. **A grant limits what
AEOps will run; it does not limit the credential.** Use a least-privilege credential as well
(read-only IAM/Postgres role for diagnosis, a fine-grained GitHub token).

## Catalogue
**github** - target `{repo, deliver?, pr_repo?, pr_base?}`. Runs pytest in `artifacts/<thread>/workspace`
(a sandboxed copy without symlinks or secret files), chooses the culprit file, asks the model for a JSON
patch (guardrails: no tests/protected paths, 80 lines max, no secrets). Revert restores the original.
`deliver=branch` also commits to a new local branch (hooks disabled); `deliver=pr` opens a **draft**
pull request over REST after the tests pass on the copy (needs `GITHUB_TOKEN` with Contents and Pull
requests read+write; the remote must have your local HEAD; the working tree must have no uncommitted changes to tracked files). Revert closes the PR and deletes the
branch, and refuses if the PR was merged. Writes `fix.patch`, which stays after the workspace is deleted.

**ci** - target `{repo, ci_run | ci_repo[,ci_run_id] | ci_log | ci_log_text, ...}`. Reads the failed job log
(GitHub API with optional `GITHUB_TOKEN`, a local file under `ALLOWED_REPO_ROOTS`, or pasted text),
classifies the failed step (pytest, syntax, dependency, workflow, timeout, permissions, lint), checks
the run's commit against your checkout, and only proposes when the failure **reproduces locally**.
Only pytest/syntax failures are fixable; the rest get advice and no action. Same delivery options as github.

**aws** - target `{instance_id, region?, expected_ingress?: {group_id, port, cidr}}`; credentials
`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`. Actions: start instance (undo: stop), restore ingress rule
(undo: revoke; world-open is high risk), reboot when an alarm on that instance fires (`not_revertible`).
Terminate is never offered.

**database** - target `{query?}`; credential `DB_DSN` (PostgreSQL). Diagnoses blocking sessions and
sequential scans in `EXPLAIN` of one SELECT (read-only session). Actions: create index (undo: drop it),
cancel the blocking statement (`not_revertible`; works for running statements, not idle-in-transaction).
