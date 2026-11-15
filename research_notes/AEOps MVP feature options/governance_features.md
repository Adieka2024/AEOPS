# Governance, approval and safety features for agentic change/remediation systems (MVP vs later for AEOps)

Research date: 2026-11-15. Most agent-security sources found were secondary (blogs, CSA notes); primary sources are flagged. Where a primary source was not reached, this is stated.

## Q1. What do established change-management and access-control systems do that maps to agent approvals?

### Takeaway
Mature systems converge on a small set of ideas: scale review to risk (ITIL standard/normal/emergency), bind approval to a specific reviewed artefact and reject it if reality moved (Terraform saved plan staleness; AEOps digest+fingerprint already does this), make approvals time-bound (JIT/Teleport), separate requester from approver (GitHub prevent-self-review, Teleport), and keep an audited emergency path. AEOps already has the hardest piece (plan binding). The cheapest remaining wins are approval expiry and a small risk-tier policy.

### Cited Findings
- ITIL 4 "change enablement" has three change types: standard (pre-authorised, low risk, repeatable, skips review), normal (needs RFC and review, risk decides whether Change Manager alone or full CAB), emergency (urgent, e.g. to resolve a major incident). — [Virima](https://virima.com/blog/understanding-itil-types-of-changes-a-comprehensive-guide); [itsm.tools](https://itsm.tools/change-enablement/); [Faddom](https://faddom.com/itil-change-management-types-standard-vs-normal-vs-emergency/) (secondary sources; official PeopleCert text not checked)
- ITIL 4 lets the "change authority" be a person, team or an automated rule/mechanism, and encourages decentralised authorisation (peer review, automated tests) to maintain velocity. — [itsm.tools](https://itsm.tools/change-enablement/)
- Some sources describe emergency changes going via an Emergency CAB; whether ITIL 4 mandates this was not established. — [Virima](https://virima.com/blog/understanding-itil-types-of-changes-a-comprehensive-guide)
- Terraform: a saved plan file is rejected as "stale" if the state changed after planning; the check is described (forum answers, not official docs) as comparing the state serial/snapshot in the plan to the latest state. Remedy is to discard and re-plan; commentators call this the safe behaviour. — [HashiCorp forum](https://discuss.hashicorp.com/t/question-on-error-saved-plan-is-stale/52912); [Terraform show/stale thread](https://discuss.hashicorp.com/t/terraform-show-and-saved-plan-is-stale-while-apply-is-running/33098); [OneUptime CI/CD plan/apply](https://oneuptime.com/blog/post/2026-02-23-how-to-implement-plan-and-apply-stages-in-cicd-for-terraform/markdown)
- Kubernetes ValidatingAdmissionPolicy: policy rules are CEL expressions (e.g. `object.spec.replicas <= 5`); a separate Binding sets `validationActions` of Deny, Warn, Audit (Deny and Warn cannot be combined); `[Warn, Audit]` lets you observe violations without blocking, and failurePolicy controls evaluation errors. — [Kubernetes docs](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/) (the "Warn/Audit first, then Deny" rollout is the general pattern; page text read only to 100k chars)
- GitHub environment protection rules: required reviewers (up to 6 people/teams, only one needs to approve), optional "prevent self-review", wait timer in minutes, deployment branch/tag restrictions, custom protection rules via GitHub Apps, and an optional "allow administrators to bypass" setting that can be disabled. The page does not mention approval timeouts. — [GitHub Docs](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-deployments/managing-environments-for-deployment)
- Argo CD sync windows: windows can allow/deny syncs on a schedule; by default they govern automated syncs, and a `manualSync` flag decides whether human-triggered syncs can pass a deny window; CLI pipelines count as manual. Argo CD has no built-in approval engine; approval gates are built from disabled auto-sync, windows, Git review or webhooks. — [OneUptime: manual sync windows](https://oneuptime.com/blog/post/2026-02-26-argocd-manual-sync-windows/markdown); [OneUptime: approval workflows](https://oneuptime.com/blog/post/2026-02-26-argocd-approval-workflows-deployments/markdown) (third-party blogs, not official Argo docs)
- Spinnaker has a "Manual Judgment" pipeline stage whose result can drive pipeline branching. Its timeout/expiry behaviour was not confirmed. — [Spinnaker docs](https://spinnaker.io/docs/guides/user/pipeline/expressions/)
- Teleport access requests: dual authorisation (two reviewers) is supported; users cannot approve their own requests; automatic reviews exist for low-risk requests; pending-request expiry is capped by role `max_session_ttl` and session end, and reviewers can override the expiry. Identity Governance features are Enterprise only. — [Teleport docs](https://goteleport.com/docs/identity-governance/access-requests/access-request-configuration/); [Teleport blog](https://goteleport.com/blog/how-teleport-simplifies-just-in-time-access/)
- JIT/PAM guidance (vendor/practitioner, low authority): default to automatic expiry with short TTLs; route by risk (routine auto-approved, sensitive human-reviewed); break-glass bypasses normal approval but must be logged, monitored, reviewed afterwards, time-bound and ideally tied to a live incident; break-glass often degrades into the default path; adding an expiry field to an old ticket flow can give false assurance. — [hoop.dev](https://hoop.dev/blog/just-in-time-access-approval-and-break-glass-access-balancing-security-and-speed); [IBM](https://www.ibm.com/think/topics/just-in-time-access); [NHIMG](https://nhimg.org/faq/how-do-organisations-keep-jit-and-pam-from-becoming-standing-privilege-in-practi/)

### Inferences
- AEOps's "approval bound to digest + state fingerprint, voided on change" is the agent analogue of Terraform's stale-plan rejection; it is a genuine strength and a good paper claim.
- Approval expiry is the missing half of that binding: fingerprint covers "world changed", expiry covers "human context changed / forgotten approval". Small to build (a TTL check at execute time).
- ITIL "standard change" maps to a risk tier of pre-authorised, reversible, low-blast actions; "emergency change" maps to break-glass. A two-or-three-tier model is enough for a small tool.
- Dry-run/plan diff maps to Terraform plan and K8s Warn/Audit. For a plugin agent, "dry-run" is only possible where a plugin can implement a preview; this is per-plugin cost, not a platform feature.
- Dual control for a small tool is mostly theatre unless there are at least two real humans; the GitHub model (1 of N reviewers + prevent self-review) is the realistic form.

### Gaps
- Official ITIL 4 text, official Argo CD docs on sync windows and Spinnaker's manual judgment timeout were not read (paywalled/not reached).
- Terraform stale-plan mechanism rests on forum replies; HashiCorp docs host was unreachable in this session.
- No source found on four-eyes evidence for AI-agent approvals specifically.

## Q2. What does agent-security guidance recommend for tool-using agents?

### Takeaway
All sources agree on least agency/privilege, human approval for high-impact or irreversible actions, logging, rate limiting, and enforcement outside the LLM ("complete mediation"). Prompt injection via logs is a demonstrated threat to exactly AEOps's use case (log-reading remediation agents), and cloud guardrails largely missed it, so deterministic gating and read-only diagnosis matter more than detection.

### Cited Findings
- OWASP LLM06:2025 Excessive Agency mitigations: minimise extensions, minimise extension functionality, avoid open-ended tools such as shell in favour of granular ones, minimise permissions (e.g. read-only DB identity), act in the user's context with least privilege, require user approval for high-impact actions, complete mediation (authorise in downstream systems, not via the LLM), sanitise I/O, log and monitor, rate limit (explicitly framed as damage limitation, not prevention). — [OWASP GenAI](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) (primary)
- OWASP Top 10 for Agentic Applications (ASI01 to ASI10), released December 2025, developed with 100+ experts; secondary summaries describe "least agency", ASI03 Identity and Privilege Abuse (short-lived JIT credentials, scoped delegation), and human approval for privileged or irreversible actions as one layer among observability and zero-trust. The primary PDF was not reachable. — [OWASP resource page](https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/); [NHIMG summary](https://nhimg.org/complete-guide-to-the-2026-owasp-top-10-risks-for-agentic-applications); [TechRepublic](https://www.techrepublic.com/news-owasp-ai-agent-risk-list/)
- The OWASP LLM Top 10 2026 reportedly moved Excessive Agency from sixth to third (per Cloud Security Alliance). — [CSA note](https://labs.cloudsecurityalliance.org/research/csa-research-note-owasp-genai-top10-2026-agent-control-stand/) (secondary)
- LogJack (arXiv 2604.15368, April 2026): benchmark of 42 payloads in 5 cloud-log categories against 8 LLMs acting as debugging/remediation agents; verbatim command execution ranged 0% (Claude Sonnet 4.6) to 86.2% (Llama 3.3 70B); `curl | bash` payload succeeded on 6 of 8 models; AWS/GCP/Azure guardrails largely missed log-embedded injections (Azure Prompt Shield 1/32, GCP Model Armor 0); some models "sanitise and execute". — [arXiv](https://arxiv.org/abs/2604.15368) (single-author; abstract-level read)
- Other injection vectors: README/repository files treated as trusted instructions (CSA, March 2026); GitHub comment injection across several coding agents ("Comment and Control", April 2026, secondary reporting); forged tool-result data (arXiv 2607.05120, via secondary summary only). — [CSA README note](https://labs.cloudsecurityalliance.org/research/csa-research-note-readme-instruction-injection-ai-coding-age/); [LetsDataScience](https://letsdatascience.com/news/researchers-hijack-ai-coding-agents-steal-credentials-d508cbeb)
- NIST CAISI: agent-hijacking evaluations built on AgentDojo; a red-team competition (with Gray Swan and UK AISI) produced 250,000+ attack attempts from 400+ participants and at least one successful attack on every frontier model; CAISI launched an AI Agent Standards Initiative on 17 Feb 2026 (outputs non-mandatory). Nothing found tying these to AI RMF human-oversight text. — [NIST CAISI blog](https://www.nist.gov/blogs/caisi-research-blog/insights-ai-agent-security-large-scale-red-teaming-competition); [CSA note on CAISI agenda](https://labs.cloudsecurityalliance.org/research/csa-research-note-nist-caisi-ai-agent-security-agenda-2026-2/)
- Progent (arXiv 2504.11703): JSON DSL for programmable privilege control on tool calls, allow/deny before each call, fallback actions, dynamic policy update; operates at the tool-call layer. — [arXiv](https://arxiv.org/abs/2504.11703v1)
- AgentSpec is described in a secondary listing as a runtime-constraint language (triggers, predicates, enforcement); not verified. — [search listing](https://arxiv.org/abs/2504.11703v1) (weak)

### Inferences
- AEOps's existing design (read-only diagnosis connections, secrets behind Vault, owner-only approvals, per-action approval) already matches the OWASP core list. Missing OWASP items are rate limiting and (partly) granular scoping/policy; both are small.
- Since guardrail detection of log injection is unreliable (LogJack), the defensible position is architectural: the approval card should show the action and its provenance, and should visibly mark when the proposal derived from untrusted log text. This is a low-cost, paper-worthy feature ("untrusted-source tagging on approval cards").
- A minimal policy-as-code layer (Progent/K8s style deny-list or allowlist over tool name and arguments, evaluated deterministically at execute time) is the "complete mediation" step; a small JSON/YAML rule format is S-M, a full CEL/OPA integration is L.

### Gaps
- Primary OWASP Agentic Top 10 text (control wording) not retrieved; ASI titles not individually verified.
- NIST AI RMF (and GenAI Profile) specific language on human oversight not found in this pass.
- LogJack and ADI claims are from abstracts/summaries; not independently replicated.

## Q3. What is known about approval fatigue and how to mitigate it without removing approvals?

### Takeaway
Evidence that blanket per-action approval degrades into rubber-stamping is strong in practice (Anthropic reports 93% of Claude Code prompts approved) and in the alert-fatigue literature (very high override rates), but rigorous agent-specific studies are scarce and measurement is poor. Best-supported mitigations: reduce prompt count by risk tiers/sandboxing, tailor by role, and make each remaining decision easier to evaluate (diffs, concise context). Classifier-based auto-approval helps but has a non-trivial miss rate.

### Cited Findings
- Anthropic: requiring approval by default "leads to approval fatigue, where people stop paying close attention"; users accept 93% of manual prompts. Auto mode uses a two-stage transcript classifier; reported full-pipeline false-positive rate 0.4% on real traffic (n=10,000), but 17% false-negative rate on real overeager actions (n=52) and 5.7% on synthetic exfiltration; Anthropic calls it "not a drop-in replacement for careful human review on high-stakes infrastructure"; sandboxing is "safe but high-maintenance". — [Anthropic Engineering](https://www.anthropic.com/engineering/claude-code-auto-mode) (primary)
- Secondary reports cite a paid-tester study with a planted dangerous command caught in 13.6% of 1,053 attempts, falling with session length, and an 84% prompt reduction from sandboxing; I could not confirm these against a primary source, and one source quotes 97% rather than 93%. — [tianpan.co](https://tianpan.co/blog/2026-04-28-agent-permission-prompt-habituation-curve); [mer.vin](https://mer.vin/news/human-in-the-loop-approval-misses-ai-agent-threats/) (unverified)
- A browser game ("Continue? Y/N") gave a 66.3% mean accuracy at spotting threats; its own author says it is a game, not a study. — [scalex.dev](https://scalex.dev/blog/ai-agent-permissions-stats/) (weak)
- Clinical alerts: override rates of 46.2% to 96.2% across 23 articles; a preprint meta-analysis of 44 studies estimates 79.8% pooled for drug-interaction alerts; role tailoring was the most successful fatigue reduction in a 2019 JAMIA review; 2026 review of reviews found only one article with an operational definition of alert fatigue. — [JMIR Med Inform 2020](https://medinform.jmir.org/2020/7/e15653/); [PubMed 32706721](https://www.pubmed.gov/32706721/); [JMIR preprint](https://preprints.jmir.org/preprint/88578)
- ITIL's standard-change concept (pre-authorise low-risk repeatable changes) and JIT/PAM risk-tiered routing are the established non-agent analogues. — [Virima](https://virima.com/blog/understanding-itil-types-of-changes-a-comprehensive-guide); [IBM](https://www.ibm.com/think/topics/just-in-time-access)

### Inferences
- "Approval for every action" (current AEOps) is the right MVP default for a safety-centred project, but it is exactly the pattern shown to habituate. The research-relevant design is: keep mandatory approval for all state-changing actions, but vary friction by risk (e.g. one-click for low-risk reversible actions with stored undo; typed confirmation or second approver for high risk) rather than removing approval.
- Batching (approve a group of identical, same-fingerprint actions) is plausible but I found no evidence it reduces fatigue; treat as hypothesis.
- Good diffs/plan previews are the only mitigation that raises per-decision quality; evidence is by analogy (Terraform plan), not measured for agents.
- A measurable evaluation for the paper: approval latency, approval rate by tier, and detection of seeded bad proposals across tiers; this addresses the measurement gap the alert-fatigue reviews flag.

### Gaps
- No peer-reviewed study specific to approval fatigue for AI agents found; Anthropic's numbers are the best available primary data.
- No controlled evidence found on batching or risk tiers reducing agent-approval fatigue.

## Q4. Which items are S/M/L, and which have research value?

### Takeaway
Recommended MVP: approval expiry, a 2-3 tier risk classification driving approval UX, provenance/untrusted-source marking and plan/diff display on the approval card, rate limits per user/plugin, and audit export. Defer ChatOps, SSO, multi-approver, full policy-as-code and break-glass. Effort estimates are my judgement, not sourced.

### Cited Findings
- (Supporting evidence is in Q1-Q3; the table below is synthesis.)

### Inferences
Ranking for a small production-maintenance tool (effort assumes the existing digest/fingerprint/audit/undo infrastructure; judgement-based):

| Rank | Feature | Size | Research value | Rationale / source basis |
|---|---|---|---|---|
| 1 | Approval expiry (TTL checked at execute, voided on expiry) | S | Medium | Completes digest+fingerprint binding; JIT/Teleport practice ([Teleport](https://goteleport.com/docs/identity-governance/access-requests/access-request-configuration/)) |
| 2 | Risk-tiered approval (e.g. low/medium/high from plugin-declared metadata: reversible?, scope, environment) | M | High | ITIL standard/normal/emergency; best-supported fatigue mitigation; enables fatigue experiment |
| 3 | Plan/diff and provenance on approval card ("derived from untrusted log text") | S-M | High | Terraform plan analogue; LogJack shows guardrails miss log injection ([arXiv](https://arxiv.org/abs/2604.15368)) |
| 4 | Rate limits / action budgets per user, plugin, time window | S | Low-Medium | OWASP LLM06 explicitly lists rate limiting ([OWASP](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)) |
| 5 | Audit export (JSON/CSV; optionally hash-chained) | S | Medium | Supports evaluation and compliance story; hash-chaining raises it to M |
| 6 | Blast-radius limits (max targets/resources per action, per-plugin scope caps) | M | Medium-High | Least agency; complements tiers; K8s `replicas <= N` style rule ([K8s](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/)) |
| 7 | Dry-run/simulation | M per plugin, L platform-wide | High | Terraform plan; only where plugins can preview; do for 1-2 flagship plugins |
| 8 | Minimal policy-as-code (JSON/YAML allow/deny over tool+args, with Warn/Audit-before-Deny mode) | M (L if CEL/OPA) | High | Progent ([arXiv](https://arxiv.org/abs/2504.11703v1)), K8s validationActions |
| 9 | Notifications (email/webhook on pending approval) | S | Low | Needed once expiry exists, otherwise approvals just lapse |
| 10 | Multi-approver / four-eyes (N-of-M, no self-approval) | M | Medium | GitHub/Teleport; low value with few users; owner-only today |
| 11 | Slack/ChatOps approvals | M-L | Low-Medium | Convenience, adds attack surface (identity binding, replay); also increases rubber-stamp risk |
| 12 | Break-glass (audited bypass, time-bound, post-review) | M | Medium | Sources warn it becomes the default path; defer until tiers and expiry exist |
| 13 | SSO (OIDC) | M-L | Low | Deployment concern, not novel governance |

Suggested sequencing: expiry + audit export + rate limits (S batch) -> risk tiers + card provenance/diff (core contribution) -> minimal policy rules and blast-radius caps -> one dry-run plugin -> later items. Research angle that fits a BTech paper: "risk-tiered approval with plan-bound digests under log-injection attack", evaluated using LogJack-style payloads and seeded bad proposals, reporting approval rate/latency and catch rate per tier.

### Gaps
- Effort sizes are not sourced and depend on AEOps's actual code structure.
- No source found comparing the value of these features for small single-tenant tools; recommendations are reasoned from analogues.
