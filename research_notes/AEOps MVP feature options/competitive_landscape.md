# Competitive landscape: AI/automation for incident remediation and runbook automation (as of Nov 2026)

Source quality note: Vendor docs are primary but are vendor claims. Many "comparison" sites (Better Stack, Metoro, wetheflywheel, prommer, stackpick) are affiliate or competitor marketing. I used them only for what is *not* disclosed in vendor docs, and flag them. Several vendor pages (Cleric docs, Resolve.ai docs, Komodor help pages, AWS user guide) returned 403/504 or were not reached, so some rows rely on secondary sources.

## Which features do these products ship first, and how do they compare?

### Takeaway
The market has split into (1) read-only "AI SRE" investigators (Cleric, HolmesGPT, K8sGPT, incident.io), (2) investigators that add gated remediation (Azure SRE Agent, AWS DevOps Agent, Datadog Bits, Komodor, PagerDuty Paige), and (3) classic runbook/workflow engines with ACL and audit (Rundeck/PagerDuty Runbook Automation, Shoreline). Nearly everyone ships alert/ticket-triggered investigation, a Slack surface, and observability/cloud integrations first; execution of write actions arrives later and always behind a policy or approval gate.

### Cited Findings

Comparison table (vendor claims unless marked):

| Product | Type | Alert/incident ingestion | Chat surface | Write actions? | Approval / autonomy | Rollback / undo | Notes |
|---|---|---|---|---|---|---|---|
| Azure SRE Agent | Managed agent | Incident triggers via response plans, scheduled tasks | Portal chat, Teams | Azure CLI/ARM/K8s writes | Review (approve/deny) vs Autonomous, set per response plan/task | Not described on run-modes page | Admin-only approval; approval buttons only for infra ops |
| AWS DevOps Agent | Managed agent | PagerDuty and ServiceNow tickets, CloudWatch, Datadog etc. | Slack, Teams | Via "agent actions" with per-action approval | Operator approves each write action | Mitigation plan includes "revert if needed" steps | Deletions and some IAM ops blocked even with approval |
| Datadog Bits AI SRE (Bits Investigation) | Managed agent | Datadog monitors, PagerDuty | Slack, Datadog UI | Code-fix PRs; K8s rollback, EC2 reboot, Lambda invoke | Admin-defined Guardrails (action + target); approve in UI or Slack | Verifies whether remediation applied and issue resolved | One-click actions and guardrails are Preview |
| Komodor (Klaudia) | Managed, K8s-focused | K8s events/monitors | Platform UI | One-click fixes, self-healing | 4 tiers: manual, guided, one-click (review and confirm), autonomous under admin policy | Not confirmed | RBAC (manage:klaudia permission) and audit trail per vendor |
| PagerDuty Paige SRE Agent | Managed agent in incident platform | PagerDuty incidents | Slack, Zoom | Executes recommended actions after human approval | Admins set which actions are autonomous vs need sign-off (authority/data/feedback config) | "Record what worked" | Memory of past incidents |
| incident.io AI SRE | Incident platform | Alerts and incidents | Slack-native | Only change is a PR the human reviews and merges | N/A (PR is the gate) | Git revert | Searches PRs, Slack, past incidents, logs |
| Rootly AI SRE | Incident platform | Alerts and incidents | Slack | Hands fix to a coding agent (Claude Code, Codex, Cursor, Devin) which returns a PR | PR review | Git revert | Third-party comparison claims no remediation; contradicts Rootly's own page |
| Cleric | Startup AI SRE | Alerts | Slack | Described by third parties as read-only | N/A | N/A | Learns from engineer feedback in Slack; own docs not reached |
| Resolve.ai | Startup AI SRE | Alerts | Slack | Described by third parties as the most autonomous (PRs, closed loop) | Unverified | Unverified | Only affiliate-style sources reached |
| HolmesGPT (open source, CNCF Sandbox, Apache-2.0) | OSS agent | Prometheus/AlertManager, PagerDuty, OpsGenie, Jira (some CLI-only) | Slack/Teams via Robusta, CLI | Read-only by design; K8s remediation toolset and GitHub PR are exceptions | N/A | N/A | 3.9k stars |
| K8sGPT (OSS, CNCF Sandbox) | OSS diagnostics | Cluster scan, operator | CLI | Advisory only | N/A | N/A | 12+ analyzers; AI explains issues |
| Rundeck / PagerDuty Runbook Automation | Runbook engine | PagerDuty triggers, webhooks, schedule | Web UI, MCP server | Yes (jobs/workflows) | ACL policies; native job approval not confirmed in docs reached | Per-job design | Audit trail of all actions |
| Shoreline | Runbook/"op packs" | Metrics-driven | UI | Yes | Not researched in depth | Not researched | NVIDIA reportedly acquired it (~$100M, June 2024); status of open-source op packs unknown |

