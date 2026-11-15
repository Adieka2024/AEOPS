# AI-assisted production code maintenance: feature space for the AEOps GitHub plugin (research as of 2026-11-15)

Context: AEOps GitHub plugin today = pytest in throwaway copy, culprit file pick, LLM JSON whole-file patch, human approval, apply in workspace, re-run pytest, revert. PR mode not built. This is research only.

Source-quality note: Several web searches returned secondary/aggregator pages; those are flagged "secondary". Vendor docs are flagged "vendor". I could not fetch OpenAI's primary post (HTTP 403) or live leaderboard numbers (swebench.com page returned no table), so current top scores are a gap.

## 1. What do existing tools offer, and which features are standard?

### Takeaway
The de facto standard across Copilot coding agent, CodeRabbit Fix CI, and Autofix is: work in a sandbox or separate branch, deliver a PR (or stacked PR) rather than touching the default branch, make the project's own CI/tests the acceptance gate, keep a human as merger, and keep the agent from touching CI config/workflow files. AEOps already matches the sandbox, tests-as-acceptance, and human-approval parts; the missing standard piece is PR delivery with a traceable summary.

### Cited Findings
- Copilot coding agent (vendor): works in a cloud environment, plans, edits, runs tests/linters; one task opens one PR; repo rulesets/branch protection can block it. — [GitHub Docs: about coding agent](https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-coding-agent)
- Copilot coding agent risk mitigations (vendor): pushes only to one branch (existing PR branch or new `copilot/` branch); branch protections and required checks still apply; agent cannot run git push directly; its draft PRs cannot be marked ready, approved or merged by the agent; the requester cannot approve its PR; Actions workflows do not run until a write-access user approves; commits are co-authored with the requester, signed, and link to the session log. — [GitHub Docs: risks and mitigations](https://docs.github.com/en/copilot/concepts/agents/coding-agent/risks-and-mitigations)
- Same page (vendor): built-in validation runs CodeQL, Copilot code review, dependency check against the GitHub Advisory Database (malware, High/Critical CVSS), and secret scanning on generated code; hidden characters stripped from input as prompt-injection defense; internet access firewalled; only write-access users can trigger and others' comments are not passed to it. — [GitHub Docs: risks and mitigations](https://docs.github.com/en/copilot/concepts/agents/coding-agent/risks-and-mitigations)
- Copilot docs advise checking changes under `.github/workflows/` closely, and a March 2026 changelog added an option to skip the workflow-run approval. — [GitHub changelog 2026-03-13](https://github.blog/changelog/2026-03-13-optionally-skip-approval-for-copilot-coding-agent-actions-workflows/) (found via search snippet; vendor)
- CodeRabbit "Fix CI failures" (vendor, open beta): collects failing checks on the PR head commit, clones the repo into a sandbox, gathers failure output plus CI config, a coding agent edits code. Default delivery is a stacked PR targeting the PR branch; `fix-ci commit` commits directly. Supports GitHub Cloud/Enterprise Server, GitLab Cloud, Azure DevOps. Excludes CI/build config, lock files, dependency manifests; `.github/workflows/` files cannot be committed; if only excluded files would change, no commit/PR is produced. The project's real CI is the final check. Status comment lists failing checks addressed and files changed. Triggered only by comment; requires write access. — [CodeRabbit docs: fix CI](https://docs.coderabbit.ai/finishing-touches/fix-ci). Plan tier is inconsistent across CodeRabbit docs pages (Team vs Pro Plus), per search summary of [finishing touches](https://docs.coderabbit.ai/finishing-touches).
- Copilot Autofix for code scanning (vendor): turns a CodeQL alert's description and location into a code change; docs state it uses a GPT-5.1 model; fixes are not guaranteed and need review; validation limited to default query suite. A July 2026 changelog describes an agentic autofix (public preview) where Copilot cloud agent explores the codebase and the PR includes a fix summary, why it closes the alert, and validation steps taken. GitHub recommends improving CI testing before enabling it. — [Docs: Copilot Autofix](https://docs.github.com/en/code-security/concepts/code-scanning/copilot-autofix-for-code-scanning); [Changelog 2026-07-10](https://github.blog/changelog/2026-07-10-agentic-autofix-for-code-scanning-alerts-in-public-preview/); [Responsible use](https://docs.github.com/en/enterprise-cloud@latest/code-security/responsible-use/responsible-use-autofix-code-scanning)
- Dependabot vs Renovate (mostly secondary/blog, some vendor marketing): both group updates; Dependabot `open-pull-requests-limit` per ecosystem (default 5); Renovate offers branch automerge, Merge Confidence badges, more package managers. Dependabot security PRs bypass the PR limit. — [Renovate bot comparison (vendor)](https://docs.renovatebot.com/bot-comparison/); [appsecsanta comparison (secondary)](https://appsecsanta.com/dependabot-vs-renovate)
- Aider (vendor docs): three edit formats: `whole` (full file, simplest but slow/costly), `diff` (search/replace blocks, efficient), `udiff` (simplified unified diff, reduces "lazy coding"). — [Aider edit formats](https://aider.chat/docs/more/edit-formats.html). Aider is described as git-first, auto-committing each edit (secondary, from search summary; not confirmed in the fetched page).
- SWE-agent/OpenHands/mini-SWE-agent: SWE-agent introduced a custom agent-computer interface (paper claims it improves editing, navigation, test running); OpenHands is an event loop of Actions/Observations in Docker with browser/jupyter/bash/editor tools; mini-SWE-agent is a ~100-line bash-only agent used for the official SWE-bench bash-only leaderboard. — [SWE-agent paper](https://arxiv.org/pdf/2405.15793.pdf); [SWE-bench bash-only](https://www.swebench.com/bash-only.html); [codesota comparison (secondary)](https://codesota.com/agentic/openhands-vs-swe-agent)
- Sweep: began as an issue-to-PR GitHub bot, pivoted to a JetBrains IDE plugin; last plugin release Feb 2026, "alive but quiet" per a June 2026 review. Claims it fixes CI errors came from third-party listings only and one early founder comment contradicts them. Not a good current reference for a GitHub-bot feature set. — [rywalker review (secondary)](https://rywalker.com/research/sweep); [aiwiki (secondary)](https://www.aiwiki.ai/wiki/sweep_ai)

### Inferences
- "Standard" table-stakes: (1) isolated sandbox/branch, (2) PR as delivery unit, (3) existing CI/tests as acceptance, (4) human merge, never agent self-approval, (5) deny-list of paths (workflows, CI config, lockfiles, dependency manifests), (6) attribution/audit trail (co-author, link to run log), (7) summary text explaining what failed and what changed. AEOps' per-action approval and stored undo go beyond most tools on governance.
- Labels, linking to the failing CI run, and "one PR per task" are conventions seen in these tools' behavior, but I did not find a doc that states labels as a standard feature; treat labels as nice-to-have.
- The "stacked PR" pattern (fix PR targeting the failing PR's branch) is a low-risk delivery form worth copying for a CI-failure scenario.

### Gaps
- No primary docs retrieved for OpenHands' or Sweep's PR/CI features; Dependabot official docs not fetched; label conventions not confirmed.

## 2. Best practices for safe automated patches

### Takeaway
Consistent guardrails across vendors: restrict who can trigger, restrict where the agent can write (one branch, path deny-list), require independent validation (CI plus security scans) and human merge, and keep fixes small and verified by rerun. No authoritative numeric patch-size limit was found; that is a design choice.

### Cited Findings
- Path/scope restrictions: CodeRabbit excludes CI config, lockfiles, dependency manifests, and workflow files; Copilot gates workflow runs behind approval. — [CodeRabbit fix-ci](https://docs.coderabbit.ai/finishing-touches/fix-ci); [Copilot risks](https://docs.github.com/en/copilot/concepts/agents/coding-agent/risks-and-mitigations)
- Secret scanning and dependency advisory checks on generated code are built into Copilot agent (vendor). — [Copilot risks](https://docs.github.com/en/copilot/concepts/agents/coding-agent/risks-and-mitigations)
- Flaky tests (secondary/blog sources, mixed quality): AI should not silently suppress failures; deterministic failures should still fail the build; flaky-fix agents emit atomic PRs (one fix per flaky test) and quarantine rather than delete; a fix is only verified by rerun on the same commit; some "flaky" tests are real bugs, so more retries is not a fix; rerun is useful to confirm a failure is real. — [Semaphore](https://semaphore.io/blog/can-ai-detect-flaky-tests-or-predict-build-failures-in-ci-cd); [CircleCI Chunk](https://circleci.com/blog/fix-flaky-tests-with-chunk); [Kortix](https://kortix.com/use-cases/flaky-test-triage); [Argos](https://argos-ci.com/docs/learn/reliability-and-flakiness/fix-flaky-tests-with-ai-agents)
- Dependabot-style PR caps (default 5 open PRs per ecosystem) are an existing precedent for rate limiting automated PRs. — [appsecsanta (secondary)](https://appsecsanta.com/dependabot-vs-renovate)
- GitHub advises strengthening CI testing before enabling autofix, since validation quality bounds fix quality. — [Autofix docs](https://docs.github.com/en/code-security/concepts/code-scanning/copilot-autofix-for-code-scanning)

### Inferences
- Reasonable defaults for AEOps (my suggestion, not sourced): cap files changed (e.g. 1 to 3), cap changed lines, refuse patches touching a protected-path list (`.github/`, CI config, lockfiles, `pyproject.toml` dependency sections, `.env*`), run a secret scan (e.g. regex or an existing scanner) on the diff, reject patches that edit or delete test files to make tests pass.
- Flaky handling: run the failing test N times before the patch (baseline) and after; if baseline is inconsistent, label "flaky, not a code bug" and do not patch.

### Gaps
- No authoritative numeric patch-size threshold found. Flaky-detection claims are from blogs/vendors, not studies.

## 3. Automated program repair evaluation (SWE-bench) and pitfalls

### Takeaway
Headline SWE-bench scores overstate real-world repair ability: weak tests accept wrong patches, benchmarks are contaminated, and OpenAI stopped reporting Verified in Feb 2026. Under strengthened tests the top agent fell from 78.8% to 62.2%.

### Cited Findings
- SWE-ABS (ICML 2026 paper): strengthened tests reject 2,184 of 11,041 (19.78%) previously passing patches from top-30 Verified agents; top agent fell from 78.80% to 62.20% (1st to 5th); 251 of 500 instances strengthened; mean resolve-rate drop 14.56 points; also ~16.5 point drop on a 150-instance SWE-Bench Pro subset. Authors note 10.6% of instances had overfitted tests rejecting valid alternate fixes. — [arXiv 2603.00520](https://arxiv.org/html/2603.00520v1)
- Earlier analysis "Are Solved Issues in SWE-bench Really Solved Correctly?": about 31% of passing patches suspicious because tests did not verify correctness (per search summary; original SWE-bench study). — [arXiv 2503.15223](https://ar5iv.labs.arxiv.org/html/2503.15223)
- OpenAI (Feb 23, 2026) stopped reporting SWE-bench Verified citing contamination; audit of 138 problems found 59.4% with material test/description issues (figures via secondary coverage; primary page returned 403 to me). — [OpenAI post](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/); [the-decoder (secondary)](https://the-decoder.com/openai-wants-to-retire-the-ai-coding-benchmark-that-everyone-has-been-competing-on/)
- Reports (secondary, unconfirmed against primary) that SWE-Bench Pro also has roughly 30% broken tasks and that the recommendation was retracted; sources disagree on who ran the audit. — [the-decoder (secondary)](https://the-decoder.com/openai-finds-roughly-30-percent-of-popular-ai-coding-test-is-broken/)
- Top-model scores: third-party sites report mini-SWE-agent with a frontier model above 74% on Verified; SWE-ABS cites a top leaderboard agent at 78.8% (pre-strengthening). I could not retrieve a current leaderboard; SWE-bench Lite numbers not obtained. — [SWE-bench site](https://www.swebench.com/); [arXiv 2603.00520](https://arxiv.org/html/2603.00520v1)

### Inferences
- For AEOps, the benchmark lesson is directly relevant: "pytest passes after patch" is the same weak acceptance signal. Mitigations: re-run the full suite, not just the failing test; reject test-file edits; optionally show the human a "tests changed? lines changed? only target file touched?" checklist.
- SWE-bench is for issue-resolution on large repos; a small project-scale benchmark (own seeded-bug repos) is a more honest evaluation for a BTech demo.

### Gaps
- Current (late 2026) leaderboard figures, Lite numbers, and OpenAI primary post unverified. Test-overfitting rates for small Python repos not found.

## 4. Highest value-per-effort additions (effort S/M/L are my estimates, not sourced)

### Takeaway
Best next step: PR mode (M) with a protected-path/size/secret guard (S) and CI-log ingestion (S to M). Defer multi-file patches, regression-test generation, and new languages.

### Cited Findings (supporting precedent only)
- PR as delivery with summary and validation steps is Copilot agentic autofix's pattern. — [Changelog 2026-07-10](https://github.blog/changelog/2026-07-10-agentic-autofix-for-code-scanning-alerts-in-public-preview/)
- CI-failure ingestion by reading failed-check output plus CI config (not just the check name) is CodeRabbit's approach. — [CodeRabbit fix-ci](https://docs.coderabbit.ai/finishing-touches/fix-ci)
- Stacked PR / separate branch keeps fixes apart from the original branch. — [CodeRabbit fix-ci](https://docs.coderabbit.ai/finishing-touches/fix-ci)
- Aider's whole vs diff edit formats trade cost/accuracy; whole-file is simplest. — [Aider](https://aider.chat/docs/more/edit-formats.html)

### Inferences (ranked, my judgment)
| Rank | Feature | Effort | Why |
|---|---|---|---|
| 1 | Guardrail checks before approval: protected paths, max files/lines, no test-file edits, secret scan of diff | S | Cheap, matches vendor norms, strengthens governance story |
| 2 | PR mode: branch `aeops/fix-...`, commit, push, open draft PR with failure summary, diff, test before/after, link to run; human approval gate; never merge | M | The missing standard delivery step; needs token scopes, branch naming, undo = close PR/delete branch |
| 3 | CI log ingestion: pull failing GitHub Actions run logs via API (or `gh run view --log-failed`) and feed to diagnosis; link run in PR | S to M | Moves from local pytest to what actually failed in CI; log truncation and secret redaction needed |
| 4 | Flaky-test check: rerun failing test N times before and after patch; classify flaky and skip patching | S | Avoids false fixes; `pytest-rerunfailures`-style reruns are simple |
| 5 | Switch whole-file JSON to search/replace or diff patches | S to M | Smaller diffs, easier review, less chance of unrelated rewrites |
| 6 | Multi-file patches | M | Raises success rate but increases review and revert complexity; do after guardrails |
| 7 | Regression-test generation | M to L | Valuable but risk of test overfitting and weak tests; needs human review |
| 8 | Other languages (JS/Jest etc.) | L | Needs per-language runner, sandbox, culprit heuristics |
| 9 | Dependency-update PRs (Dependabot-like) | M to L | Well served by Dependabot/Renovate already; low differentiation |

### Gaps
- Effort ratings are not from sources. No data found on real-world success rates of CI-failure fix bots (CodeRabbit and Copilot publish none in the pages retrieved).
