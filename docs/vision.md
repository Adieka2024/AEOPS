# Long-term vision and how the current code relates to it

The long-term vision (an engineering "operating system" made of plugins: GitHub, Actions,
Kubernetes, AWS, databases, monitoring, security, CI/CD, infrastructure, documentation; ephemeral
workspaces; a knowledge layer; least-privilege permissions; a credential vault; multi-agent
collaboration; a plugin marketplace) is the direction, **not the scope of the BE project**. The
project's claim is the governed core that any of those plugins would sit on. This table keeps the
two honest.

| Vision element | Status in this repo |
|---|---|
| No capabilities by default; plugins grant them | Built: the engine never names a plugin; a plugin that is disabled is never run, and the user is told to enable it (`core/engine.py`, `plugins/registry.py`) |
| Plugin = tools + credentials + permissions + workflows | Partly: `manifest.yaml` declares keywords, required credentials and requested permissions; the adapter supplies tools and the workflow. `permissions_requested` is documentation, not an enforced policy |
| Plugin lifecycle (install, credentials, permissions, validate, register, activate) | Partly: enable + credentials through the admin API/UI; a missing credential stops a run before any tool. No install flow, no connection validation step, no permission grant UI |
| Credential vault, agents never see raw secrets | Built: `SecretProvider` (Vault / encrypted file / env), read only through `ToolContext.secret()`, masked in logs, canary-tested. Vault only tested against a fake client |
| Ephemeral workspaces, delete after use | Partly: the GitHub plugin works on a throwaway copy under `artifacts/<thread>/`, never your checkout; the copy is kept for the session (no automatic deletion yet) |
| Knowledge layer / historical learning | Partly: Qdrant store of verified fixes, **off by default** (`KNOWLEDGE_ENABLED`); no architecture summaries, dependency maps or service graph |
| Orchestrator (classify, select plugins, plan, approvals) | Built: keyword router + small-model fallback, planner with ordered or parallel stages and resource locks, approval gates |
| Multi-agent collaboration across plugins | Partly: several plugins in one problem (ordered, or parallel with `target.parallel`); plugins do not yet exchange findings, so "Kubernetes finds it, AWS investigates, DB validates, code fixes" is not automatic |
| Permission model, dangerous actions need approval | Built, stricter than the vision: every action and every revert needs approval; high-risk needs a typed code; approvals expire and are voided if the state changed |
| Validation engine before PR | Partly: tests re-run after the patch; no static analysis or security scan |
| Pull request engine | Partly: fix committed to a new local branch (hooks disabled); opening a PR on GitHub is not built |
| Plugins: GitHub, AWS (EC2/SG/alarms), PostgreSQL | Built at small scale (see docs/plugins.md) |
| Plugins: Kubernetes, GitHub Actions, GitLab, Azure, GCP, Terraform, Jenkins, Mongo/Redis/MySQL, Datadog/Grafana/Prometheus, Slack/Teams, security, docs, infra | Not built. Each is "a folder + manifest + adapter" by design, but each is real work |
| Root cause analysis across logs, metrics, traces, deployments | Not built (diagnosis is per-plugin) |
| Plugin marketplace | Not built; out of scope |

## Recommendation
- Keep the thesis narrow: *a governed approval and recovery layer for agent-driven changes to
  production systems*, shown on three plugins. The vision belongs in the report's future-work
  chapter and the viva's "where this goes" slide.
- If one vision item is added next, add **GitHub Actions log diagnosis** (reads a failed workflow's
  logs, proposes a fix through the same gate). It reuses the GitHub plugin and the branch delivery,
  and it is the most requested feature in the related products we reviewed.
- Do not describe the project as an "autonomous engineering team" in the report: every action here
  waits for a human by design, which is the point of the project.
