import pytest


def start(api, headers, msg="my widget is broken", target=None):
    r = api.c.post("/api/sessions", json={"message": msg, "target": target}, headers=headers)
    assert r.status_code == 202, r.text
    return r.json()["thread_id"]


def decide(api, headers, tid, action_id, decision="approve", kind="execute"):
    return api.c.post(
        f"/api/sessions/{tid}/decisions",
        json={"action_id": action_id, "kind": kind, "decision": decision},
        headers=headers,
    )


def test_login_and_401s(fake_api):
    assert (
        fake_api.c.post(
            "/api/auth/login", json={"username": "alice", "password": "bad"}
        ).status_code
        == 401
    )
    assert fake_api.c.get("/api/plugins").status_code == 401
    assert (
        fake_api.c.get("/api/plugins", headers={"Authorization": "Bearer junk"}).status_code == 401
    )
    h = fake_api.login("alice", "pw")
    assert fake_api.c.get("/api/plugins", headers=h).status_code == 200


def test_health(fake_api):
    r = fake_api.c.get("/api/health")
    assert r.status_code == 200 and r.json()["db"] == "ok"


def test_plugins_enable_disable_admin_only(fake_api):
    user, admin = fake_api.login("alice", "pw"), fake_api.login("admin", "adminpw")
    assert fake_api.c.post("/api/plugins/aws/enable", headers=user).status_code == 403
    r = fake_api.c.post("/api/plugins/aws/enable", headers=admin)
    assert r.status_code == 200 and r.json()["enabled"] is True
    assert fake_api.c.post("/api/plugins/nope/enable", headers=admin).status_code == 404
    fake_api.c.post("/api/plugins/aws/disable", headers=admin)
    names = {p["name"]: p["enabled"] for p in fake_api.c.get("/api/plugins", headers=user).json()}
    assert names["aws"] is False


def test_credentials_never_echoed(make_api):
    from aeops.plugins.registry import PluginRegistry
    from tests.helpers import FakePlugin

    reg = PluginRegistry()
    reg.register(FakePlugin(creds=["API_KEY"]))
    api = make_api(reg)
    admin, user = api.login("admin", "adminpw"), api.login("alice", "pw")
    assert (
        api.c.put(
            "/api/plugins/fake/credentials", json={"API_KEY": "s3cret-canary"}, headers=user
        ).status_code
        == 403
    )
    r = api.c.put("/api/plugins/fake/credentials", json={"API_KEY": "s3cret-canary"}, headers=admin)
    assert r.json() == {"set": ["API_KEY"]}
    assert "s3cret-canary" not in r.text
    assert "s3cret-canary" not in api.c.get("/api/plugins", headers=admin).text
    assert (
        api.c.put("/api/plugins/fake/credentials", json={"BOGUS": "x"}, headers=admin).status_code
        == 422
    )


def test_full_flow_events_decisions_and_audit(fake_api):
    alice, bob, admin = (
        fake_api.login("alice", "pw"),
        fake_api.login("bob", "pw"),
        fake_api.login("admin", "adminpw"),
    )
    tid = start(fake_api, alice)
    got = fake_api.c.get(f"/api/sessions/{tid}", headers=alice).json()
    assert got["session"]["status"] == "waiting_followup"
    assert got["pending_interrupt"]["type"] == "followup_required"

    r = fake_api.c.post(f"/api/sessions/{tid}/messages", json={"message": "fix it"}, headers=alice)
    assert r.status_code == 202
    got = fake_api.c.get(f"/api/sessions/{tid}", headers=alice).json()  # a refresh keeps the card
    card = got["pending_interrupt"]
    assert card["type"] == "approval_required" and card["risk_level"] == "low"
    aid = card["action_id"]

    assert decide(fake_api, bob, tid, aid).status_code == 403  # non-owner
    assert fake_api.fake.executes == 0
    assert decide(fake_api, alice, tid, "wrong-id").status_code == 409
    assert decide(fake_api, alice, tid, aid, kind="revert").status_code == 409
    assert decide(fake_api, alice, tid, aid).status_code == 202
    assert fake_api.fake.executes == 1
    assert decide(fake_api, alice, tid, aid).status_code == 409  # double click

    types = [e["type"] for e in fake_api.ws_events(tid, alice, 9)]
    assert types[:3] == ["routed", "diagnosis", "followup_required"]
    assert "approval_required" in types and "executed" in types and "verified" in types
    assert (
        fake_api.c.get(f"/api/sessions/{tid}", headers=alice).json()["session"]["status"] == "done"
    )

    rows = fake_api.c.get(f"/api/audit?thread_id={tid}", headers=alice).json()
    events = [r["event"] for r in rows]
    assert events[0] == "session_created" and "execute_decision" in events and "verified" in events
    assert fake_api.c.get(f"/api/audit?thread_id={tid}", headers=bob).status_code == 403
    assert fake_api.c.get(f"/api/audit?thread_id={tid}", headers=admin).status_code == 200
    assert [s["thread_id"] for s in fake_api.c.get("/api/sessions", headers=bob).json()] == []
    assert [s["thread_id"] for s in fake_api.c.get("/api/sessions", headers=alice).json()] == [tid]


