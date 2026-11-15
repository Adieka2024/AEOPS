# ruff: noqa: E501
import json
from pathlib import Path

from alembic.config import Config
from sqlalchemy import text

from aeops.persistence.db import make_engine, make_session_factory
from aeops.persistence.repos import (
    activate_plugin,
    grant_permissions,
    install_plugin,
    record_validation,
    sync_plugins,
)
from aeops.plugins.registry import PluginRegistry
from alembic import command
from tests.helpers import FakePlugin

ROOT = Path(__file__).resolve().parents[2]


def alembic_cfg(url):
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_migration_from_previous_revision_keeps_existing_plugins_working(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = alembic_cfg(url)
    command.upgrade(cfg, "6c7af0be1f8b")  # the schema before plugin lifecycle
    eng = make_engine(url)
    with eng.begin() as c:
        c.execute(
            text(
                "INSERT INTO plugins (name, keywords, required_credentials, permissions, enabled, version) "
                "VALUES ('old', '[]', '[]', '[\"read:repo\", \"write:workspace\"]', 1, '0.1')"
            )
        )
        c.execute(
            text(
                "INSERT INTO plugins (name, keywords, required_credentials, permissions, enabled, version) "
                "VALUES ('off', '[]', '[]', '[]', 0, '0.1')"
            )
        )
    command.upgrade(cfg, "head")
    with eng.connect() as c:
        rows = {
            r[0]: r
            for r in c.execute(
                text(
                    "SELECT name, enabled, installed, permissions_reviewed, granted_permissions FROM plugins"
                )
            )
        }
    assert rows["old"][1] == 1 and rows["old"][2] == 1 and rows["old"][3] == 1
    assert "write:workspace" in rows["old"][4]  # previously-active plugin keeps its capabilities
    assert rows["off"][1] == 0


def test_sync_seeds_untrusted_plugins_as_available_and_db_state_wins_on_restart(tmp_path):
    from aeops.persistence.db import migrate

    url = f"sqlite:///{tmp_path / 's.db'}"
    migrate(url)
    sf = make_session_factory(make_engine(url))

    def fresh():
        reg = PluginRegistry()
        reg.register(
            FakePlugin(name="a", keywords=["a"], perms=["read:x", "write:y"]), enabled=False
        )
        reg.register(FakePlugin(name="b", keywords=["b"], perms=["read:x"]), enabled=True)
        return reg

    reg = fresh()
    sync_plugins(sf, reg)
    assert reg.is_enabled("b") and not reg.is_enabled("a")
    assert reg.granted("b") == {"read:x"} and reg.granted("a") == set()
    install_plugin(sf, "a")
    grant_permissions(sf, reg, "a", ["read:x"])
    record_validation(sf, "a", True, "")
    activate_plugin(sf, reg, "a", [])
    reg2 = fresh()  # "restart": the code registers a as disabled again, the DB says active
    sync_plugins(sf, reg2)
    assert reg2.is_enabled("a") and reg2.granted("a") == {"read:x"}


def test_migration_translates_old_builtin_permissions_once(tmp_path):
    url = f"sqlite:///{tmp_path / 'v.db'}"
    cfg = alembic_cfg(url)
    command.upgrade(cfg, "6c7af0be1f8b")
    eng = make_engine(url)
    with eng.begin() as c:
        for name, perms, enabled in (
            ("github", '["repo:read", "repo:write-temp-clone"]', 1),
            ("aws", '["ec2:Describe*", "ec2:StartInstances"]', 0),
            ("custom", '["thing:read"]', 1),
        ):
            c.execute(
                text(
                    "INSERT INTO plugins (name, keywords, required_credentials, permissions, enabled, version) "
                    f"VALUES ('{name}', '[]', '[]', '{perms}', {enabled}, '0.1')"
                )
            )
    command.upgrade(cfg, "head")
    with eng.connect() as c:
        got = {
            r[0]: json.loads(r[1])
            for r in c.execute(text("SELECT name, granted_permissions FROM plugins"))
        }
    assert got["github"] == [
        "read:repo",
        "write:workspace",
        "write:branch",
    ]  # old capabilities, new names
    assert "write:ec2.start" in got["aws"] and "write:pr" not in got["github"]  # nothing extra
    assert got["custom"] == ["thing:read"]  # unknown plugins are left to the intersect-only sync


def test_sync_never_widens_a_grant_a_renamed_permission_loses_its_grant(tmp_path):
    from aeops.persistence.db import migrate

    url = f"sqlite:///{tmp_path / 'r.db'}"
    migrate(url)
    sf = make_session_factory(make_engine(url))
    reg = PluginRegistry()
    reg.register(FakePlugin(name="p", keywords=["p"], perms=["read:x", "write:y"]), enabled=False)
    sync_plugins(sf, reg)
    install_plugin(sf, "p")
    grant_permissions(sf, reg, "p", ["read:x"])  # an admin granted read only
    record_validation(sf, "p", True, "")
    activate_plugin(sf, reg, "p", [])
    renamed = (
        PluginRegistry()
    )  # the plugin's next version renames read:x -> read:z (and keeps write:y)
    renamed.register(
        FakePlugin(name="p", keywords=["p"], perms=["read:z", "write:y"]), enabled=False
    )
    sync_plugins(sf, renamed)
    assert renamed.granted("p") == set()  # NOT widened to everything requested
    sync_plugins(sf, renamed)  # and stays that way on every later start
    assert renamed.granted("p") == set()
    with sf() as s:
        from aeops.persistence.models import PluginRow

        assert s.get(PluginRow, "p").granted_permissions == []
