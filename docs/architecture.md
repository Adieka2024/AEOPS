# Architecture

AEOps follows the vision in [vision.md](vision.md): a platform with **no capabilities by default**.
Capabilities come only from plugins that an admin has installed, given credentials, granted
permissions, validated and activated. Every change a plugin proposes passes one framework-owned
approval gate. This page shows where each part of the vision lives in the code.

```mermaid
flowchart TB
  subgraph UI[Interfaces]
    CLI[CLI] --- WEB[React UI] --- API[FastAPI REST + WebSocket]
  end
  subgraph ORCH[Orchestrator - core/]
    K[Knowledge recall] --> R[Router + intent] --> PL[Planner: ordered or parallel stages]
    PL --> D[Dispatch + findings between stages]
  end
  subgraph RT[Plugin runtime - plugins/]
    DISC[Discovery: built-in + trusted dirs] --> REG[Registry: lifecycle, granted permissions, tools]
    GR[Shared workflow + gates: graph.py]
    CTX[ToolContext: approval proof, secrets, workspace, findings]
  end
  subgraph PLUG[Plugins]
    GH[github] --- CI[ci: GitHub Actions] --- AWS[aws] --- DB[database]
  end
  UI --> ORCH --> GR --> PLUG
  REG -.-> GR
  PLUG --> CTX
  CTX --> VAULT[(Secret provider: Vault / encrypted file / env)]
  CTX --> WS[(Ephemeral workspace)]
  PLUG --> EXT[Git / GitHub REST / AWS / PostgreSQL]
  K -.-> KL[(Knowledge layer: Qdrant)]
  ORCH -.-> CP[(Checkpoints)]
  UI -.-> APPDB[(SQLite: sessions, plugins, actions, approvals, audit)]
```

## Vision element -> code

| Vision | Where | Status |
|---|---|---|
| No capabilities by default | `plugins/registry.py` (nothing active unless bootstrapped), router only selects active plugins | built |
| Every integration is a plugin; install registers tools, permissions, credentials, workflows | `plugins/discovery.py` finds a folder with `manifest.yaml` + adapter; no edits to core. Example: the `ci` plugin is one folder | built (built-in + operator-trusted dirs only; no marketplace) |
| Lifecycle: install -> credentials -> permissions -> validate connection -> register tools -> activate | `persistence/repos.py` (`lifecycle_status`, `install_plugin`, `grant_permissions`, `record_validation`, `activate_plugin`), `api/routes/core.py`, Plugins page | built |
| Least privilege / explicit permissions | `read:*` and `write:*` in each manifest; admin grants a subset; the framework checks before diagnose, at propose and again at execute and revert (`plugins/graph.py`); revoking or deactivating voids open approvals | built. A grant limits what AEOps will run, **not** what the credential itself can do: use least-privilege credentials too |
| Credential vault, agents never see raw secrets | `secrets/` providers read only via `ToolContext.secret()`; masked in logs; scrubbed before knowledge storage | built (Vault tested against a fake client only) |
| Ephemeral workspace | `plugins/workspace.py`: repo copies exist per session and are deleted when it ends (never while it waits); copies skip symlinks, `.env`, keys; `fix.patch` and logs stay | built |
| Knowledge layer | `knowledge/store.py` records: `fix`, `incident`, `dependency_map` (each is read somewhere); off by default (`KNOWLEDGE_ENABLED`) | partial: no architecture summaries, service relationships or agent history |
| Orchestrator | `core/engine.py`, `router.py`, `planner.py`: routing, ordered/parallel stages, resource locks, earlier plugins' findings passed on as untrusted data | built; no cross-plugin root-cause reasoning |
| Multi-agent collaboration | findings flow to later stages and into the patch prompt | partial |
| Dangerous actions need approval | every action and every revert needs approval (stricter than the vision); high-risk needs a typed code; approvals expire and are voided if the state, proposal, grant or plugin status changed | built |
| Validation engine | failure reproduced locally before proposing; tests re-run on the patch before anything is published | partial: tests and compile only, no static analysis or security scan |
| Pull request engine | `plugins/github/rest.py` + `adapter.py`: draft PR created over REST (branch ref, one-file commit, PR), revert closes it unless merged | built, tested against a mocked API only |
| GitHub Actions plugin | `plugins/ci/`: reads the failed job log (API or local file), classifies, fixes reproducible pytest/syntax failures | built; live API not verified |
| Kubernetes, Azure, GCP, Terraform, Jenkins, Mongo, Redis, Datadog, Slack, security, docs plugins | none | planned (each is a folder + manifest + adapter) |
| Root cause analysis engine | none | planned |
| Plugin marketplace | none | out of scope |

## The shared plugin workflow (every plugin)
```mermaid
stateDiagram-v2
  [*] --> preflight: plugin active? read permissions granted? credentials present?
  preflight --> diagnose
  diagnose --> [*]: healthy / nothing automatic to do
  diagnose --> wait_followup: diagnose only
  diagnose --> propose: fix
  wait_followup --> recheck: user says fix
  recheck --> diagnose: fingerprint changed
  recheck --> propose
  propose --> [*]: refused (guardrail, missing write permission) or nothing to do
  propose --> approval_gate: action + undo stored
  approval_gate --> commit_check: approve
  approval_gate --> [*]: reject
  commit_check --> preflight: void (state, proposal, expiry, grant or status changed), at most once more
  commit_check --> execute
  execute --> verify
  verify --> [*]: pass
  verify --> revert_gate: fail (no automatic retry)
  revert_gate --> revert: approve
```

## Decisions that shape the code
- The approval gate belongs to the framework; plugins supply `diagnose, fingerprint, propose, execute, verify, revert` (plus optional `tools`, `validate`, `resources`).
- Gate nodes are side-effect free (LangGraph re-runs a node from its first line on resume).
- Approval is bound to a proposal digest, a state fingerprint, an expiry, the plugin's active status and its write grant, all re-checked at execute time.
- Plugin subgraphs return only their own context, replies and finding, so parallel plugins never overwrite each other.
- Repository code runs only through the sandbox; no token ever reaches a git process (PRs use REST).

See [api.md](api.md), [database.md](database.md), [plugins.md](plugins.md), [research.md](research.md).
