# Database

SQLite via SQLAlchemy 2; migrations in `backend/alembic`. LangGraph checkpoints live in a separate
file (`CHECKPOINT_PATH`) managed by `SqliteSaver`. Foreign keys are enforced.

| Table | Notes |
|---|---|
| users | `role` in (user, admin); bcrypt hashes |
| sessions | `thread_id` PK, `status` in (running, waiting_followup, waiting_approval, done, expired, failed), `expires_at` (TTL) |
| plugins | seeded from manifests. Lifecycle columns: `installed`, `permissions_reviewed`, `granted_permissions`, `validated_at`, `validation_detail`; `enabled` means active. Rows from before the lifecycle migration keep working (installed, everything requested granted) |
| plugin_runs | one per (thread, plugin) |
| actions | `revert_action` is written in the same transaction that creates the row; status in (proposed, approved, rejected, executed, failed, reverted, voided) |
| approvals | unique `(action_id, kind)`: a double click cannot record two decisions |
| audit_log | append-only; the repository class exposes no update or delete; never contains secret values |