Supporting facts:
- Azure SRE Agent: Review mode proposes an action and the user approves or denies; Review is the agent-level default but per-response-plan and scheduled-task defaults are listed as Autonomous; only SRE Agent Administrators can approve; approval buttons appear only for Azure infrastructure operations, other actions (email, Teams posts) proceed on agent reasoning unless Hooks/Tool Access Policies are configured — [MS Learn run modes](https://learn.microsoft.com/en-us/azure/sre-agent/run-modes)
- Azure recommends starting in Review for two to four weeks and switching triggers to Autonomous once approvals become routine; recommends Review for production and security alerts — [MS Learn run modes](https://learn.microsoft.com/en-us/azure/sre-agent/run-modes)
- AWS DevOps Agent: integrations include CloudWatch, Datadog, Dynatrace, New Relic, Splunk, Grafana, GitHub, GitLab, Azure DevOps, ServiceNow, PagerDuty, Slack, Teams, plus remote MCP servers; auto-starts investigations from PagerDuty/ServiceNow tickets; groups related alarms; maintains a dependency topology; "learned skills" from past investigations and custom skills encoding runbooks — [AWS features page](https://aws.amazon.com/devops-agent/features/)
- Datadog Bits: actions include code-fix PRs via Bits Code, triage actions (Slack, incidents, paging, Jira), infra recommendations (K8s rollback, EC2 reboot, Lambda), and resolution checks — [Datadog docs: take action](https://docs.datadoghq.com/bits_ai/bits_ai_sre/take_action/)
- Datadog: investigations take roughly 3-4 minutes (vendor claim); Agent Trace shows how conclusions were reached — [Datadog blog](https://www.datadoghq.com/blog/bits-ai-sre-deeper-reasoning)
- HolmesGPT: "By design, HolmesGPT has read-only access and respects RBAC permissions"; integrations include Slack, Teams, Prometheus/AlertManager, PagerDuty, OpsGenie, Jira, GitHub, K8s, Helm, ArgoCD, major clouds, many observability and DB toolsets — [HolmesGPT GitHub](https://github.com/HolmesGPT/holmesgpt)
- HolmesGPT PagerDuty support is CLI-only; `--update` posts analysis back as an incident comment — search summary of README/PyPI mirrors, e.g. [PyPI holmesgpt](https://pypi.org/project/holmesgpt/0.24.0/) (secondary; not re-verified against README)
- K8sGPT: Apache-2.0 CNCF Sandbox; 12+ analyzers; operator runs analyzers continuously; remediation is advisory — [KodeKloud notes](https://notes.kodekloud.com/docs/Introduction-to-K8sGPT-and-AI-Driven-Kubernetes-Engineering/Introducing-K8sGPT-and-AI-Agents/K8sGPT-Features-and-Capabilities), [Palark](https://palark.com/blog/chatgpt-tools-for-kubernetes/) (secondary)
- Komodor: four-tier remediation model with Self-Healing on top; admin guardrails under Account Settings; one-click requires user to review and confirm, Admin role, RBAC and audit trail — [Komodor help center: Self Healing](https://help.komodor.com/hc/en-us/articles/32313630528786-Self-Healing), [One Click Remediation](https://help.komodor.com/hc/en-us/articles/33573624594706-One-Click-Remediation) (as summarized by search; direct fetch returned 403)
- incident.io: only change Investigations can make to systems is a PR the human reviews and merges — [incident.io AI](https://incident.io/ai)
- Rootly: AI SRE hands fix to Claude Code/Codex/Cursor/Devin and gets a PR back — [Rootly agents](https://rootly.com/agents); contradicted by competitor-adjacent [Better Stack](https://betterstack.com/community/comparisons/rootly-ai-sre-alternatives/)
- Cleric: read-only access to production, feedback via Slack/tickets, learns per customer environment — [LangChain case study](https://blog.langchain.com/customers-cleric)
- Rundeck/PagerDuty RA: ACL policies as YAML with allow/deny, audit trail of all actions, MCP server — [PagerDuty blog: Rundeck MCP server](https://www.pagerduty.com/blog/announcements/the-rundeck-mcp-server-ai-where-your-), [Rundeck security](https://www.rundeck.com/use-case/security)
- Shoreline: open-source op packs library (35+ at launch, July 2022); NVIDIA reportedly acquiring in June 2024 — [GlobeNewswire](https://www.globenewswire.com/news-release/2022/07/14/2479793/0/en/Shoreline-io-Announces-Open-Source-Solutions-Library-to-Deliver-Self-Healing-Infrastructure.html), [SiliconANGLE](https://siliconangle.com/2024/06/19/nvidia-reportedly-acquires-incident-automation-startup-shoreline-100m/)

### Inferences
- The shipping order across products is consistently: connect read-only to telemetry/cloud, investigate on alert/ticket trigger, post findings to Slack, then gate write actions. AEOps already has the gated-write core, which is the harder, later-shipping part for most vendors.
- AEOps's "single stored undo per fix + re-validation at execute time + approval for revert" is more rigorous than what vendor docs describe publicly (Azure, Datadog, Komodor docs reached do not describe undo plans; AWS only says plans may include revert steps).

### Gaps
- Resolve.ai and Cleric primary docs were not reached; autonomy claims for both are from third-party sources.
- Rundeck native job approval: not confirmed either way in reached sources.
- Komodor and Azure rollback behavior not documented in pages reached.
- Shoreline current product status after NVIDIA deal: no primary source.

## How do they handle approvals, rollback and autonomy levels?

### Takeaway
Two dominant patterns: (a) per-trigger mode switch between "review" and "autonomous" (Azure, Komodor, PagerDuty), and (b) policy/guardrail model where autonomy is granted per action type and target resource (Datadog, Komodor). PR-as-gate is the pattern for code fixes. Rollback is usually a *plan step* or a git revert, not an executable, approved, stored undo.

### Cited Findings
- Azure: per-plan/per-task run mode (Review vs Autonomous); permissions are separate from run mode (agent needs both) — [MS Learn](https://learn.microsoft.com/en-us/azure/sre-agent/run-modes)
- AWS: each write action needs operator approval every time; approved credentials carry a session policy scoped to the specific operation and resources; curated list of supported IAM actions; resource deletion, permission-boundary edits and iam:PassRole are blocked regardless of approval; example of `authorize_security_group_ingress` blocked as unsupported — [Classmethod hands-on](https://dev.classmethod.jp/en/articles/devops-agent-directed-actions-mitigation/) (third-party test; rollback not described there)
- AWS mitigation plans include actions to resolve, validate success, and revert a change if needed — [AWS blog: Property Finder / DevOps Agent](https://aws.amazon.com/blogs/devops/how-property-finder-automated-incident-management-with-aws-devops-agent/) and [features page](https://aws.amazon.com/devops-agent/features/)
- Datadog: one-click infra actions run only when a guardrail covers both action and target; Action History shows which guardrail covered each action and who initiated it; approval possible from Slack — [Datadog docs](https://docs.datadoghq.com/bits_ai/bits_ai_sre/take_action/)
- Komodor: co-pilot mode waits for approval; autonomous where impact is minimal — [Komodor blog](https://komodor.com/blog/autonomous-self-healing-capabilities-for-cloud-native-infrastructure-and-operations/)
- PagerDuty Paige: admins configure what the agent may do autonomously vs with sign-off; autonomy limited to well-understood, explicitly authorized scenarios — [PagerDuty: Paige](https://www.pagerduty.com/blog/ai/meet-paige-sre-agent/)
- Independent evidence that safe end-to-end remediation is hard: DBA-Bench reports "Automated Safe Pass" drops from 19.6% (Easy) to 7.6% (Hard) — [alphaxiv DBA-Bench](https://www.alphaxiv.org/abs/2607.22165) (abstract only)
- Outside analysts note no public data yet on fix quality or unattended completion rate for Datadog's remediation — [TechTarget](https://www.techtarget.com/searchitoperations/opinion/DASH-2026-Datadog-goes-from-watching-code-to-writing-it)

### Inferences
- "Approve everything, including revert" (AEOps) equals the vendor-recommended *starting* posture (Azure: start in Review 2-4 weeks) rather than a limitation.
- Differentiator candidates for AEOps: execute-time state re-validation and stored-undo-as-first-class-object; AWS's per-operation scoped session policy is the closest public analogue to execution-time scoping.
- Per-action-type policy (autonomy level per plugin/action) is the common next step beyond a global approval gate; AEOps has none yet.

### Gaps
- No vendor doc reached describes re-validation of state between approval and execution (drift check); cannot claim it is unique, only that it was not found.
- Official AWS user-guide approval page not read directly.

## Which integrations are most demanded (Slack, PagerDuty, Prometheus/Datadog, Jira, Kubernetes)?

### Takeaway
Slack (or Teams) is universal. PagerDuty/ServiceNow as incident trigger, Datadog/Prometheus/CloudWatch for telemetry, GitHub for code context/PRs, Jira for ticketing, and Kubernetes as the dominant remediation target recur across nearly every product.

### Cited Findings
- AWS DevOps Agent out-of-box list (CloudWatch, Datadog, Dynatrace, New Relic, Splunk, Grafana, GitHub, GitLab, Azure DevOps, ServiceNow, PagerDuty, Slack, Teams, MCP) — [AWS](https://aws.amazon.com/devops-agent/features/)
- Datadog Bits integrations: Slack, PagerDuty, Jira, Kubernetes, AWS, source provider — [Datadog docs](https://docs.datadoghq.com/bits_ai/bits_ai_sre/take_action/)
- HolmesGPT: Slack, Teams, Prometheus/AlertManager, PagerDuty, OpsGenie, Jira, GitHub, K8s — [GitHub](https://github.com/HolmesGPT/holmesgpt)
- incident.io reads GitHub PRs, Slack history, past incidents, logs, metrics, traces — [incident.io](https://incident.io/blog/5-best-ai-powered-incident-management-platforms-2026)
- Cleric works in Slack and ticketing — [LangChain](https://blog.langchain.com/customers-cleric)
- Remote MCP server connectivity is now listed as a feature (AWS) and PagerDuty ships a Rundeck MCP server — [AWS](https://aws.amazon.com/devops-agent/features/), [PagerDuty](https://www.pagerduty.com/blog/announcements/the-rundeck-mcp-server-ai-where-your-)

### Inferences
- Ranking by frequency in sources: Slack > PagerDuty > GitHub > Prometheus/Datadog/CloudWatch > Kubernetes > Jira/ServiceNow > Teams. AEOps already covers GitHub and AWS; Slack and an alert-ingest webhook are the evident gaps.
- Kubernetes is the most common remediation target but outside AEOps's current plugin set.

### Gaps
- No quantitative demand data (surveys) found; ranking is by appearance in vendor docs only.

## Table stakes vs differentiators vs out of reach

### Takeaway
Table stakes are alert/incident-triggered investigation, a Slack surface, approval gating, RBAC and audit; AEOps has approval gate and audit already. Differentiators are verified remediation, stored undo, drift re-validation, and learning from past fixes. Out of reach are multi-tenant SaaS, topology discovery at scale, benchmarked autonomous RCA, and compliance certifications.

### Cited Findings
- Audit/ACL are standard in runbook engines — [Rundeck security](https://www.rundeck.com/use-case/security); admin-only approval and RBAC in Azure and Komodor — [MS Learn](https://learn.microsoft.com/en-us/azure/sre-agent/run-modes), [Komodor](https://help.komodor.com/hc/en-us/articles/33573624594706-One-Click-Remediation)
- Memory/learning from past incidents shipped by AWS (learned skills), PagerDuty (agent memory), Cleric (feedback) — [AWS](https://aws.amazon.com/devops-agent/features/), [PagerDuty](https://www.pagerduty.com/blog/ai/we-built-an-sre-agent-with-memory-and-its-transforming-incident-response/), [LangChain](https://blog.langchain.com/customers-cleric)
- Verification of remediation: Datadog ships it (Preview) — [Datadog docs](https://docs.datadoghq.com/bits_ai/bits_ai_sre/take_action/)
- Evaluation frameworks exist: AIOpsLab, ITBench, Cloud-OpsBench — [AIOpsLab](https://arxiv.org/html/2501.06706v1), [ITBench](https://arxiv.org/pdf/2502.05352), [Cloud-OpsBench](https://arxiv.org/html/2603.00468)

### Inferences
- Table stakes for MVP credibility: (1) alert ingestion (webhook), (2) Slack/chat surface with in-chat approve/deny, (3) approval gate, (4) audit log, (5) basic RBAC (who may approve), (6) at least a few integrations. AEOps has 2 and 3-4 fully, and a web UI/CLI for approval.
- Differentiators AEOps already has: stored undo plus approved revert, commit-time re-validation, verification step, vector recall of past fixes, plugin governance.
- Out of reach for a student project: SOC2/enterprise SSO, autonomous (no-approval) operation with trust metrics, cross-service topology maps, large-scale benchmark claims, 24/7 hosted multi-tenant operation, Kubernetes self-healing at fleet scale.

### Gaps
- No source defines "MVP" formally; classification is my synthesis.

## Realistic small additions to AEOps (effort estimates are my judgment, not sourced)

### Takeaway
The cheapest high-credibility additions are alert ingestion webhooks, a Slack approve/deny surface, per-user RBAC on approvals, and per-action policy/autonomy levels. Effort estimates below are inferences from the described features, not from vendor data.

### Cited Findings
- Slack-based approval exists at Datadog — [Datadog docs](https://docs.datadoghq.com/bits_ai/bits_ai_sre/take_action/)
- Alert/ticket-triggered investigation exists at AWS (PagerDuty/ServiceNow) and HolmesGPT (AlertManager, PagerDuty) — [AWS](https://aws.amazon.com/devops-agent/features/), [HolmesGPT](https://github.com/HolmesGPT/holmesgpt)
- Posting findings back to the incident (PagerDuty comment, Jira) exists in HolmesGPT — [PyPI holmesgpt](https://pypi.org/project/holmesgpt/0.24.0/)
- Guardrail Action History (which rule covered which action, who initiated) at Datadog — [Datadog docs](https://docs.datadoghq.com/bits_ai/bits_ai_sre/take_action/)
- MCP server connectivity listed at AWS — [AWS](https://aws.amazon.com/devops-agent/features/)

### Inferences
| Candidate addition | Maps to | Effort |
|---|---|---|
| Generic alert webhook (Alertmanager/CloudWatch/PagerDuty payload to start an investigation) | Alert ingestion | S |
| Slack notifications of proposals and outcomes via incoming webhook | Chat surface | S |
| Slack interactive approve/deny buttons (signature verification, user mapping) | Approvals in chat | M |
| Role-based approver rule (e.g., admin vs viewer; reuse audit log for who approved) | RBAC | S-M |
| Per-plugin/action risk tier and policy (always-ask vs blocked), mirroring Azure run modes/Datadog guardrails | Autonomy levels | M |
| Block-list of never-allowed operations (like AWS blocking deletes, PassRole) | Governance | S |
| Post diagnosis and outcome as comment to Jira/PagerDuty/GitHub issue | Integrations | S per target |
| Read-only Kubernetes plugin (pod logs/events, then rollout restart/undo) | K8s demand | M-L |
| Prometheus/Datadog read-only query tool for diagnosis | Telemetry | M |
| Exposing AEOps as an MCP server or consuming MCP tools | Ecosystem | M |
| Evaluation harness on injected faults (AIOpsLab-style) for the three plugins | Credibility | M-L |
| Dry-run/plan preview of fix diff before approval | UX | S-M |
| Multi-tenant SaaS, SSO/SOC2, topology discovery, autonomous mode with metrics | Out of reach | L+ |

### Gaps
- Effort sizing is unvalidated against AEOps's actual code; it should be checked against the codebase by whoever reads this.
