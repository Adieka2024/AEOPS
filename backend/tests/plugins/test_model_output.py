"""The patch parser must survive the messy output real models produce."""

import json

import pytest

from aeops.errors import ProposalRefused
from aeops.plugins.github.adapter import GitHubAdapter, _norm_path, _parse_json


def j(**kw):
    return json.dumps({"file": "stats.py", "content": "x = 1\n", "explanation": "e", **kw})


@pytest.mark.parametrize(
    "raw",
    [
        j(),
        "```json\n" + j() + "\n```",
        "Here is the fix:\n" + j() + "\nHope that helps! {not json}",
        'noise {"a": 1} ' + j(),
        j(content=["x = 1"]),
    ],
)
def test_parses_fences_prose_and_line_lists(raw):
    out = _parse_json(raw)
    assert out is not None and out["file"] == "stats.py" and out["content"].strip() == "x = 1"


@pytest.mark.parametrize(
    "raw", ["", "no json here", '{"file": "a.py"}', '{"file": 3, "content": 4}', "{broken"]
)
def test_rejects_unusable_output(raw):
    assert _parse_json(raw) is None


def test_path_normalisation():
    assert _norm_path("a/stats.py") == "stats.py" and _norm_path("./pkg/x.py") == "pkg/x.py"


class Chat:
    def __init__(self, replies):
        self.replies = list(replies)

    def complete(self, prompt):
        return self.replies.pop(0)


class Ctx:
    def __init__(self, ws, chat):
        self._ws, self._chat = ws, chat
        self.knowledge_hint = None
        self.target = {}
        self.findings = []
        self.knowledge = None
        self.thread_id = "t"

    def artifact_dir(self):
        return self._ws.parent

    @property
    def llm(self):
        chat = self._chat
        return type("L", (), {"large": lambda self: chat})()


def _diagnosis():
    from aeops.plugins.base import Diagnosis

    return Diagnosis(
        plugin="github", summary="s", data={"target_file": "stats.py", "log_tail": "x"}
    )


def _ctx(tmp_path, replies):
    ws = tmp_path / "workspace"
    ws.mkdir(exist_ok=True)
    (ws / "stats.py").write_text("def a():\n    return 1\n" * 10)
    return Ctx(ws, Chat(replies))


def test_retries_once_on_invalid_json_then_succeeds(tmp_path):
    good = json.dumps({"file": "stats.py", "content": "def a():\n    return 2\n" * 10})
    p = GitHubAdapter().propose(_ctx(tmp_path, ["garbage", good]), _diagnosis())
    assert p is not None and "return 2" in p.payload["content"]


def test_two_bad_replies_fail_without_a_proposal(tmp_path):
    with pytest.raises(ValueError):
        GitHubAdapter().propose(_ctx(tmp_path, ["bad", "worse"]), _diagnosis())


def test_wrong_file_truncated_and_unchanged_outputs(tmp_path):
    wrong = json.dumps({"file": "other.py", "content": "x"})
    with pytest.raises(ProposalRefused):
        GitHubAdapter().propose(_ctx(tmp_path, [wrong]), _diagnosis())
    short = json.dumps({"file": "stats.py", "content": "x = 1\n"})
    with pytest.raises(ProposalRefused):
        GitHubAdapter().propose(_ctx(tmp_path, [short]), _diagnosis())
    same = json.dumps({"file": "stats.py", "content": "def a():\n    return 1\n" * 10})
    assert GitHubAdapter().propose(_ctx(tmp_path, [same]), _diagnosis()) is None


def test_prefixed_path_from_model_is_accepted(tmp_path):
    reply = json.dumps({"file": "a/stats.py", "content": "def a():\n    return 3\n" * 10})
    assert GitHubAdapter().propose(_ctx(tmp_path, [reply]), _diagnosis()) is not None
