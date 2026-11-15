# Contributing
- Trunk-based: short-lived branches `feat|fix|docs|chore/<phase>-<topic>`, squash-merged PRs, one review.
- Conventional Commits (`feat(router): add llm fallback`), under 72 chars.
- `make check` must pass. Safety rule: no path may execute or revert without an approval record.
- No secrets in code, logs, prompts or fixtures. Update only the doc that owns the topic.
