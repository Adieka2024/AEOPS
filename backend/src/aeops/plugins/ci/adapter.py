"""CI plugin: read a failed GitHub Actions run, reproduce it locally, fix what is fixable.

Fixable = a Python test or syntax failure that ALSO fails when the tests are run locally (in the
sandbox) at the commit the run used. Everything else (dependency, workflow, timeout, permissions,
lint, unknown) gets a diagnosis with advice and no action. The patch, approval, undo, branch
delivery and commit-time validation are inherited from the GitHub plugin; this class only adds
where the failure comes from and the checks that make "fixed" mean something.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import httpx

from aeops.errors import MissingCredential
from aeops.plugins.base import Diagnosis, Proposal, ToolSpec, ValidationResult
from aeops.plugins.ci import logs
from aeops.plugins.ci.client import ActionsClient, CiError, parse_run_url, valid_repo
from aeops.plugins.github import depmap, tools
from aeops.plugins.github.adapter import GitHubAdapter

MANIFEST = Path(__file__).parent / "manifest.yaml"


class _NoSource(Exception):
    pass


class CiAdapter(GitHubAdapter):
    def __init__(
        self,
        scope: str = "scoped",
        http_factory: Any = None,
        api_url: str | None = None,
    ) -> None:
        super().__init__(scope, MANIFEST, "workspace-ci", http_factory, api_url)

    # -- where the log comes from --------------------------------------------------------------
    def _client(self, ctx: Any) -> ActionsClient:
        return ActionsClient(ctx.secret("GITHUB_TOKEN"), self._api_url, self._http_factory)

    def _fetch_log(self, ctx: Any, t: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if isinstance(t.get("ci_log_text"), str):
            return t["ci_log_text"][-logs.MAX_LOG_BYTES :], {}
        if t.get("ci_log"):
            path = Path(str(t["ci_log"])).resolve()
            if not path.is_file() or path.stat().st_size > 20 * logs.MAX_LOG_BYTES:
                raise CiError("ci_log must be an existing log file of reasonable size")
            return path.read_text(errors="replace")[-logs.MAX_LOG_BYTES :], {}
        if t.get("ci_run") or t.get("ci_repo"):
            if t.get("ci_run"):
                owner, repo, run_id = parse_run_url(str(t["ci_run"]))
            else:
                owner, _, repo = str(t["ci_repo"]).partition("/")
                valid_repo(owner, repo)
                run_id = int(t["ci_run_id"]) if t.get("ci_run_id") else 0
            client = self._client(ctx)
            run = (
                client.get_run(owner, repo, run_id)
                if run_id
                else client.latest_failed_run(owner, repo, t.get("ci_branch"))
            )
            job = client.failed_job(owner, repo, int(run["id"]))
            if job is None:
                raise CiError("the run has no failed job")
            text = client.job_log(owner, repo, int(job["id"]))
            meta = {
                "run_id": run["id"],
                "head_sha": run.get("head_sha"),
                "head_branch": run.get("head_branch"),
                "job": job.get("name"),
                "url": run.get("html_url"),
                "conclusion": job.get("conclusion"),
            }
            return text, meta
        raise _NoSource

    # -- plugin contract -----------------------------------------------------------------------
    def tools(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="read_ci_log",
                description="Failed job log of a workflow run",
                permission="read:ci_logs",
            ),
            ToolSpec(
                name="run_tests", description="pytest in a sandboxed copy", permission="read:repo"
            ),
            ToolSpec(
                name="patch_file",
                description="Patch one file in the workspace copy",
                permission="write:workspace",
                mutating=True,
            ),
            ToolSpec(
                name="commit_branch",
                description="Commit the fix to a new local branch",
                permission="write:branch",
                mutating=True,
            ),
        ]

    def validate(self, ctx: Any) -> ValidationResult:
        try:
            token = ctx.secret("GITHUB_TOKEN")
        except MissingCredential:
            return ValidationResult(ok=True, detail="no token: only local logs can be read")
        try:
            ActionsClient(token, self._api_url, self._http_factory).rate_limit()
        except (CiError, httpx.HTTPError) as exc:
            return ValidationResult(ok=False, detail=type(exc).__name__)
        return ValidationResult(ok=True)

    def _pick_file(self, ws: Path, analysis: logs.LogAnalysis, local_tail: str) -> str | None:
        files = tools._py_files(ws)
        for cand in analysis.files:  # only paths that exist in the checkout, never invented ones
            if cand in files and not tools.is_helper(cand):
                return cand
            same = [f for f in files if Path(f).name == Path(cand).name and not tools.is_helper(f)]
            if len(same) == 1:
                return same[0]
        return tools.choose_target_file(ws, local_tail)

    def _note(self, summary: str, **data: Any) -> Diagnosis:
        return Diagnosis(plugin=self.name, summary=summary, healthy=True, data=data)

    def diagnose(self, ctx: Any, state: dict[str, Any]) -> Diagnosis:
        t = state.get("target", {})
        if not t.get("repo"):
            return self._note(
                "Give target.repo: a local checkout of the repository the run belongs to."
            )
        try:
            raw, meta = self._fetch_log(ctx, t)
        except _NoSource:
            return self._note(
                "Give the failed run as target.ci_run (a run URL), target.ci_log (a log file) "
                "or target.ci_log_text (pasted log)."
            )
        except MissingCredential:
            return self._note(
                "Add credential GITHUB_TOKEN for plugin ci, or pass the log yourself."
            )
        except (CiError, httpx.HTTPError, ValueError) as exc:
            msg = str(exc) if isinstance(exc, CiError) else type(exc).__name__
            return self._note(f"Could not read the CI run: {msg}")

        analysis = logs.analyze(raw, meta.get("conclusion"))
        evidence = ctx.write_artifact("ci_log.txt", logs.clean(raw)[-logs.MAX_LOG_BYTES :])
        info = {
            "kind": analysis.kind,
            "failed_step": analysis.failed_step,
            "run": meta,
            "log_hash": hashlib.sha256(raw.encode()).hexdigest()[:16],
        }
        if analysis.kind == "none":
            return Diagnosis(
                plugin=self.name,
                summary="The log shows no failed step.",
                healthy=True,
                evidence_ref=evidence,
                data=info,
            )
        step = f"'{analysis.failed_step}'" if analysis.failed_step else "a step"
        if not analysis.fixable:
            return Diagnosis(
                plugin=self.name,
                healthy=True,
                evidence_ref=evidence,
                data=info,
                summary=(
                    f"CI failed in {step}: {analysis.kind}. No automatic fix. {analysis.advice}"
                ),
            )
        repo = self._repo(state)
        if meta.get("head_sha") and tools.is_git_repo(repo):
            head = tools._git(repo, "rev-parse", "HEAD").strip()
            if head != meta["head_sha"]:
                return Diagnosis(
                    plugin=self.name,
                    healthy=True,
                    evidence_ref=evidence,
                    data=info,
                    summary=(
                        f"The run used commit {str(meta['head_sha'])[:8]} but your checkout is at "
                        f"{head[:8]}. Check out the failing commit first; refusing to guess."
                    ),
                )
        ws = tools.make_workspace(repo, self._workspace(ctx))
        if ctx.knowledge is not None:
            ctx.knowledge.put_dependency_map(str(repo), depmap.build_dependency_map(ws))
        code, local_tail = tools.run_pytest(ws, save_to=ctx.artifact_dir() / "reproduce.txt")
        if code == 0:
            return Diagnosis(
                plugin=self.name,
                healthy=True,
                evidence_ref=evidence,
                data=info,
                summary=(
                    f"CI failed in {step} ({analysis.kind}) but the tests pass locally at this "
                    "checkout. Not reproducible here (flaky test, environment, or another commit)."
                ),
            )
        ci_ids = logs.failed_test_ids(logs.clean(raw))
        local_ids = logs.failed_test_ids((ctx.artifact_dir() / "reproduce.txt").read_text())
        if ci_ids and local_ids and not ci_ids & local_ids:
            return Diagnosis(
                plugin=self.name,
                healthy=True,
                evidence_ref=evidence,
                data=info,
                summary=(
                    f"CI failed {', '.join(sorted(ci_ids)[:3])} but locally a different test "
                    f"fails ({', '.join(sorted(local_ids)[:3])}). Not the same failure, so no "
                    "fix is proposed."
                ),
            )
        same = "the same failing test reproduces" if ci_ids & local_ids else "a failure reproduces"
        target = self._pick_file(ws, analysis, local_tail)
        return Diagnosis(
            plugin=self.name,
            healthy=False,
            evidence_ref=evidence,
            summary=(
                f"CI failed in {step} ({analysis.kind}) and {same} locally. "
                f"Likely culprit: {target}."
            ),
            data={
                **info,
                "exit_code": code,
                "target_file": target,
                "log_tail": analysis.tail,
                "reproduced": True,
            },
        )

    def fingerprint(self, ctx: Any, state: dict[str, Any]) -> str:
        base = super().fingerprint(ctx, state)
        diag = state.get("plugin_context", {}).get(self.name, {}).get("diagnosis") or {}
        info = diag.get("data", {})
        extra = f"{info.get('log_hash', '')}:{(info.get('run') or {}).get('run_id', '')}"
        return hashlib.sha256(f"{base}:{extra}".encode()).hexdigest()[:16]

    def propose(self, ctx: Any, diagnosis: Diagnosis) -> Proposal | None:
        if not diagnosis.data.get("reproduced"):
            return None  # never patch a failure that was not reproduced locally
        proposal = super().propose(ctx, diagnosis)
        if proposal is not None:
            proposal.payload["kind"] = diagnosis.data.get("kind")
        return proposal
