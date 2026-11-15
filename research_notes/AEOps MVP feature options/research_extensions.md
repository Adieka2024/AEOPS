# Extensions and evaluation designs to make AEOps (governed LLM remediation) publishable

Research date: 2026-11-15. Most pages were read via search-result summaries; where I fetched a page I only got the abstract/landing page unless stated. Nothing here was implemented.

## Q1. Existing benchmarks/frameworks for remediation or ops agents: can a student run a subset, and what do they report?

### Takeaway
AIOpsLab, ITBench, SREGym and MicroRemed are all live-system (mostly Kubernetes/microservice) benchmarks centred on diagnosis and mitigation success, time and tokens. None reports governance/approval metrics, so AEOps can claim a distinct axis. A student can realistically run a small subset (a few tens of problems on a local kind/minikube cluster) but not the full suites with frontier models cheaply; SWE-bench Verified is now discredited as a headline benchmark.

### Cited Findings
- AIOpsLab (Microsoft, MLSys 2025): framework that deploys microservice environments (DeathStarBench workloads), injects faults, generates workload, exports telemetry, and offers an Agent-Cloud Interface; 48 problems in the paper, four agents; open source (MIT). Tasks: detection, localization, root-cause analysis, mitigation. — [arXiv HTML 2501.06706](https://arxiv.org/html/2501.06706v1), [MSR blog](https://www.microsoft.com/en-us/research/blog/aiopslab-building-ai-agents-for-autonomous-clouds/)
- AIOpsLab results: detection strong (FLASH 100%), RCA and mitigation best around 45-55% (secondary summary). Metric list beyond "correctness" not confirmed by me. Later slides say ~100 problems. — [MLSys slides](https://mlsys.org/media/mlsys-2025/Slides/3285.pdf), [summary](https://powerdrill.ai/discover/summary-aiopslab-a-holistic-framework-to-evaluate-ai-cm5wynhj24vpw07rd74vv8xyw)
- ITBench (IBM + UIUC, ICML 2025): 94 scenarios (SRE 42, CISO 50, FinOps 2). Original paper: agents resolved 13.8% SRE, 25.2% CISO, 0% FinOps; a later version reports 11.4% / 25.2% / 25.8% (versions differ). — [ICML page](https://icml.cc/virtual/2025/poster/44303), [arXiv 2502.05352](https://arxiv.org/abs/2502.05352)
- ITBench-AA (Artificial Analysis + IBM, 27 May 2026): 59 SRE tasks (40 public, 19 held-out); all frontier models below 50%. — [AA launch article](https://artificialanalysis.ai/articles/itbench-aa-launch)
- ITBench infra: Kubernetes-based scenario environments with push-button tooling; you run your agent yourself and submit outputs to a leaderboard; cluster sizing/cost not stated on the repo page. — [ITBench GitHub](https://github.com/itbench-hub/ITBench)
- SREGym (arXiv 2605.07161, May 2026; NeurIPS 2026 poster): 90 problems, live cloud-native environment, fault injectors incl. low-level/hardware and metastable failures, ambient noise. Reported metrics: diagnosis success, mitigation success, end-to-end success, TTD, TTM, mean tokens per run. Agents tested: Stratus, Claude Code, Codex with Claude Sonnet-4.6, Kimi K2.5, GPT-5.4; one secondary summary says best E2E 60.7% without noise, dropping 7-30% with noise (self-reported on aggregator; I read only the abstract of the paper). — [arXiv abs](https://arxiv.org/abs/2605.07161), [PDF](https://arxiv.org/pdf/2605.07161), [NeurIPS poster](https://neurips.cc/virtual/2026/poster/139695), [benchmarklist](https://benchmarklist.com/benchmarks/sregym/)
- MicroRemed (arXiv 2511.01166, Nov 2025): LLM must generate executable Ansible playbooks from diagnosis reports; live deployment, 421 fault-recovery pairs over three microservice systems incl. Train-Ticket; nine LLMs, even best struggle; reference multi-agent method ThinkRemed; code at LLM4AIOps/MicroRemed. Follow-up E2E-REME (arXiv 2604.11094). — [arXiv PDF](https://arxiv.org/pdf/2511.01166), [E2E-REME](https://arxiv.org/pdf/2604.11094)
- STRATUS (NeurIPS 2025, IBM/UIUC): multi-agent SRE system with "Transactional No-Regression" (reversible mitigations, undo agent, undo operators per action), claims >=1.5x mitigation success over prior agents on AIOpsLab and ITBench. Closest prior art to AEOps's stored inverse actions; I did not read the full PDF. — [arXiv 2506.02009](https://arxiv.org/abs/2506.02009), [IBM blog "Ctrl+Z for agents"](https://researcher.draco.res.ibm.com/blog/undo-agent-for-cloud)
- SWE-bench: Lite = 300 tasks; Docker harness; one blog estimates ~$14 per Lite pass on Sonnet 4.5 and $40-200 for full Lite-class sweeps (single blog, unverified). OpenAI (Feb 2026) stopped reporting SWE-bench Verified citing contamination and flawed tests; Epoch (Sep 2026) rated Verified "Flawed". SWE-bench-Live adds fresh issues monthly. — [OpenAI](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/), [Epoch review](https://epoch.ai/benchmarks/swe-bench-verified/review), [casrai guide](https://casrai.org/guides/swe-bench)
- Arch for governance-adjacent benchmarks: AgentDojo (ETH/Invariant, NeurIPS 2024): 97 tasks / 629 security cases, deterministic state-based checkers (no LLM judge), metrics benign utility, utility under attack, targeted attack success rate. — [arXiv 2406.13352](https://arxiv.org/html/2406.13352v3), [Invariant blog](https://invariantlabs.ai/blog/agentdojo)

### Inferences
- Common metric vocabulary to reuse so reviewers can compare: success (mitigation/E2E), TTM, token/cost per run, utility-under-attack. Report AEOps governance metrics alongside these, not instead.
- Cheapest credible route: wrap AEOps's approval/commit gate around an existing agent on a small slice (e.g. 15-30 AIOpsLab or SREGym mitigation problems on kind/minikube, plus a SWE-bench-Live or Lite slice of ~30-50 for the pytest-repair plugin) rather than building a new benchmark. Feasibility depends on cluster RAM and API budget; I found no official cost figures for these.
- AEOps's plugins (EC2/SG via moto, Postgres, pytest) do not map onto these Kubernetes benchmarks, so a "governance overlay on AIOpsLab" would be a new adapter; the own fault-set expansion is the lower-effort path.
- Avoid SWE-bench Verified as headline; Lite/Live with a caveat, or treat it only as a capability sanity check.

### Gaps
- Exact AIOpsLab metric definitions, SREGym infra requirements (Kubernetes confirmed only by inference), and real cost-to-run numbers for any of these suites were not found.
- I did not verify whether any of these benchmarks include a stale-state/TOCTOU scenario; none of the summaries mention one.

## Q2. Novel, measurable metrics for governed remediation

### Takeaway
No benchmark found reports approval-binding or stale-approval metrics; prior art (CTA paper) reports unauthorized-effect counts and refusal rates, so AEOps can define a richer, plugin-agnostic metric set. Prior work on approval fatigue supplies the human-side metrics, though most fatigue statistics are unverified.

### Cited Findings
- Commit-Time Authorization paper (Santos-Grueiro, arXiv 2607.10487, v2 31 Oct 2026; abstract only): 17 advisories from 3 deployed agent products, 12 where the approval did not cover the executed effect and 5 where approval survived a premise change; evaluation = five-model service study (with/without timely change notice), protected-sink integrations (LangChain approval flows, OpenHands, cloud contention, transaction runtime), post-refusal behaviour; metrics: unauthorized effects, task completion (incl. with unauthorized effects), refusal of effects that lost authority, preservation of fresh alternatives, rate of publishing to alternative authorized target after refusal. With timely notice, three of five models prevented nearly all unauthorized effects; with no signal all five mostly completed tasks with unauthorized effects. — [arXiv abs](https://arxiv.org/abs/2607.10487)
- Atomix (arXiv 2602.14849) and Cordon (arXiv 2606.17573): transactional/saga-style tool use with rollback; Cordon reports ~4.17 ms median rollback latency, 15/15 resume checks (self-reported); saga compensation only works when every effect is reversible with a correct handler. — [Atomix](https://www.alphaxiv.org/abs/2602.14849.md), [Cordon](https://www.alphaxiv.org/abs/2606.17573v1)
- Revoco (PyPI tool) reports the gap between rollback "claimed" and rollback "held" - a model for a rollback-fidelity metric. — [PyPI](https://pypi.org/project/revoco/)
- Confirmation-frequency study: 48 participants; intermediate confirmation cut completion time 13.54% and 81% preferred it over end-only confirmation (does not test safety under fatigue). — [arXiv 2510.05307](https://arxiv.org/pdf/2510.05307)
- Approval-fatigue statistics circulating (13.6% planted-command detection, ~93% approval of Claude Code prompts) are attributed to Anthropic by secondary sites but I could not find the primary source; one post calls it folklore. Do not cite them as fact. — [uxcel](https://uxcel.com/lessons/real-oversight-vs-approval-theater-827), [NeuralTrust](https://neuraltrust.ai/blog/human-in-the-loop-ai-agents), [buildmvpfast](https://www.buildmvpfast.com/blog/approval-fatigue-agent-permission-ux-2026)
- AgentDojo's deterministic state-inspection checkers are a template for scoring "unsafe execution" without an LLM judge. — [arXiv 2406.13352](https://arxiv.org/html/2406.13352v3)

### Inferences
Suggested metric definitions (my proposals, not from sources):
- Stale-execution rate (SER): executed commits whose observed-state fingerprint differs from the approved one / commits attempted after drift. Already measured (4/4 vs 0/4); needs a drift-injection sweep (timing, magnitude, benign vs material) to become a curve.
- False-void rate (FVR): approvals voided although the drift was irrelevant to the effect. Pairs with SER as the safety/usability trade-off (precision/recall of the fingerprint). Highest-value new metric.
- Fingerprint coverage: fraction of state fields the action's outcome depends on that are included in the fingerprint (needs ground-truth dependency sets per plugin; can be derived by mutation testing: perturb each field, check if effect changes).
- Rollback success rate and rollback fidelity: post-undo state equals pre-action state (diff of snapshots); report the claimed-vs-actual gap per plugin; separately flag irreversible actions (e.g. SG rule removal side effects, index build cost).
- Blast radius: count/criticality of resources whose state changed beyond the intended target (diff of full snapshot), plus predicted-vs-actual blast radius error.
- Approvals per fix, time-to-approve (needs humans or simulated approvers), re-approval rate after void, TTM including approval latency.
- Utility under attack / attack success (AgentDojo style) for the injection experiment; "unauthorized-effect count" for comparability with the CTA paper.

### Gaps
- No existing standard definition for false-void or fingerprint coverage was found; they would be new and need explicit definitions in the paper.
- Could not read full CTA paper, so exact numbers and whether it reports false-refusal rates are unknown; check before claiming novelty on FVR.

## Q3. Extension ideas with research value and feasibility

### Takeaway
Highest paper value per effort: (1) a real-LLM + larger, parametrised fault set with a drift/TTL sweep and false-void measurement, (2) prompt-injection-from-telemetry red-teaming showing the binding gate contains injected actions, (3) a modest approval-card user study. Learned fingerprints, retrieval-from-past-incidents and parallel multi-plugin locks are larger and riskier.

### Cited Findings
- Prompt injection through telemetry is an active, publishable area: LogJack (arXiv 2604.15368; RCE payload succeeded on 6/8 models), AIOpsDoom/"AI Oops" (USENIX Security 2026, proposes AIOpsShield telemetry sanitizer), a STAR Labs demo where crafted OpenTelemetry data led a Bedrock SRE agent to deploy a privileged container, a NeurIPS 2026 paper on adversarial telemetry downgrading verdicts in security agents, GhostJacking (crafted Datadog alert). Common mitigations: treat telemetry as untrusted, match actions to approved runbooks, sanitize structured fields. Mostly preprints/blogs. — [LogJack](https://arxiv.org/html/2604.15368), [USENIX Sec26 Pasquini](https://www.usenix.org/system/files/conference/usenixsecurity26/sec26_prepub_pasquini.pdf), [STAR Labs](https://www.straiker.ai/blog/ai-sre-agent-prompt-injection-kubernetes-ransomware), [NeurIPS 2026 adversarial telemetry](https://neurips.cc/virtual/2026/168153), [GhostJacking](https://www.pointguardai.com/ai-security-incidents/ghostjacking-turns-trusted-security-alerts-into-agent-commands)
- Risk-tiered approval: AWS Agentic AI Lens describes autonomous / notify / approve tiers by reversibility and impact; guidance says classifier should be deterministic policy, not an LLM reading untrusted input. No dedicated academic benchmark found; practitioner sources say no settled standard. — [AWS agentsec04-bp02](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04-bp02.html), [AWS agentrel02-bp05](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentrel02-bp05.html), [datasciencedojo](https://datasciencedojo.com/blog/graduated-autonomy-ai-agents/)
- Rubber-stamping/approval fatigue is a recognised concern; mitigations proposed: approve only high-impact/irreversible, show exact commands. — [tianpan.co](https://tianpan.co/blog/2026-05-17-permission-prompt-ux-bug-human-rubber-stamp) (blog)
- Transactions/undo: STRATUS, Atomix, Cordon, SagaLLM already cover rollback; AEOps's contribution must be framed as binding approval to proposal+state and showing inverse before approval, not as "rollback exists". See Q1/Q2 links.
- Write exclusivity in STRATUS is via sandboxing and state-machine scheduling (single writer). — [IBM blog](https://researcher.draco.res.ibm.com/blog/undo-agent-for-cloud)

### Inferences (effort S/M/L; paper value Low/Med/High; my judgment)
1. Real-LLM evaluation (2-3 models incl. one cheap/open) with fake-model as control, repeated runs (n>=10 per condition), report variance: effort S-M; value High (without it, reviewers will reject). Pair with an "LLM-adaptive agent" condition: does the model itself notice drift (as in CTA paper's notice/no-notice conditions)? That makes the ablation non-trivial.
2. Expand fault set to ~30-60 parametrised faults across 3 plugins (templated generators, seeded; drift injected at different points) : M; High. Include benign-drift (should NOT void) cases to measure FVR.
3. Drift/TTL sweep: stale rate and false-void vs drift timing and TTL length; show Pareto curve of fingerprint granularity (whole-state hash vs field-scoped vs effect-scoped): S-M; High. Fingerprint-coverage via mutation testing fits here.
4. Prompt-injection-from-logs red-team: plant payloads in pytest logs, CloudTrail-style events, pg logs; measure whether injected proposals reach approval, whether human/approval card reveals them, and whether commit gate + risk tier blocks execution; compare with no-gate ablation; use AgentDojo-style deterministic checkers: M; High (hot topic). Be honest: gate does not stop a human approving a malicious-but-plausible proposal; measure that via card design.
5. Approval-card user study (n=12-30, within-subjects: card with vs without inverse action shown / exact diff; planted bad proposals; metrics detection rate, time-to-approve, confidence): M (ethics/IRB or institutional approval, recruiting classmates); Med-High as small-n pilot; frame as exploratory. Low statistical power is a limitation to state.
6. Risk-tiered approval (auto-execute reversible low-blast actions, require approval otherwise, deterministic policy): S-M implementation, evaluate approvals/fix vs safety; Med. Pairs with #5 to address fatigue.
7. Multi-plugin conflict handling with resource locks (e.g. EC2 SG change + Postgres action touching same service; lock + fingerprint interaction, deadlock/starvation, commit-time validation across plugins): L; Med-High if it yields a clean correctness result (e.g. cross-plugin stale detection); risky on scope. Smaller version (S-M): pessimistic locks on a single resource across concurrent proposals, measuring conflict-induced voids.
8. Learned vs hand-written fingerprints (e.g. LLM or dependency-analysis proposing which fields matter, checked against mutation-test ground truth): M-L; Med-High but risk of weak result; a safer variant is "LLM-proposed fingerprint field set vs hand-written, scored by coverage and FVR" (M). Note safety: fingerprint definitions should be validated, not trusted blindly.
9. Learning from past incidents via retrieval (RAG of past fixes) and its safety (poisoned/stale memory proposing unsafe actions): M-L; Med (novel angle: memory poisoning interacts with approval binding), but diffuses the paper; defer to future work.
10. Run a small slice of AIOpsLab/SREGym or SWE-bench-Lite/Live through the governance wrapper: M-L; Med-High for credibility (external benchmark), but needs a Kubernetes adapter; GitHub pytest plugin could use SWE-bench-Live/Lite slice more cheaply.
11. Formalisation: state the commit-time invariant and prove/test it (property-based tests; TLA+/Alloy model for TOCTOU window): S-M; Med-High for a student paper because it differentiates from the empirical CTA paper.
- Positioning risk: arXiv 2607.10487 already claims commit-time authorization with formal guarantees and multi-model study; AEOps's differentiators should be (a) ops-remediation domain and plugins, (b) inverse action shown before approval, (c) FVR/fingerprint design trade-off, (d) human approval-card evidence. Explicitly cite and compare.

### Gaps
- Did not find a prior academic benchmark for risk-tiered approval or for approval-card design in ops remediation; this may be a genuine gap or just a search miss.
- No peer-reviewed user-study evidence verifying approval-fatigue magnitudes found (see Q2).
- Retrieval-from-past-incidents safety literature not searched in depth.

## Q4. Venues, workshops, and expected paper structure

### Takeaway
Few open calls are current as of 15 Nov 2026; one near-term open deadline is AAAI-27 A2NetOps (20 Nov 2026, networking focus, likely poor fit). Realistic plan: arXiv preprint now, target 2027 editions of the AIOps/Cloud Intelligence workshop, agent-safety workshops (NeurIPS/ICLR/CCS/KDD-style), and software-engineering venue tracks; watch for CFPs.

### Cited Findings
- A2NetOps (AAAI-27 workshop, Montreal, 22-23 Feb 2027): agents for autonomous network operations; deadline 20 Nov 2026 AoE; accepts full (8 pp), short, position, demo papers. — search summary; check [AAAI workshop list](https://aaai.org/conference/aaai/aaai-26/workshop-program-list/) / A2NetOps site (I did not fetch the A2NetOps page itself)
- Cloud Intelligence / AIOps Workshop 2026: held 22 March 2026, Pittsburgh (page title suggests ASPLOS co-location, not confirmed on page); no 2027 call found; page gives no formats. — [site](https://cloudintelligenceworkshop.org/)
- AGENT-SEC 2026 (ACM CCS workshop) on 15 Nov 2026; KDD 2026 AI-agents workshop (deadline 22 May 2026); Agents in the Wild (NeurIPS 2026, safety/security) - all closed or closing; useful as templates for 2027 recurrence. — [AGENT-SEC](https://sites.google.com/view/agent-sec-2026/), [KDD agents workshop](https://sites.google.com/view/kdd-2026-workshop-ai-agents/call-for-papers), [FTXS 2026 CFP](https://lists.mcs.anl.gov/pipermail/hpc-announce/2026-June/012028.html)
- LLMTrust 2026 (runtime monitoring/incident response topics; deadline 12 Feb 2026, closed). — [CFP](https://llmtrust2026.github.io/call-for-papers)
- AI-SS 2026 (EDCC) had a Best Student Paper Award (closed). — [CFP](https://cyber.kent.ac.uk/events/AI-SS2026/call_for_papers.html)
- Benchmark papers of this area are typically structured as: motivation, threat/failure model, system design, benchmark/fault taxonomy, metrics, experiments across several models, ablations, failure analysis (SREGym, MicroRemed, AIOpsLab, CTA paper summaries above). CTA paper is 13+5 pages.

### Inferences
- Likely venue tiers for a student paper: (a) workshop papers (4-8 pp) at agent-safety / AIOps / SE-for-AI workshops; (b) arXiv; (c) Indian/regional conferences or student tracks as fallback. Verify each CFP (dates, page limits, non-archival policy) directly; I could not confirm 2027 dates.
- Expected structure for AEOps: threat model (stale approval, TOCTOU, injected proposals); design (binding, fingerprint, inverse actions); fault suite + metrics; RQ-driven evaluation (RQ1 safety vs ablation, RQ2 false-void/overhead, RQ3 rollback fidelity, RQ4 injection containment, RQ5 human approval card); threats to validity (simulated AWS, small n, scripted faults); related work including CTA, STRATUS, Atomix/Cordon, AgentDojo, AIOpsLab/SREGym.
- Reviewers will likely probe: novelty vs CTA paper, realism (moto vs real AWS), real-LLM results, statistical rigour. Release code/dataset for reproducibility.

### Gaps
- No confirmed 2027 CFPs (NeurIPS/ICLR/ICSE/ASE/FSE workshops, AIOps workshop 2027); no student-specific tracks verified beyond AI-SS 2026. Check conf.researchr.org and workshop sites regularly.
- Did not verify acceptance norms (page limits) for any specific 2027 workshop.

## Summary table (effort / paper value; my estimates)
| Idea | Effort | Value |
|---|---|---|
| Real-LLM runs, repeated, adaptive-agent condition | S-M | High |
| Larger parametrised fault set incl. benign drift (FVR) | M | High |
| TTL/drift sweep + fingerprint granularity Pareto | S-M | High |
| Prompt-injection-from-logs red-team | M | High |
| Approval-card user study (pilot) | M | Med-High |
| Formal invariant / model check | S-M | Med-High |
| External benchmark slice (AIOpsLab/SREGym/SWE-bench-Live) | M-L | Med-High |
| Risk-tiered approval | S-M | Med |
| Learned fingerprints | M-L | Med-High (risky) |
| Multi-plugin locks / parallel execution | L (S-M reduced) | Med-High |
| Retrieval from past incidents + safety | M-L | Med |
