# API

All routes under `/api`; JSON; JWT in `Authorization: Bearer`. WebSocket: `?token=`.

| Method and path | Role | Body | Returns |
|---|---|---|---|
| POST /auth/login | any | {username, password} | {token, role} |
| GET /health | none | | {status, vault, qdrant, db} |
| GET /plugins | user | | manifests + enabled + credential names set |
| POST /plugins/{name}/enable, /disable | admin | | plugin |
| PUT /plugins/{name}/credentials | admin | {key: value} | {set: [names]} (values never echoed) |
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
`proposal_modified` or `recheck_failed`: the approval was not honoured and nothing was changed.
A new `approval_required` follows if the run re-diagnoses.
Status codes: 401 missing/invalid token; 403 not the session owner (or not admin); 404 unknown
session; 409 decision already made, not the pending approval, or a run is active; 410 session expired.
