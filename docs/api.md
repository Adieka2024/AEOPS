# API

All routes under `/api`; JSON; JWT in `Authorization: Bearer`. WebSocket: `?token=`.

| Method and path | Role | Body | Returns |
|---|---|---|---|
| POST /auth/login | any | {username, password} | {token, role} |
| GET /health | none | | {status, vault, qdrant, db} |
| GET /plugins | user | | manifests + lifecycle `status` (available, needs_credentials, needs_permissions, needs_validation, ready, active), granted permissions, tools, credential names set |
| POST /plugins/{name}/install | admin | | plugin (status needs_credentials/needs_permissions) |
| PUT /plugins/{name}/credentials | admin | {key: value} | {set: [names]} (values never echoed); 409 before install |
| PUT /plugins/{name}/permissions | admin | {granted: [perm]} | plugin; only permissions the manifest requested; resets validation |
| POST /plugins/{name}/validate | admin | | plugin; read-only connection check, only the error type is stored |
| POST /plugins/{name}/enable, /disable | admin | | plugin; enable needs installed + credentials + reviewed permissions + validation (409 otherwise) |
| POST /sessions | user | {message, target?} | {thread_id, status}; events on WS |
| GET /sessions | user | | own sessions, newest first |
| GET /sessions/{thread_id} | owner | | session, runs, actions, pending interrupt |
| POST /sessions/{thread_id}/messages | owner | {message} | 202; resumes waiting_followup |
| POST /sessions/{thread_id}/decisions | owner | {action_id, kind, decision} | 202; 409 decided, 410 expired |
| GET /audit?thread_id= | owner/admin | | audit rows |
| WS /ws/sessions/{thread_id} | owner | | event stream |

## WebSocket events
`{type, thread_id, ts, data}`. Types: routed, knowledge, diagnosis, followup_required,
approval_required, executed, verified, reverted, reply, error, closed.
On reconnect the client calls GET /sessions/{id}, which includes any pending interrupt.

`GET /sessions/{id}` returns `pending_interrupt` (the first) and `pending_interrupts` (all; parallel
stages can have several, each with its `interrupt_id`). `POST .../decisions` accepts an optional
`confirm` (last 6 characters of `action_id`), required to approve a `risk_level: high` action (422 otherwise).

Additional event: `approval_void` `{action_id, reason}` where reason is `state_changed`,
`proposal_modified`, `expired`, `plugin_inactive`, `permission_revoked` or `recheck_failed`: the approval was not honoured and nothing was changed.
A new `approval_required` follows if the run re-diagnoses.
Status codes: 401 missing/invalid token; 403 not the session owner (or not admin); 404 unknown
session; 409 decision already made, not the pending approval, or a run is active; 410 session expired.
