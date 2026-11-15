# Architecture

Two levels: the **Main Engine** decides what to do; each **plugin subgraph** decides how, inside one
shared workflow whose approval gates are owned by the framework (`plugins/gate.py`).

## Components
```mermaid
flowchart LR
  U[User: CLI or React UI] -->|REST + WebSocket| API[FastAPI]
  API --> ENG
  subgraph ENG[Main Engine - LangGraph]
    K[Knowledge lookup] --> R[Router + intent]
    R --> P[Planner: stages]
    P --> D[Stage dispatch / join]
    REG[(Plugin registry)] -.-> R
  end
  D --> GH[GitHub plugin]
  D --> AWS[AWS plugin]
  D --> DB[Database plugin]
  GH & AWS & DB --> TL[Tool layer + ToolContext]
  TL -->|secret at call time| V[(Secrets)]
  TL --> EXT[Git / AWS / PostgreSQL]
  K -.-> Q[(Qdrant)]
  ENG -.-> CP[(SQLite: checkpoints)]
  API -.-> APP[(SQLite: sessions, actions, approvals, audit)]
```

## Plugin workflow (every plugin)
```mermaid
stateDiagram-v2
  [*] --> diagnose
  diagnose --> [*]: healthy
  diagnose --> wait_followup: diagnose_only
  diagnose --> propose: fix
  wait_followup --> recheck: user asks to fix
  wait_followup --> [*]: user ends
  recheck --> diagnose: fingerprint changed
  recheck --> propose: unchanged
  propose --> [*]: no change possible
  propose --> approval_gate: action + revert_action stored
  approval_gate --> commit_check: approve
  commit_check --> execute: digest and fingerprint unchanged
  commit_check --> diagnose: approval void (changed), at most once more
  approval_gate --> [*]: reject, nothing changed
  execute --> verify
  verify --> [*]: pass
  verify --> revert_gate: fail (no automatic retry)
  revert_gate --> revert: approve
  revert_gate --> [*]: reject
  revert --> [*]
```

## Key decisions
- The gate belongs to the framework; a plugin supplies five functions (diagnose, propose, execute, verify, revert).
- `ToolContext` refuses execute/revert unless an approved record exists for the action_id (defence in depth).
- Gate nodes are side-effect free (LangGraph re-runs a node from the top on resume).
- Router: keywords first, small LLM second; unsure -> default order.
- Stale-diagnosis fingerprint is rechecked on resume; parallel stages take resource locks.

See docs/api.md for the HTTP/WebSocket contract and docs/database.md for tables.