def test_reject_via_api_executes_nothing(fake_api):
    alice = fake_api.login("alice", "pw")
    tid = start(fake_api, alice, "fix my widget")
    aid = fake_api.c.get(f"/api/sessions/{tid}", headers=alice).json()["pending_interrupt"][
        "action_id"
    ]
    assert decide(fake_api, alice, tid, aid, "reject").status_code == 202
    assert fake_api.fake.executes == 0
    assert (
        fake_api.c.get(f"/api/sessions/{tid}", headers=alice).json()["session"]["status"] == "done"
    )


def test_expired_session_410(fake_api):
    alice = fake_api.login("alice", "pw")
    tid = start(fake_api, alice, "fix my widget")
    aid = fake_api.c.get(f"/api/sessions/{tid}", headers=alice).json()["pending_interrupt"][
        "action_id"
    ]
    fake_api.expire(tid)
    assert decide(fake_api, alice, tid, aid).status_code == 410
    assert (
        fake_api.c.post(
            f"/api/sessions/{tid}/messages", json={"message": "x"}, headers=alice
        ).status_code
        == 410
    )
    assert fake_api.fake.executes == 0


def test_message_when_not_waiting_is_409_and_unknown_session_404(fake_api):
    alice = fake_api.login("alice", "pw")
    tid = start(fake_api, alice, "fix my widget")  # waiting for approval, not a follow-up
    assert (
        fake_api.c.post(
            f"/api/sessions/{tid}/messages", json={"message": "x"}, headers=alice
        ).status_code
        == 409
    )
    assert fake_api.c.get("/api/sessions/nope", headers=alice).status_code == 404


def test_missing_plugin_reply_over_ws(fake_api):
    alice = fake_api.login("alice", "pw")
    tid = start(fake_api, alice, "ec2 instance is down")
    evs = fake_api.ws_events(tid, alice, 3)
    assert [e["type"] for e in evs] == ["routed", "reply", "closed"]
    assert evs[1]["data"]["text"] == "please enable the aws plugin"


def test_ws_rejects_bad_token_and_non_owner(fake_api):
    from starlette.websockets import WebSocketDisconnect

    alice, bob = fake_api.login("alice", "pw"), fake_api.login("bob", "pw")
    tid = start(fake_api, alice)
    with pytest.raises(WebSocketDisconnect):
        with fake_api.c.websocket_connect(f"/api/ws/sessions/{tid}?token=bad") as ws:
            ws.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with fake_api.c.websocket_connect(
            f"/api/ws/sessions/{tid}?token={bob['Authorization'].split()[1]}"
        ) as ws:
            ws.receive_json()


def test_empty_message_rejected(fake_api):
    alice = fake_api.login("alice", "pw")
    assert fake_api.c.post("/api/sessions", json={"message": ""}, headers=alice).status_code == 422


def test_demo_walkthrough_over_http_with_github_plugin(make_api, demo_repo):
    from aeops.app import build_registry

    api = make_api(build_registry({"github"}))
    h = api.login("alice", "pw")
    tid = start(api, h, "there is a bug in my code", {"repo": str(demo_repo)})
    api.c.post(f"/api/sessions/{tid}/messages", json={"message": "fix it"}, headers=h)
    card = api.c.get(f"/api/sessions/{tid}", headers=h).json()["pending_interrupt"]
    assert "stats.py" in card["description"]
    decide(api, h, tid, card["action_id"])
    assert api.c.get(f"/api/sessions/{tid}", headers=h).json()["session"]["status"] == "done"
    ws = api.tmp / "artifacts" / tid / "workspace" / "stats.py"
    assert "/ (len(items) + 1)" not in ws.read_text()
    assert (demo_repo / "stats.py").read_text().count("(len(items) + 1)") == 1  # checkout untouched


