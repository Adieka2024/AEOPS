# Database
Tables: users, sessions, plugins, plugin_runs, actions, approvals (unique (action_id, kind)), audit_log
(append-only). LangGraph checkpoints live in a separate file (`data/checkpoints.db`).
Migrations: Alembic under `backend/alembic`.
