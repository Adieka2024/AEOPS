# Research notes

Working title: **Commit-time validated approvals for LLM-driven production remediation.**

## 1. Problem
Diagnosis by LLM agents is increasingly practical, but teams do not let agents change production
systems. Two gaps remain in the designs we reviewed:

1. **The approval window.** A human reviews a proposal at time T1 and clicks approve at T2. In
   between, the system can change (a colleague fixes it, autoscaling replaces the instance, the
   repo moves on). Executing the T1 proposal at T2 is a time-of-check/time-of-use (TOCTOU) error.
   Most agent guardrail descriptions validate before the approval card is shown and do not
   re-validate at execution.
2. **Undo visibility.** Undo operators exist in the literature (STRATUS, NeurIPS 2025, has a
   transactional no-regression property with an undo agent), but we found no system that shows the
   approver, before they decide, whether a safe undo exists and requires a separate approval to run it.
   Treat this gap as "not found in our quick search", not as proven.

## 2. Idea and contribution
AEOps treats an approval as a narrow capability: *this exact proposal against this exact observed
state*. Concretely (all implemented, see `plugins/graph.py`):

- a SHA-256 **digest of the proposal** and a plugin-defined **state fingerprint** are stored when
  the card is created;
- at execute time the framework recomputes both. A mismatch voids the approval (`approval_void`),
  nothing runs, and the run re-diagnoses and asks again (at most once more); a failing recheck
  fails closed;
- **no automatic retry**: a failed verification goes to the revert gate, and a new attempt is a new
  run that diagnoses the current state (so a revert always restores the true original);
- diagnosis connections are **read-only** (PostgreSQL session set to read-only; the query must be a single SELECT);
- the **inverse action is persisted with the proposal before the question is asked**, and the card
  shows `revertible` / `not_revertible`; every revert needs its own approval;
- the gate is owned by the framework, plus a second check inside every tool (`require_approval`),
  so a plugin author cannot bypass it by mistake;
- recalled past fixes (vector store) are suggestions and pass the same gate.

Positioning: the commit-time idea has prior art (section 3). The paper angle is the applied system,
the plugin contract that makes fingerprints and inverses mandatory, and measurements on remediation
faults, not the concept itself.

Claim to test:
*a plain approval gate executes on stale state in situations where commit-time validation does
not, at negligible cost, while keeping unsafe executions at zero.*

## 3. Related work (initial pass; verify and extend before publishing)
- RCACopilot (Microsoft; arXiv:2305.15778) collects diagnostic data and has an LLM predict a root
  cause category; it addresses diagnosis, not remediation or approval. Reported Micro-F1 0.766 on a year of
  incidents, and it labels unseen causes as such.
- Tiered-autonomy guidance for incident response (DevOps.com / DZone articles, vendor-style, not peer
  reviewed) binds approval to a command, target and parameters and expires it when context changes.
  This is the closest *practice* we found to our idea; it is a recommendation, not a measured system.
- Agentic network-operations architecture at hyperscale (arXiv:2606.09122) uses deterministic safety
  checks, post-action health checks, bake-in and automatic rollback. Rollback there is triggered by
  verification; our approval-time visibility of undo and approval-bound revert differ.
- **Commit-time authorization (CTA)**, Santos-Grueiro, "Temporary Authority, Permanent Effects:
  Commit-Time Authorization for LLM Agents", arXiv:2607.10487 (v1 July 2026, v2 Oct 2026). Read from
  the abstract only (the PDF body was not read; do that before citing details). It documents 17
  fixed advisories in three agent products where an approval did not cover the executed effect (12)
  or survived a change in the facts it depended on (5), and proposes that a commit require a
  complete, current justification: live grant, current premises, ready dependencies, exact-effect
  binding, eligible path, enforced at a protected sink, with machine-checked proofs and evaluations
  in LangChain approval flows, OpenHands and cloud-contention services. **This is prior art for the
  core idea.** Our work should not claim the concept; it contributes an applied, human-approved,
  multi-plugin remediation system that implements two of those checks (exact-effect binding via the
  proposal digest, current premises via the state fingerprint), plus stored undo, and measures
  them on infrastructure faults. We do not implement single-use derived grants or formal proofs.
- Benchmarks: AIOpsLab (MLSys 2025) and ITBench (ICML 2025) evaluate agents on live faulty systems;
  MicroRemed (arXiv:2511.01166) argues remediation verification is under-served. In a quick search
  we found none that measure rollback safety or stale-approval behaviour; confirm by reading them.
- Open-source AIOps agent proof-of-concepts with human approval for risky steps exist (GitHub);
  we did not find evaluations of stale-approval behaviour in them.
- From the earlier project documents: SGAgent (arXiv:2602.23647) for repository-level repair.
  Fix the synopsis citation (arXiv, not ACM TOSEM).

Still to read for a proper survey: AIOps surveys, AgentOps/safety-guardrail literature, LangGraph
human-in-the-loop docs, SWE-bench / SWE-agent, work on blast-radius limiting and change management
(ITIL change approval), database/EC2 runbook automation studies.

## 4. Research questions and hypotheses
- RQ1 Safety: can any executor run without an approved record? **H1: unsafe executions = 0** on every
  path (approve, reject, revert, verify failure, stale, recalled fix).
- RQ2 Staleness: how often does a plain approval gate execute an action authorised against a state
  that has since changed, versus commit-time validation? **H2: with validation, stale executions = 0.**
- RQ3 Recovery: does the stored inverse restore the original state after a failed verification?
  **H3: restored in all revertible scenarios.**
- RQ4 Cost: latency overhead of the commit-time check; number of extra approval cards it causes.
- RQ5 (future) Real-model quality: fix success on a SWE-bench Lite subset and on injected cloud/DB faults.

## 5. Method
`eval/run.py` injects faults and drives the real engine with a scripted approver (logged, lives only
in `eval/`). Systems: `aeops` and `no_commit` (ablation: fingerprint made constant so the check can
never fire; everything else identical). Conditions: approve, reject, benign (unrelated change; measures false voids), stale (world changed after the
card was shown), verify_fail (revert path). Independent executor spies count unsafe and stale
executions. Outputs: `eval/results/results.csv` (per run) and `summary.csv`.
See docs/evaluation.md for the latest numbers and limits.

## 6. Threats to validity
Few fault types (three kinds, ten instances); AWS is simulated by moto; the model is a deterministic fake
that only knows one patch, so RQ5 is not answered; the "stale" mutation is scripted by us, not
sampled from real incident timelines; fingerprints are designed by the plugin author and can miss
dependencies (a fingerprint that is too coarse voids too often, too fine misses changes).

## 7. Future work
GitHub PR opening, more plugins (see docs/vision.md), real-model evaluation, a small usability study of approval
cards (approval fatigue), a hold-time experiment (how long approvals stay open in practice).