def test_repo_outside_allowed_roots_is_refused(make_api, tmp_path):
    from aeops.app import build_registry

    api = make_api(build_registry({"github"}))
    api.st.settings.allowed_repo_roots = str(tmp_path / "allowed")
    api.st.settings.app_env = "production"
    h = api.login("alice", "pw")
    r = api.c.post("/api/sessions", json={"message": "bug", "target": {"repo": "/etc"}}, headers=h)
    assert r.status_code == 403
    (tmp_path / "allowed").mkdir()
    r = api.c.post(
        "/api/sessions",
        json={
            "message": "there is a bug in my code",
            "target": {"repo": str(tmp_path / "allowed")},
        },
        headers=h,
    )
    assert r.status_code == 202


def test_high_risk_approval_needs_the_confirmation_code(make_api):
    from aeops.plugins.registry import PluginRegistry
    from tests.helpers import FakePlugin

    class Risky(FakePlugin):
        def propose(self, ctx, diagnosis):
            p = super().propose(ctx, diagnosis)
            return p.model_copy(
                update={"risk_level": "high", "revertible": False, "revert_action": None}
            )

    reg = PluginRegistry()
    fake = Risky()
    reg.register(fake)
    api = make_api(reg)
    fake.rt = api.st.rt
    h = api.login("alice", "pw")
    tid = start(api, h, "fix my widget")
    aid = api.c.get(f"/api/sessions/{tid}", headers=h).json()["pending_interrupt"]["action_id"]

    def post(confirm):
        body = {"action_id": aid, "kind": "execute", "decision": "approve", "confirm": confirm}
        return api.c.post(f"/api/sessions/{tid}/decisions", json=body, headers=h)

    assert post(None).status_code == 422 and post("nope").status_code == 422
    assert fake.executes == 0
    assert post(aid[-6:]).status_code == 202 and fake.executes == 1


def test_two_parallel_approvals_are_listed_and_decided_by_action_id(make_api):
    from aeops.plugins.registry import PluginRegistry
    from tests.integration.test_parallel import Res

    a, b = Res("alpha", "alpha", "a"), Res("beta", "beta", "b")
    reg = PluginRegistry()
    reg.register(a)
    reg.register(b)
    api = make_api(reg)
    a.rt = b.rt = api.st.rt
    h = api.login("alice", "pw")
    tid = start(api, h, "alpha and beta are broken, fix both", {"parallel": True})
    got = api.c.get(f"/api/sessions/{tid}", headers=h).json()
    cards = {c["plugin"]: c for c in got["pending_interrupts"]}
    assert set(cards) == {"alpha", "beta"} and got["session"]["status"] == "waiting_approval"
    assert decide(api, h, tid, "unknown").status_code == 409
    assert decide(api, h, tid, cards["beta"]["action_id"]).status_code == 202
    assert (a.executes, b.executes) == (0, 1)
    left = api.c.get(f"/api/sessions/{tid}", headers=h).json()
    assert [c["plugin"] for c in left["pending_interrupts"]] == ["alpha"]
    assert left["session"]["status"] == "waiting_approval"
    assert decide(api, h, tid, cards["alpha"]["action_id"], "reject").status_code == 202
    assert api.c.get(f"/api/sessions/{tid}", headers=h).json()["session"]["status"] == "done"


def test_session_mode_becomes_fix_after_the_follow_up(fake_api):
    alice = fake_api.login("alice", "pw")
    tid = start(fake_api, alice)  # diagnose only
    assert (
        fake_api.c.get(f"/api/sessions/{tid}", headers=alice).json()["session"]["mode"]
        == "diagnose_only"
    )
    fake_api.c.post(f"/api/sessions/{tid}/messages", json={"message": "fix it"}, headers=alice)
    assert fake_api.c.get(f"/api/sessions/{tid}", headers=alice).json()["session"]["mode"] == "fix"
