"""GitHub plugin adapter: diagnose with pytest, patch a file, verify with pytest, revert."""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Any

from aeops.errors import ProposalRefused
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
from aeops.plugins.registry import load_manifest

MANIFEST = Path(__file__).parent / "manifest.yaml"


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
    ) -> None:
        """scope: "scoped" (tests + what they import) or "repo" (every .py file; coarser).

        ``manifest_path`` and ``workspace`` let a derived plugin (CI) keep its own identity and its
        own workspace directory, so two plugins never share state.
        """
        self.manifest: Manifest = load_manifest(manifest_path)
        self.name = self.manifest.name
        self.scope = scope
        self._ws_name = workspace

    # -- helpers ---------------------------------------------------------------------
    @staticmethod
    def _repo(state: dict[str, Any]) -> Path:
        return Path(state["target"]["repo"]).resolve()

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
            branch = f"aeops/{ctx.thread_id[:8]}"
            if tools.branch_exists(repo, branch):
                raise ProposalRefused(f"branch {branch} already exists")
        elif deliver:
            raise ProposalRefused(f"unknown deliver mode {deliver!r}")
        where = f" and commit it to new branch {branch} in your repository" if branch else ""
        return Proposal(
            description=f"Patch {target}{where}: {reply.get('explanation', 'fix failing tests')}",
            diff_or_command=diff,
            reason=str(reply.get("explanation", "")),
            risk_level="low",
            resources=[f"repo:{target}"],
            revert_action={"file": target, "original_content": original, "branch": branch},
            revertible=True,
            permissions=["write:workspace"] + (["write:branch"] if branch else []),
            payload={"file": target, "content": new, "branch": branch},
        )

    def execute(self, ctx: Any, proposal: Proposal) -> ExecResult:
        ctx.require_approval("execute")
        ws = self._workspace(ctx)
        (ws / proposal.payload["file"]).write_text(proposal.payload["content"])
        patch = ctx.write_artifact("fix.patch", proposal.diff_or_command)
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
        return ExecResult(ok=True, detail=f"restored {ra['file']}")
