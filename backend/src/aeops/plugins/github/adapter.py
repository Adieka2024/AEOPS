"""GitHub plugin adapter: diagnose with pytest, patch a file, verify with pytest, revert."""

from __future__ import annotations

import difflib
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

from aeops.errors import MissingCredential, ProposalRefused
from aeops.plugins.base import (
    Diagnosis,
    ExecResult,
    Manifest,
    Proposal,
    ToolSpec,
    ValidationResult,
    VerifyResult,
)
from aeops.plugins.github import depmap, prompts, tools
from aeops.plugins.github.guardrails import check_patch
from aeops.plugins.github.rest import GitHubApi, RestError, split_repo
from aeops.plugins.registry import load_manifest

MANIFEST = Path(__file__).parent / "manifest.yaml"
_DIRTY = (
    "your working tree has uncommitted changes to tracked files: commit or stash them first, "
    "so what is published equals the diff you approve"
)


def _norm_path(p: str) -> str:
    p = p.strip().replace("\\", "/")
    for prefix in ("a/", "b/", "./"):
        if p.startswith(prefix):
            p = p[len(prefix) :]
    return p


def _parse_json(text: str) -> dict[str, Any] | None:
    """Tolerate code fences, prose around the JSON and content given as a list of lines."""
    text = re.sub(r"```(?:json)?", "", text)
    decoder = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            obj, _ = decoder.raw_decode(text[m.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and {"file", "content"} <= obj.keys():
            if isinstance(obj["content"], list):
                obj["content"] = "\n".join(str(x) for x in obj["content"]) + "\n"
            if not isinstance(obj["content"], str) or not isinstance(obj["file"], str):
                return None
            return obj
    return None


class GitHubAdapter:
    def __init__(
        self,
        scope: str = "scoped",
        manifest_path: Path = MANIFEST,
        workspace: str = "workspace",
        http_factory: Any = None,
        api_url: str | None = None,
    ) -> None:
        """scope: "scoped" (tests + what they import) or "repo" (every .py file; coarser).

        ``manifest_path`` and ``workspace`` let a derived plugin (CI) keep its own identity and its
        own workspace directory, so two plugins never share state.
        """
        self.manifest: Manifest = load_manifest(manifest_path)
        self.name = self.manifest.name
        self.scope = scope
        self._ws_name = workspace
        self._http_factory = http_factory
        self._api_url = api_url or os.environ.get("GITHUB_API_URL", "https://api.github.com")

    # -- helpers ---------------------------------------------------------------------
    @staticmethod
    def _repo(state: dict[str, Any]) -> Path:
        return Path(state["target"]["repo"]).resolve()

    def _api(self, ctx: Any) -> GitHubApi:
        return GitHubApi(ctx.secret("GITHUB_TOKEN"), self._api_url, self._http_factory)

    def _workspace(self, ctx: Any) -> Path:
        return ctx.artifact_dir() / self._ws_name

    def _context(self, ctx: Any, target: str) -> list[str]:
        """Earlier findings and the files that import the target (from the knowledge store)."""
        out = [f"[{f['plugin']}] {f['summary']}" for f in ctx.findings]
        store = ctx.knowledge
        repo_key = str(Path(ctx.target["repo"]).resolve()) if ctx.target.get("repo") else None
        if store is not None and repo_key:
            mapping = store.get_dependency_map(repo_key)
            if mapping:
                deps = depmap.dependents(mapping, target)
                if deps:
                    out.append(f"{target} is imported by: {', '.join(deps)}")
        return out

    def tools(self) -> list[ToolSpec]:
        return [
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
        import shutil
        import tempfile

        from aeops.plugins.github.sandbox import SandboxUnavailable, wrap_command

        try:
            if not shutil.which("git"):
                return ValidationResult(ok=False, detail="git not found")
            wrap_command(["true"], Path(tempfile.gettempdir()))  # raises if no sandbox
        except SandboxUnavailable:
            return ValidationResult(ok=False, detail="no sandbox available")
        return ValidationResult(ok=True)

    def resources(self, target: dict[str, Any]) -> list[str]:
        return [f"repo:{Path(target['repo']).resolve()}"] if target.get("repo") else []

    # -- adapter methods -------------------------------------------------------------
    def fingerprint(self, ctx: Any, state: dict[str, Any]) -> str:
        if not state.get("target", {}).get("repo"):
            return "no-repo"
        repo = self._repo(state)
        if self.scope == "repo":
            return tools.fingerprint_repo(repo)
        gh = state.get("plugin_context", {}).get(self.name, {})
        target = (gh.get("diagnosis") or {}).get("data", {}).get("target_file")
        return tools.fingerprint_scoped(repo, [target] if target else None)

    def diagnose(self, ctx: Any, state: dict[str, Any]) -> Diagnosis:
        if not state.get("target", {}).get("repo"):
            return Diagnosis(
                plugin="github",
                summary="Please give the repository path in target.repo so I can run its tests.",
                healthy=True,
            )
        repo = self._repo(state)
        ws = tools.make_workspace(repo, self._workspace(ctx))
        if ctx.knowledge is not None:  # remember the import graph; read again at propose time
            ctx.knowledge.put_dependency_map(str(repo), depmap.build_dependency_map(ws))
        full = ctx.artifact_dir() / "pytest_output.txt"
        code, tail = tools.run_pytest(ws, save_to=full)
        if code == 0:
            return Diagnosis(
                plugin="github",
                summary="All tests pass; nothing to fix.",
                healthy=True,
                evidence_ref=str(full),
            )
        target = tools.choose_target_file(ws, tail)
        return Diagnosis(
            plugin="github",
            summary=f"Tests are failing (pytest exit {code}). Likely culprit: {target}.",
            healthy=False,
            evidence_ref=str(full),
            data={"exit_code": code, "log_tail": tail, "target_file": target},
        )

    def propose(self, ctx: Any, diagnosis: Diagnosis) -> Proposal | None:
        target = diagnosis.data.get("target_file")
        if not target:
            return None
        ws = self._workspace(ctx)
        original = (ws / target).read_text()
        chat = ctx.llm.large()
        reply = _parse_json(
            chat.complete(
                prompts.build(
                    diagnosis.data["log_tail"],
                    target,
                    original,
                    hint=ctx.knowledge_hint,
                    context=self._context(ctx, target),
                )
            )
        )
        if reply is None:  # retry once with a stricter prompt
            reply = _parse_json(
                chat.complete(
                    prompts.build(
                        diagnosis.data["log_tail"],
                        target,
                        original,
                        strict=True,
                        hint=ctx.knowledge_hint,
                        context=self._context(ctx, target),
                    )
                )
            )
        if reply is None:
            raise ValueError("model did not return valid JSON")
        if _norm_path(reply["file"]) != target:
            raise ProposalRefused(f"model edited {reply['file']!r} instead of {target!r}")
        new = str(reply["content"])
        if new.strip() == original.strip():
            return None
        if len(new) < 0.4 * len(original):
            raise ProposalRefused("model output looks truncated (much shorter than the file)")
        if original.endswith("\n") and not new.endswith("\n"):
            new += "\n"
        diff = "".join(
            difflib.unified_diff(
                original.splitlines(True), new.splitlines(True), f"a/{target}", f"b/{target}"
            )
        )
        check_patch(target, diff)
        branch = None
        deliver = ctx.target.get("deliver")
        if deliver == "branch":
            repo = Path(ctx.target["repo"]).resolve()
            if not tools.is_git_repo(repo):
                raise ProposalRefused(
                    "deliver=branch needs a git repository with at least one commit"
                )
            if tools.is_dirty(repo):
                raise ProposalRefused(_DIRTY)
            branch = f"aeops/{ctx.thread_id[:8]}"
            if tools.branch_exists(repo, branch):
                raise ProposalRefused(f"branch {branch} already exists")
        pr: dict[str, Any] | None = None
        if deliver == "pr":
            pr = self._plan_pr(ctx)
        elif deliver and deliver != "branch":
            raise ProposalRefused(f"unknown deliver mode {deliver!r}")
        where = f" and commit it to new branch {branch} in your repository" if branch else ""
        if pr:
            where = (
                f" and open a DRAFT pull request on {pr['repo']} (base {pr['base']}) "
                f"from new branch {pr['branch']}"
            )
        return Proposal(
            description=f"Patch {target}{where}: {reply.get('explanation', 'fix failing tests')}",
            diff_or_command=diff,
            reason=str(reply.get("explanation", "")),
            risk_level="medium" if pr else "low",  # publishing to a remote is a bigger step
            resources=[f"repo:{target}"] + ([f"pr:{pr['repo']}@{pr['base']}"] if pr else []),
            revert_action={
                "file": target,
                "original_content": original,
                "branch": branch,
                "pr": {"repo": pr["repo"], "branch": pr["branch"]} if pr else None,
            },
            revertible=True,
            permissions=["write:workspace"]
            + (["write:branch"] if branch else [])
            + (["write:pr"] if pr else []),
            payload={"file": target, "content": new, "branch": branch, "pr": pr},
        )

    def _plan_pr(self, ctx: Any) -> dict[str, Any]:
        """Checks done while proposing (read-only API calls): nothing is published here."""
        t = ctx.target
        try:
            owner, name = split_repo(str(t.get("pr_repo", "")))
        except RestError:
            raise ProposalRefused("deliver=pr needs target.pr_repo as 'owner/repo'") from None
        repo = Path(t["repo"]).resolve()
        if not tools.is_git_repo(repo):
            raise ProposalRefused("deliver=pr needs a git repository with at least one commit")
        try:
            api = self._api(ctx)
        except MissingCredential:
            raise ProposalRefused(
                "add credential GITHUB_TOKEN for this plugin to open pull requests"
            ) from None
        if tools.is_dirty(repo):
            raise ProposalRefused(_DIRTY)
        head = tools._git(repo, "rev-parse", "HEAD").strip()
        try:
            if not api.commit_exists(owner, name, head):
                raise ProposalRefused(
                    f"the remote {owner}/{name} does not have your local HEAD "
                    f"{head[:8]}: push it first"
                )
            base = str(t.get("pr_base") or api.default_branch(owner, name))
            branch = f"aeops/{ctx.thread_id[:8]}"
            if api.branch_sha(owner, name, branch) is not None:
                raise ProposalRefused(f"branch {branch} already exists on {owner}/{name}")
        except RestError as exc:
            raise ProposalRefused(str(exc)) from exc
        return {"repo": f"{owner}/{name}", "base": base, "branch": branch, "head_sha": head}

    def _publish(self, ctx: Any, proposal: Proposal) -> str:
        pr = proposal.payload["pr"]
        owner, name = split_repo(pr["repo"])
        repo = Path(ctx.target["repo"]).resolve()
        if tools._git(repo, "rev-parse", "HEAD").strip() != pr["head_sha"]:
            raise RestError("local HEAD changed since the proposal; nothing was published")
        api = self._api(ctx)
        api.create_branch(owner, name, pr["branch"], pr["head_sha"])
        try:
            return self._finish_pr(api, owner, name, proposal, pr)
        except (RestError, httpx.HTTPError):
            try:
                api.delete_branch(owner, name, pr["branch"])  # undo our own half-finished publish
            except (RestError, httpx.HTTPError):
                pass  # best effort; the revert card and the audit log still show what happened
            raise

    def _finish_pr(
        self, api: GitHubApi, owner: str, name: str, proposal: Proposal, pr: dict[str, Any]
    ) -> str:
        file_sha = api.file_sha(owner, name, proposal.payload["file"], pr["branch"])
        api.put_file(
            owner,
            name,
            proposal.payload["file"],
            proposal.payload["content"],
            f"fix: {proposal.description[:60]}\n\nProposed by AEOps; approved by a human.",
            pr["branch"],
            file_sha,
        )
        made = api.create_pr(
            owner,
            name,
            f"fix: {proposal.description[:80]}",
            pr["branch"],
            pr["base"],
            f"{proposal.reason}\n\nOpened as a DRAFT by AEOps after a human approved this exact "
            "change. The tests passed on a copy of the repository before publishing. "
            "Review before merging.",
        )
        return f"opened draft PR #{made['number']}: {made['html_url']}"

    def execute(self, ctx: Any, proposal: Proposal) -> ExecResult:
        ctx.require_approval("execute")
        ws = self._workspace(ctx)
        (ws / proposal.payload["file"]).write_text(proposal.payload["content"])
        patch = ctx.write_artifact("fix.patch", proposal.diff_or_command)
        if (proposal.payload.get("pr") or proposal.payload.get("branch")) and tools.is_dirty(
            Path(ctx.target["repo"]).resolve()
        ):
            return ExecResult(
                ok=False, detail="working tree changed after approval; nothing was published"
            )
        if proposal.payload.get("pr"):
            code, _ = tools.run_pytest(ws)  # validate BEFORE anything is published
            if code != 0:
                return ExecResult(
                    ok=False, detail="tests still fail with the patch; nothing was published"
                )
            try:
                detail = self._publish(ctx, proposal)
            except RestError as exc:
                return ExecResult(ok=False, detail=str(exc))
            except httpx.HTTPError as exc:
                return ExecResult(ok=False, detail=f"network error: {type(exc).__name__}")
            return ExecResult(ok=True, detail=detail, output_ref=patch)
        branch = proposal.payload.get("branch")
        if branch:
            tools.commit_to_new_branch(
                Path(ctx.target["repo"]).resolve(),
                branch,
                proposal.payload["file"],
                proposal.payload["content"],
                f"fix: {proposal.description[:60]}\n\nProposed by AEOps; approved by a human.",
            )
        return ExecResult(
            ok=True, detail=f"patched {proposal.payload['file']} in workspace", output_ref=patch
        )

    def verify(self, ctx: Any, proposal: Proposal) -> VerifyResult:
        code, tail = tools.run_pytest(
            self._workspace(ctx), save_to=ctx.artifact_dir() / "verify.txt"
        )
        return VerifyResult(passed=code == 0, detail=tail[-300:] if code else "all tests pass")

    def revert(self, ctx: Any, proposal: Proposal) -> ExecResult:
        ctx.require_approval("revert")
        ra = proposal.revert_action or {}
        (self._workspace(ctx) / ra["file"]).write_text(ra["original_content"])
        if ra.get("branch"):
            tools.delete_branch(Path(ctx.target["repo"]).resolve(), ra["branch"])
        if ra.get("pr"):
            owner, name = split_repo(ra["pr"]["repo"])
            api = self._api(ctx)
            found = api.find_pr(owner, name, ra["pr"]["branch"])
            if found is not None:
                if api.get_pr(owner, name, int(found["number"]))["merged"]:
                    return ExecResult(
                        ok=False,
                        detail="already merged: revert it with a new pull request",
                    )
                api.close_pr(owner, name, int(found["number"]))
                api.delete_branch(owner, name, ra["pr"]["branch"])  # only what we published
        return ExecResult(ok=True, detail=f"restored {ra['file']}")
