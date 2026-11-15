# Vision

AEOps is the first step toward a **plugin-driven engineering platform**: it understands codebases,
cloud, CI/CD and databases through plugins, and acts like a careful engineering team member rather
than a coding assistant. [architecture.md](architecture.md) maps each part below to code and says
what is built, partial or planned.

## Principles
- **No capabilities by default.** Everything the platform can do comes from an installed, approved plugin. Without an AWS plugin it cannot touch AWS; without a database plugin it cannot touch a database.
- **Plugin = credentials + permissions + tools + workflow + knowledge.** Install -> collect credentials -> request permissions -> validate the connection -> register tools -> activate.
- **Least privilege.** A plugin only gets the permissions an admin explicitly grants; agents never see raw credentials; dangerous actions need a human.
- **Ephemeral workspaces.** A repository is copied only when needed, analysed, fixed, validated, delivered (patch, branch or pull request) and the copy is deleted. Only metadata, evidence and knowledge stay.
- **Knowledge layer.** Embeddings and records of incidents, fixes and dependency maps feed later diagnoses; recalled knowledge is a suggestion and never skips approval.
- **Orchestrator.** Receives a request, classifies the problem, selects plugins, orders or parallelises them, passes findings between them and manages approvals.
- **Validate before publishing.** Reproduce the failure, run the tests on the patch, and only then create the branch or pull request.

## Target plugin catalogue (long term)
GitHub, GitHub Actions, GitLab, AWS, Azure, GCP, Kubernetes, Docker, Terraform, Jenkins, MongoDB,
PostgreSQL, Redis, Datadog, Grafana, Prometheus, Slack, Teams, security scanning, documentation.
Built today: **github, ci (GitHub Actions), aws, database (PostgreSQL)**.

## One deliberate difference from the first vision draft
The first draft said only *dangerous* actions need approval. This project asks a human to approve
**every** action and every revert, because the project's claim is a governed approval-and-recovery
layer. Autonomy tiers would be a later, separate decision.

## Long-term
An engineering operating system covering development, cloud, Kubernetes, databases, monitoring,
security, CI/CD and documentation through coordinated plugins, with a plugin marketplace. None of
that beyond the items marked built in [architecture.md](architecture.md) exists yet.
