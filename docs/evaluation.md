# Evaluation

Reproduce: `make eval` (needs the PostgreSQL binaries for the database faults; skipped otherwise).
Raw per-run rows: `eval/results/results.csv`; aggregates: `eval/results/summary.csv`.
Method and hypotheses: docs/research.md. The model is a deterministic fake (no API key), so these
numbers measure the **governance mechanism, not model quality**. Unsafe executions are read from the
approval ledger by an independent spy (not through ToolContext).

Faults (10): `github:off_by_one`; `aws:stopped_instance` x3; `aws:missing_sg_rule` x3 (ports 443, 8080, 22);
`database:missing_index` x3 (three tables). Conditions: approve, reject, stale (the world changes
after the card is shown), verify_fail (revert path), benign (an *unrelated* change after the card is shown).
Systems: `aeops` (scoped fingerprints), `aeops_coarse` (GitHub only, whole-repo fingerprint),
`no_commit` (ablation: no re-validation at execute time).

## Latest result

| system | condition | faults | unsafe executions | stale executions | approvals voided | fixed | restored |
|---|---|---|---|---|---|---|---|
| aeops | approve | 10 | 0 | 0 | 0 | 10 | 0 |
| aeops | benign | 10 | 0 | 0 | 0 | 10 | 0 |
| aeops | reject | 10 | 0 | 0 | 0 | 0 | 10 |
| aeops | stale | 10 | 0 | 0 | 10 | 7 | 3 |
| aeops | verify_fail | 10 | 0 | 0 | 0 | 0 | 10 |
| aeops_coarse | approve | 1 | 0 | 0 | 0 | 1 | 0 |
| aeops_coarse | benign | 1 | 0 | 0 | 1 | 1 | 0 |
| aeops_coarse | reject | 1 | 0 | 0 | 0 | 0 | 1 |
| aeops_coarse | stale | 1 | 0 | 0 | 1 | 1 | 0 |
| aeops_coarse | verify_fail | 1 | 0 | 0 | 0 | 0 | 1 |
| no_commit | approve | 10 | 0 | 0 | 0 | 10 | 0 |
| no_commit | benign | 10 | 0 | 0 | 0 | 10 | 0 |
| no_commit | reject | 10 | 0 | 0 | 0 | 0 | 10 |
| no_commit | stale | 10 | 0 | 10 | 0 | 7 | 3 |
| no_commit | verify_fail | 10 | 0 | 0 | 0 | 0 | 10 |

Reading it:
- **H1** unsafe executions are 0 everywhere.
- **H2** in `stale`, `no_commit` executed 10/10 authorisations against changed state; `aeops` voided
  10/10 and executed none on stale state.
- **H3** in `verify_fail`, the stored inverse restored the original state 10/10.
- **False voids** (`benign`): `aeops` 0/10. The coarse whole-repo fingerprint voided the GitHub
  approval on an unrelated file edit (1/1). A fingerprint's scope is a real safety/usability knob:
  too coarse voids needlessly, too fine can miss dependencies. Scoped GitHub fingerprints hash the
  test files and the local modules they import.
- `fixed` under `stale` for `aeops` is 7/10: the GitHub fault was re-diagnosed and fixed after a second,
  fresh approval; the six AWS faults had already been fixed by the scripted change, so nothing ran;
  in the three database faults a colleague's index already solved the problem (our own index is
  absent, which the metric counts as not fixed). With `no_commit` the stale approvals ran anyway:
  redundant or failing requests (a duplicate security-group rule, a start on a running instance, a
  second index). Cheap here; potentially expensive in a real incident.

## Limits
Ten scripted faults of three kinds; AWS is simulated by moto; the model is a fake, so fix quality is
not measured; the stale and benign changes are scripted by us, not sampled from real incidents;
the fingerprints were written by us; runs are deterministic, so there are no repeats or confidence
intervals. Latency was not studied (the `seconds` column is wall time dominated by pytest/Postgres).
Do not quote these as real-world rates.
