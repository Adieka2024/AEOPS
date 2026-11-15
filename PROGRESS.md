# PROGRESS

Last updated: 2026-11-15

## What exists (see docs/architecture.md for the vision-to-code map)
Engine, shared workflow and gates, commit-time validation, plugins **github, ci, aws, database**, plugin
lifecycle (install -> credentials -> permissions -> validate -> activate) with trusted discovery and
framework-enforced permissions, ephemeral workspaces, knowledge records (fix, incident, dependency map),
findings passed between plugin stages, branch and draft-PR delivery, SQLite persistence + audit, REST +
WebSocket API, React UI, CLI, secret providers (Vault / encrypted file / env), evaluation harness.

## Verification state (be honest in the report)
- Verified here: offline test suite (`make check`), sandbox on macOS, real local git, real PostgreSQL 18, moto for AWS, the UI by hand in a browser (desktop width), evaluation numbers unchanged after every stage.
- NOT verified: the live GitHub API (CI log fetch and the PR flow use mocks written from the REST docs; API version header `2026-03-10` is taken from the docs), a real LLM, a real Vault server, real AWS, Docker/Compose, Linux `bwrap` sandbox, CI on a remote (there is no remote), fastembed.

## Decisions (newest first)
- Plugins are discovered from folders; adding one needs no edit elsewhere. Programmatic `register()` is a trusted path that grants everything; the API lifecycle is strict; `BOOTSTRAP_PLUGINS` seeds active plugins on first start; the CLI activates all.
- Permission checks are enforced by the framework and re-checked at execute/revert; revoke/deactivate voids open approvals. A grant is not a credential limit.
- Workspaces are deleted when a session is terminal (never while waiting); `fix.patch` and logs stay; copies exclude symlinks and secret files.
- PRs go over REST only (no git push, token never near git); tests run before publishing; drafts only; merged PRs are never reverted.
- No automatic verify retries; failed verify -> revert gate. Approvals are bound to digest + fingerprint + expiry + plugin status + grant.
- Approval stays mandatory for every action (stricter than the vision's "dangerous only").

## Not done
Real root-cause correlation across logs/metrics/traces; Kubernetes, GitLab, Azure, GCP, Terraform, Jenkins, Mongo/Redis, Datadog, Slack, security and docs plugins; architecture summaries and service relationships in the knowledge layer; static analysis / security scans in validation; a marketplace; Playwright end-to-end; automatic artifact retention; per-user authorisation.

## Known issues
- No per-user or per-resource authorisation: any logged-in user can aim a plugin at anything its credentials and the allowed roots reach. No login rate limiting; no JWT revocation (12 h); the UI token is in localStorage; WebSocket token is in the URL.
- A failed execute still offers a revert (for AWS "start" that means stopping an instance that may have been running).
- AWS verify after a reboot fails if the alarm has not cleared yet; the keyword router over-selects on ambiguous words.
- `deliver=branch` and `deliver=pr` refuse a working tree with uncommitted changes to tracked files (and re-check at execution), so what is published equals the approved diff. Git operations honour the repository's `.git/config` (hooks, fsmonitor and attributes are disabled; custom filters are not).
- A deactivated or de-permissioned plugin cannot revert either (fail closed): if that happens after an execute, the change stays applied and must be undone by hand. Deliberate trade-off.
- The ci plugin treats a non-zero local pytest exit as reproduction; when both logs list failing test ids they must overlap, otherwise it refuses. Syntax errors have no ids and rely on the non-zero exit.
- Permission grants only ever narrow on restart (a renamed permission loses its grant); the old-vocabulary translation happened once, in the migration, for built-in plugins only.
- Full original file content is kept as the revert action (large data in state). Recalled knowledge saves scrubbed user text.
- Second parallel approval clicked immediately returns 409; the WebSocket re-emits pending approval events after each decision.
- Evidence files (logs, `fix.patch`) are kept indefinitely.
- Three early local commits lack the Co-Authored-By trailer.
