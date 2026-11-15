"""Minimal GitHub Actions REST client (read-only). Endpoints follow GitHub's REST docs:

  GET /repos/{o}/{r}/actions/runs            list runs (status, branch, per_page)
  GET /repos/{o}/{r}/actions/runs/{id}       one run (head_sha, conclusion, html_url)
  GET /repos/{o}/{r}/actions/runs/{id}/jobs  jobs of the latest attempt (conclusion, steps)
  GET /repos/{o}/{r}/actions/jobs/{id}/logs  302 to a short-lived plain-text URL (about 1 minute)

NOT verified against the live API in this repository (no token and no failed run were available);
the tests use a mocked transport. The token is only ever sent to the configured API host: the log
download follows the redirect WITHOUT credentials.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx

from aeops.plugins.ci.logs import MAX_LOG_BYTES

API_VERSION = "2026-03-10"  # value given on GitHub's REST docs pages for these endpoints
_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_RUN_URL = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/actions/runs/(\d+)"
)


class CiError(Exception):
    """Carries a safe, short message (never the token or response body)."""


def valid_repo(owner: str, repo: str) -> None:
    for part in (owner, repo):
        if not _NAME.match(part) or part in (".", ".."):
            raise CiError("invalid owner or repository name")


def parse_run_url(url: str) -> tuple[str, str, int]:
    m = _RUN_URL.match(url.strip())
    if not m:
        raise CiError("ci_run must look like https://github.com/<owner>/<repo>/actions/runs/<id>")
    valid_repo(m.group(1), m.group(2))
    return m.group(1), m.group(2), int(m.group(3))


class ActionsClient:
    def __init__(
        self,
        token: str,
        api_url: str = "https://api.github.com",
        http_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        if urlparse(api_url).scheme != "https":
            raise CiError("the GitHub API URL must use https")
        self._token = token
        self._base = api_url.rstrip("/")
        self._factory = http_factory or (lambda: httpx.Client(timeout=20.0))

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }

    def _get(self, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        with self._factory() as http:
            resp = http.get(
                self._base + path, headers=self._headers(), params=params, follow_redirects=False
            )
        if resp.status_code in (401, 403, 404, 429):
            raise CiError(
                f"GitHub API returned HTTP {resp.status_code} "
                "(check the token's access and the run id)"
            )
        if resp.status_code >= 400:
            raise CiError(f"GitHub API returned HTTP {resp.status_code}")
        return resp

    def latest_failed_run(self, owner: str, repo: str, branch: str | None = None) -> dict[str, Any]:
        valid_repo(owner, repo)
        params: dict[str, Any] = {"status": "failure", "per_page": 1}
        if branch:
            params["branch"] = branch
        runs = (
            self._get(f"/repos/{owner}/{repo}/actions/runs", params).json().get("workflow_runs", [])
        )
        if not runs:
            raise CiError("no failed workflow run found")
        run: dict[str, Any] = runs[0]
        return run

    def get_run(self, owner: str, repo: str, run_id: int) -> dict[str, Any]:
        valid_repo(owner, repo)
        run: dict[str, Any] = self._get(f"/repos/{owner}/{repo}/actions/runs/{int(run_id)}").json()
        return run

    def failed_job(self, owner: str, repo: str, run_id: int) -> dict[str, Any] | None:
        valid_repo(owner, repo)
        jobs = (
            self._get(
                f"/repos/{owner}/{repo}/actions/runs/{int(run_id)}/jobs",
                {"filter": "latest", "per_page": 100},
            )
            .json()
            .get("jobs", [])
        )
        failed = [j for j in jobs if j.get("conclusion") in ("failure", "timed_out", "cancelled")]
        job: dict[str, Any] | None = failed[0] if failed else None
        return job

    def job_log(self, owner: str, repo: str, job_id: int) -> str:
        valid_repo(owner, repo)
        resp = self._get(f"/repos/{owner}/{repo}/actions/jobs/{int(job_id)}/logs")
        if resp.status_code == 302 or resp.is_redirect:
            location = resp.headers.get("location", "")
            if urlparse(location).scheme != "https":
                raise CiError("log download URL is not https")
            # no Authorization header: the signed URL is public and the token must not follow it
            with self._factory() as http:
                with http.stream("GET", location, follow_redirects=False) as dl:
                    if dl.status_code != 200:
                        raise CiError(f"log download returned HTTP {dl.status_code}")
                    chunks, size = [], 0
                    for chunk in dl.iter_bytes():
                        size += len(chunk)
                        chunks.append(chunk)
                        if size > MAX_LOG_BYTES:
                            break
            return b"".join(chunks)[-MAX_LOG_BYTES:].decode("utf-8", "replace")
        return resp.content[-MAX_LOG_BYTES:].decode("utf-8", "replace")

    def rate_limit(self) -> None:
        self._get("/rate_limit")  # read-only; used to validate the token
