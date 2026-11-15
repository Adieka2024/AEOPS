"""AWS plugin: EC2 state, CloudWatch alarms and one security-group rule.

Actions: start instance, reboot instance, restore a missing ingress rule. Each action stores its
inverse up front. Terminate is deliberately never offered. Use read-only IAM for diagnose and a
separate policy for actions in a real account (see docs/plugins.md).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import boto3

from aeops.plugins.base import (
    Diagnosis,
    ExecResult,
    Manifest,
    Proposal,
    ToolSpec,
    ValidationResult,
    VerifyResult,
)
from aeops.plugins.registry import load_manifest

MANIFEST = Path(__file__).parent / "manifest.yaml"


def _client(ctx: Any, state_or_target: dict[str, Any], service: str) -> Any:
    region = state_or_target.get("region", "us-east-1")
    return boto3.client(
        service,
        region_name=region,
        aws_access_key_id=ctx.secret("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=ctx.secret("AWS_SECRET_ACCESS_KEY"),
    )


def _instance_state(ec2: Any, instance_id: str) -> str:
    resp = ec2.describe_instances(InstanceIds=[instance_id])
    return str(resp["Reservations"][0]["Instances"][0]["State"]["Name"])


def _has_rule(ec2: Any, rule: dict[str, Any]) -> bool:
    sg = ec2.describe_security_groups(GroupIds=[rule["group_id"]])["SecurityGroups"][0]
    for perm in sg["IpPermissions"]:
        if perm.get("FromPort") == rule["port"] and any(
            r["CidrIp"] == rule["cidr"] for r in perm.get("IpRanges", [])
        ):
            return True
    return False


def _perm(rule: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "IpProtocol": "tcp",
            "FromPort": rule["port"],
            "ToPort": rule["port"],
            "IpRanges": [{"CidrIp": rule["cidr"]}],
        }
    ]


class AwsAdapter:
    def __init__(self) -> None:
        self.manifest: Manifest = load_manifest(MANIFEST)

    @staticmethod
    def _t(state: dict[str, Any]) -> dict[str, Any]:
        return dict(state.get("target", {}))

    def tools(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="describe_instance", description="EC2 instance state", permission="read:ec2"
            ),
            ToolSpec(
                name="describe_alarms",
                description="CloudWatch alarms on the instance",
                permission="read:cloudwatch",
            ),
            ToolSpec(
                name="start_instance",
                description="Start a stopped instance",
                permission="write:ec2.start",
                mutating=True,
            ),
            ToolSpec(
                name="reboot_instance",
                description="Reboot an instance",
                permission="write:ec2.reboot",
                mutating=True,
            ),
            ToolSpec(
                name="authorize_ingress",
                description="Add one ingress rule",
                permission="write:sg.ingress",
                mutating=True,
            ),
        ]

    def validate(self, ctx: Any) -> ValidationResult:
        try:  # read-only call; only the error TYPE is reported
            _client(ctx, {}, "ec2").describe_regions(RegionNames=["us-east-1"])
        except Exception as exc:  # noqa: BLE001
            return ValidationResult(ok=False, detail=type(exc).__name__)
        return ValidationResult(ok=True)

    def resources(self, target: dict[str, Any]) -> list[str]:
        out = [f"ec2:{target['instance_id']}"] if target.get("instance_id") else []
        if target.get("expected_ingress"):
            out.append(f"sg:{target['expected_ingress']['group_id']}")
        return out

    def _alarms(self, ctx: Any, t: dict[str, Any]) -> list[str]:
        cw = _client(ctx, t, "cloudwatch")
        resp = cw.describe_alarms(StateValue="ALARM")
        iid = t.get("instance_id")
        return sorted(  # only alarms on THIS instance; unrelated alarms must not trigger a reboot
            a["AlarmName"]
            for a in resp["MetricAlarms"]
            if any(
                d.get("Name") == "InstanceId" and d.get("Value") == iid
                for d in a.get("Dimensions", [])
            )
        )

    def fingerprint(self, ctx: Any, state: dict[str, Any]) -> str:
        t = self._t(state)
        if not t.get("instance_id"):
            return "no-target"
        ec2 = _client(ctx, t, "ec2")
        parts: dict[str, Any] = {"instance": _instance_state(ec2, t["instance_id"])}
        if t.get("expected_ingress"):
            parts["rule"] = _has_rule(ec2, t["expected_ingress"])
        parts["alarms"] = self._alarms(ctx, t)
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]

    def diagnose(self, ctx: Any, state: dict[str, Any]) -> Diagnosis:
        t = self._t(state)
        if not t.get("instance_id"):
            return Diagnosis(
                plugin="aws",
                summary="Please give target.instance_id (and optionally region) to inspect.",
                healthy=True,
            )
        ec2 = _client(ctx, t, "ec2")
        inst = _instance_state(ec2, t["instance_id"])
        rule = t.get("expected_ingress")
        rule_ok = _has_rule(ec2, rule) if rule else True
        alarms = self._alarms(ctx, t)
        issues = []
        if inst != "running":
            issues.append(f"instance {t['instance_id']} is {inst}")
        if not rule_ok:
            issues.append(
                f"security group {rule['group_id']} lacks port {rule['port']} from {rule['cidr']}"
            )
        if inst == "running" and alarms:
            issues.append(f"alarms firing: {', '.join(alarms)}")
        data = {"instance_state": inst, "rule_ok": rule_ok, "alarms": alarms}
        if not issues:
            return Diagnosis(
                plugin="aws",
                summary="Instance running, rules and alarms fine.",
                healthy=True,
                data=data,
            )
        return Diagnosis(plugin="aws", summary="; ".join(issues) + ".", healthy=False, data=data)

    def propose(self, ctx: Any, diagnosis: Diagnosis) -> Proposal | None:
        t = ctx.target
        iid = t["instance_id"]
        d = diagnosis.data
        if d["instance_state"] == "stopped":
            return Proposal(
                description=f"Start instance {iid}",
                diff_or_command=f"ec2:StartInstances {iid}",
                reason="instance is stopped",
                risk_level="low",
                resources=[f"ec2:{iid}"],
                revert_action={"op": "stop", "instance_id": iid},
                revertible=True,
                permissions=["write:ec2.start"],
                payload={"op": "start", "instance_id": iid},
            )
        if not d["rule_ok"]:
            rule = t["expected_ingress"]
            return Proposal(
                description=(
                    f"Restore ingress tcp/{rule['port']} from {rule['cidr']} on {rule['group_id']}"
                ),
                diff_or_command=f"ec2:AuthorizeSecurityGroupIngress {json.dumps(rule)}",
                reason="expected ingress rule is missing",
                risk_level="high" if rule["cidr"] in ("0.0.0.0/0", "::/0") else "medium",
                resources=[f"sg:{rule['group_id']}"],
                revert_action={"op": "revoke", "rule": rule},
                revertible=True,
                permissions=["write:sg.ingress"],
                payload={"op": "authorize", "rule": rule},
            )
        if d["alarms"]:
            return Proposal(
                description=f"Reboot instance {iid}",
                diff_or_command=f"ec2:RebootInstances {iid}",
                reason=f"alarms firing: {', '.join(d['alarms'])}",
                risk_level="high",
                resources=[f"ec2:{iid}"],
                revert_action=None,
                revertible=False,  # a reboot cannot be undone
                permissions=["write:ec2.reboot"],
                payload={"op": "reboot", "instance_id": iid},
            )
        return None

    def _run(self, ctx: Any, op: dict[str, Any]) -> None:
        ec2 = _client(ctx, ctx.target, "ec2")
        kind = op["op"]
        if kind == "start":
            ec2.start_instances(InstanceIds=[op["instance_id"]])
        elif kind == "stop":
            ec2.stop_instances(InstanceIds=[op["instance_id"]])
        elif kind == "reboot":
            ec2.reboot_instances(InstanceIds=[op["instance_id"]])
        elif kind == "authorize":
            ec2.authorize_security_group_ingress(
                GroupId=op["rule"]["group_id"], IpPermissions=_perm(op["rule"])
            )
        elif kind == "revoke":
            ec2.revoke_security_group_ingress(
                GroupId=op["rule"]["group_id"], IpPermissions=_perm(op["rule"])
            )
        else:
            raise ValueError(f"unsupported op {kind}")

    def execute(self, ctx: Any, proposal: Proposal) -> ExecResult:
        ctx.require_approval("execute")
        self._run(ctx, proposal.payload)
        return ExecResult(ok=True, detail=proposal.description)

    def verify(self, ctx: Any, proposal: Proposal) -> VerifyResult:
        ec2 = _client(ctx, ctx.target, "ec2")
        op = proposal.payload
        if op["op"] == "start":
            ok = _instance_state(ec2, op["instance_id"]) in ("running", "pending")
        elif op["op"] == "authorize":
            ok = _has_rule(ec2, op["rule"])
        else:
            ok = _instance_state(ec2, op["instance_id"]) == "running" and not self._alarms(
                ctx, ctx.target
            )
        return VerifyResult(passed=ok, detail="" if ok else "state did not recover")

    def revert(self, ctx: Any, proposal: Proposal) -> ExecResult:
        ctx.require_approval("revert")
        self._run(ctx, proposal.revert_action or {})
        return ExecResult(ok=True, detail="reverted")
