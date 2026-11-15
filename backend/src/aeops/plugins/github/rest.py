"""GitHub REST client for the one-file pull request flow (no git push, no token near git).

Endpoints (from GitHub's REST docs, API version header 2026-03-10):
  GET    /repos/{o}/{r}                      default_branch
  GET    /repos/{o}/{r}/commits/{sha}        does the remote have this commit?
  GET    /repos/{o}/{r}/git/ref/heads/{b}    object.sha            (404 = no such branch)
  POST   /repos/{o}/{r}/git/refs             {ref: refs/heads/<b>, sha}
  DELETE /repos/{o}/{r}/git/refs/heads/{b}   204
  GET    /repos/{o}/{r}/contents/{path}?ref= sha of the file on that branch
  PUT    /repos/{o}/{r}/contents/{path}      {message, content(base64), sha, branch} -> commit
  POST   /repos/{o}/{r}/pulls                {title, head, base, body, draft}
  GET    /repos/{o}/{r}/pulls?head=o:b&state=all   (list items have merged_at, not merged)
  GET    /repos/{o}/{r}/pulls/{n}            has `merged`
  PATCH  /repos/{o}/{r}/pulls/{n}            {state: closed}
Token permissions (fine-grained PAT, per the permissions page): Contents read+write, Pull requests
read+write. NOT verified against the live API in this repository; the tests use a mocked transport.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, urlparse

import httpx

API_VERSION = "2026-03-10"
_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,100}$")


class RestError(Exception):
    """A safe message only: never the token, never the response body."""


def valid_repo(owner: str, repo: str) -> None:
    for part in (owner, repo):
        if not _NAME.match(part) or part in (".", ".."):
            raise RestError("invalid owner or repository name")


def valid_branch(name: str) -> str:
    if not _BRANCH.match(name) or ".." in name or name.endswith((".lock", "/")):
        raise RestError("invalid branch name")
    return name


def split_repo(full: str) -> tuple[str, str]:
    owner, _, repo = full.partition("/")
    valid_repo(owner, repo)
    return owner, repo


class GitHubApi:
    def __init__(
        self,
        token: str,
        api_url: str = "https://api.github.com",
        http_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        if urlparse(api_url).scheme != "https":
            raise RestError("the GitHub API URL must use https")
        self._token, self._base = token, api_url.rstrip("/")
        self._factory = http_factory or (lambda: httpx.Client(timeout=20.0))

    def _req(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        ok: tuple[int, ...] = (200,),
        allow_404: bool = False,
    ) -> Any:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }
        with self._factory() as http:
            resp = http.request(
                method,
                self._base + path,
                headers=headers,
                params=params,
                json=body,
                follow_redirects=False,
            )
        if allow_404 and resp.status_code == 404:
            return None
        if resp.status_code not in ok:
            raise RestError(
                f"GitHub API returned HTTP {resp.status_code} for {method} "
                f"{path.split('?')[0][:60]}"
            )
        return resp.json() if resp.content else {}

    # -- reads ---------------------------------------------------------------------------------
    def default_branch(self, o: str, r: str) -> str:
        valid_repo(o, r)
        return valid_branch(str(self._req("GET", f"/repos/{o}/{r}")["default_branch"]))

    def commit_exists(self, o: str, r: str, sha: str) -> bool:
        valid_repo(o, r)
        if not re.fullmatch(r"[0-9a-f]{7,40}", sha):
            return False
        return self._req("GET", f"/repos/{o}/{r}/commits/{sha}", allow_404=True) is not None

    def branch_sha(self, o: str, r: str, branch: str) -> str | None:
        valid_repo(o, r)
        got = self._req(
            "GET",
            f"/repos/{o}/{r}/git/ref/heads/{quote(valid_branch(branch), safe='/')}",
            allow_404=True,
        )
        return None if got is None else str(got["object"]["sha"])

    def file_sha(self, o: str, r: str, path: str, branch: str) -> str:
        valid_repo(o, r)
        got = self._req(
            "GET", f"/repos/{o}/{r}/contents/{quote(path)}", params={"ref": valid_branch(branch)}
        )
        return str(got["sha"])

    def find_pr(self, o: str, r: str, branch: str) -> dict[str, Any] | None:
        valid_repo(o, r)
        prs = self._req(
            "GET",
            f"/repos/{o}/{r}/pulls",
            params={"head": f"{o}:{valid_branch(branch)}", "state": "all"},
        )
        return dict(prs[0]) if prs else None

    def get_pr(self, o: str, r: str, number: int) -> dict[str, Any]:
        valid_repo(o, r)
        pr: dict[str, Any] = self._req("GET", f"/repos/{o}/{r}/pulls/{int(number)}")
        return pr

    # -- writes (only ever called after a human approved the exact action) ---------------------
    def create_branch(self, o: str, r: str, branch: str, sha: str) -> None:
        valid_repo(o, r)
        self._req(
            "POST",
            f"/repos/{o}/{r}/git/refs",
            body={"ref": f"refs/heads/{valid_branch(branch)}", "sha": sha},
            ok=(201,),
        )

    def put_file(
        self, o: str, r: str, path: str, content: str, message: str, branch: str, sha: str
    ) -> str:
        valid_repo(o, r)
        body = {
            "message": message,
            "content": base64.b64encode(content.encode()).decode(),
            "sha": sha,
            "branch": valid_branch(branch),
        }
        got = self._req("PUT", f"/repos/{o}/{r}/contents/{quote(path)}", body=body, ok=(200, 201))
        return str(got["commit"]["sha"])

    def create_pr(
        self, o: str, r: str, title: str, head: str, base: str, body: str
    ) -> dict[str, Any]:
        valid_repo(o, r)
        pr: dict[str, Any] = self._req(
            "POST",
            f"/repos/{o}/{r}/pulls",
            body={
                "title": title[:200],
                "head": valid_branch(head),
                "base": valid_branch(base),
                "body": body[:3000],
                "draft": True,
            },
            ok=(201,),
        )
        return pr

    def close_pr(self, o: str, r: str, number: int) -> None:
        valid_repo(o, r)
        self._req("PATCH", f"/repos/{o}/{r}/pulls/{int(number)}", body={"state": "closed"})

    def delete_branch(self, o: str, r: str, branch: str) -> None:
        valid_repo(o, r)
        self._req(
            "DELETE",
            f"/repos/{o}/{r}/git/refs/heads/{quote(valid_branch(branch), safe='/')}",
            ok=(204,),
            allow_404=True,
        )
