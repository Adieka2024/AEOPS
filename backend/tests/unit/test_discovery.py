from pathlib import Path

from aeops.app import build_registry
from aeops.plugins.discovery import discover

GOOD = """
from pathlib import Path
from aeops.plugins.base import Diagnosis, ExecResult, Manifest, VerifyResult
from aeops.plugins.registry import load_manifest

class Hello:
    def __init__(self):
        self.manifest = load_manifest(Path(__file__).parent / "manifest.yaml")
    def diagnose(self, ctx, state): return Diagnosis(plugin="hello", summary="hi", healthy=True)
    def fingerprint(self, ctx, state): return "x"
    def propose(self, ctx, d): return None
    def execute(self, ctx, p): return ExecResult(ok=True)
    def verify(self, ctx, p): return VerifyResult(passed=True)
    def revert(self, ctx, p): return ExecResult(ok=True)
"""


def plugin(root: Path, folder: str, manifest: str, code: str = GOOD):
    d = root / folder
    d.mkdir(parents=True)
    (d / "manifest.yaml").write_text(manifest)
    (d / "adapter.py").write_text(code)


def test_builtin_plugins_are_discovered_without_code_in_app_py():
    adapters, errors = discover()
    assert {a.manifest.name for a in adapters} >= {"github", "aws", "database"} and errors == {}


def test_a_trusted_directory_plugin_is_loaded_and_registered(tmp_path):
    plugin(tmp_path, "hello", "name: hello\nkeywords: [hello]\nadapter: adapter:Hello\n")
    reg = build_registry(set(), [tmp_path])
    assert "hello" in reg.names() and not reg.is_enabled("hello") and reg.errors == {}
    assert build_registry({"hello"}, [tmp_path]).is_enabled("hello")


def test_bad_plugins_are_skipped_and_reported_not_fatal(tmp_path):
    plugin(
        tmp_path,
        "good",
        "name: good\nkeywords: [g]\nadapter: adapter:Hello\n".replace("good", "hello"),
    )
    plugin(tmp_path, "broken", "name: broken\nkeywords: [b]\nadapter: adapter:Missing\n")
    plugin(tmp_path, "dotted", "name: dotted\nkeywords: [d]\nadapter: os.path:join\n")
    plugin(tmp_path, "dup", "name: hello\nkeywords: [x]\nadapter: adapter:Hello\n")
    plugin(tmp_path, "yamlerr", "name: [unclosed\n")
    adapters, errors = discover([tmp_path])
    names = [a.manifest.name for a in adapters]
    assert names.count("hello") == 1 and "broken" not in names
    assert set(errors) == {"broken", "dotted", "good", "yamlerr"}  # "good" lost to "dup": same name


def test_manifest_only_folders_are_not_plugins(tmp_path):
    d = tmp_path / "stubby"
    d.mkdir()
    (d / "manifest.yaml").write_text("name: stubby\nkeywords: [s]\n")
    adapters, errors = discover([tmp_path])
    assert "stubby" not in [a.manifest.name for a in adapters] and "stubby" not in errors


def test_external_adapter_cannot_escape_its_folder(tmp_path):
    plugin(tmp_path, "sneaky", "name: sneaky\nkeywords: [s]\nadapter: ../adapter:Hello\n")
    assert "sneaky" in discover([tmp_path])[1]
