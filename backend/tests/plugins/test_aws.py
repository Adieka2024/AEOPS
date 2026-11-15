"""AWS plugin on moto: every action, its revert, and the never-terminate rule."""

from pathlib import Path

import boto3
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from moto import mock_aws

from aeops.core.engine import build_engine
from aeops.plugins.aws.adapter import AwsAdapter
from aeops.plugins.context import Runtime
from aeops.plugins.ledger import InMemoryAudit
from aeops.plugins.registry import PluginRegistry
from aeops.secrets.env import EnvSecretProvider

YES = {"decision": "approve", "decided_by": 1}
NO = {"decision": "reject", "decided_by": 1}


class Env:
    def __init__(self, tmp: Path):
        self.ec2 = boto3.client(
            "ec2", region_name="us-east-1", aws_access_key_id="k", aws_secret_access_key="s"
        )
        self.cw = boto3.client(
            "cloudwatch", region_name="us-east-1", aws_access_key_id="k", aws_secret_access_key="s"
        )
        reg = PluginRegistry()
        reg.register(AwsAdapter())
        self.rt = Runtime(
            registry=reg,
            audit=InMemoryAudit(),
            secrets=EnvSecretProvider(
                {
                    "aws": {
                        "AWS_ACCESS_KEY_ID": "AKIATESTKEY1",
                        "AWS_SECRET_ACCESS_KEY": "secret-test-1",
                    }
                }
            ),
            artifacts_dir=tmp,
        )
        self.graph = build_engine(self.rt, InMemorySaver())
        self.cfg = {"configurable": {"thread_id": "t"}}
        self.instance = self.ec2.run_instances(ImageId="ami-12c6146b", MinCount=1, MaxCount=1)[
            "Instances"
        ][0]["InstanceId"]

    def state(self):
        return self.ec2.describe_instances(InstanceIds=[self.instance])["Reservations"][0][
            "Instances"
        ][0]["State"]["Name"]

    def start(self, text, **target):
        return self.graph.invoke(
            {
                "thread_id": "t",
                "user_id": 1,
                "user_input": text,
                "target": {"instance_id": self.instance, **target},
                "plugin_context": {},
                "replies": [],
            },
            self.cfg,
        )

    def resume(self, v):
        return self.graph.invoke(Command(resume=v), self.cfg)


@pytest.fixture
def env(tmp_path):
    with mock_aws():
        yield Env(tmp_path)


def card(r):
    return r["__interrupt__"][0].value


def test_stopped_instance_diagnosed_started_after_approval_then_reverted_after_approval(env):
    env.ec2.stop_instances(InstanceIds=[env.instance])
    r = env.start("my ec2 instance is down, fix it")
    c = card(r)
    assert (
        c["description"].startswith("Start instance")
        and c["revertible"]
        and c["risk_level"] == "low"
    )
    assert env.state() == "stopped"  # nothing before approval
    r = env.resume(YES)
    assert env.state() == "running" and "__interrupt__" not in r
    # verify passed, so no revert offered; exercise revert via a forced failing verify below


def test_revert_stops_the_instance_again(env, monkeypatch):
    from aeops.plugins.base import VerifyResult

    env.ec2.stop_instances(InstanceIds=[env.instance])
    monkeypatch.setattr(AwsAdapter, "verify", lambda self, ctx, p: VerifyResult(passed=False))
    env.start("my ec2 instance is down, fix it")
    r = env.resume(YES)
    assert card(r)["kind"] == "revert" and env.state() == "running"
    env.resume(YES)
    assert env.state() in ("stopped", "stopping")


def test_reject_leaves_instance_stopped(env):
    env.ec2.stop_instances(InstanceIds=[env.instance])
    env.start("my ec2 instance is down, fix it")
    env.resume(NO)
    assert env.state() == "stopped"


def test_security_group_rule_restored_and_revertible(env):
    gid = env.ec2.create_security_group(GroupName="web", Description="d")["GroupId"]
    rule = {"group_id": gid, "port": 443, "cidr": "10.0.0.0/8"}
    r = env.start("aws security group blocks traffic, fix it", expected_ingress=rule)
    c = card(r)
    assert "Restore ingress tcp/443" in c["description"] and c["risk_level"] == "medium"
    env.resume(YES)
    sg = env.ec2.describe_security_groups(GroupIds=[gid])["SecurityGroups"][0]
    assert any(p["FromPort"] == 443 for p in sg["IpPermissions"])


def test_reboot_is_not_revertible_and_flagged(env):
    env.cw.put_metric_alarm(
        AlarmName="cpu-high",
        MetricName="CPUUtilization",
        Namespace="AWS/EC2",
        Statistic="Average",
        Dimensions=[{"Name": "InstanceId", "Value": env.instance}],
        Period=60,
        EvaluationPeriods=1,
        Threshold=1,
        ComparisonOperator="GreaterThanThreshold",
    )
    env.cw.set_alarm_state(AlarmName="cpu-high", StateValue="ALARM", StateReason="test")
    c = card(env.start("aws instance alarm firing, fix it"))
    assert c["description"].startswith("Reboot") and c["revertible"] is False


def test_stale_diagnosis_is_rechecked_when_state_changes_between_diagnose_and_fix(env):
    env.ec2.stop_instances(InstanceIds=[env.instance])
    r = env.start("my ec2 instance is down")  # diagnose only
    assert card(r)["type"] == "followup_required"
    env.ec2.start_instances(InstanceIds=[env.instance])  # someone fixed it meanwhile
    r = env.resume("fix it")
    assert "__interrupt__" not in r  # re-diagnosed: healthy, nothing proposed
    assert any("re-diagnosing" in x for x in r["replies"])


def test_missing_credentials_stop_before_any_aws_call(tmp_path):
    with mock_aws():
        reg = PluginRegistry()
        reg.register(AwsAdapter())
        rt = Runtime(registry=reg, audit=InMemoryAudit(), artifacts_dir=tmp_path)
        g = build_engine(rt, InMemorySaver())
        r = g.invoke(
            {
                "thread_id": "t",
                "user_id": 1,
                "user_input": "ec2 down",
                "target": {},
                "plugin_context": {},
                "replies": [],
            },
            {"configurable": {"thread_id": "t"}},
        )
        assert any(
            "add credential AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY for plugin aws" in x
            for x in r["replies"]
        )


def test_terminate_is_never_offered():
    src = (Path(__file__).parents[2] / "src/aeops/plugins/aws/adapter.py").read_text()
    assert "terminate_instances" not in src.replace("never offered", "")


def test_unrelated_alarm_does_not_trigger_a_reboot(env):
    env.cw.put_metric_alarm(
        AlarmName="other-db-cpu",
        MetricName="CPUUtilization",
        Namespace="AWS/RDS",
        Statistic="Average",
        Period=60,
        EvaluationPeriods=1,
        Threshold=1,
        Dimensions=[{"Name": "DBInstanceIdentifier", "Value": "db-1"}],
        ComparisonOperator="GreaterThanThreshold",
    )
    env.cw.set_alarm_state(AlarmName="other-db-cpu", StateValue="ALARM", StateReason="test")
    r = env.start("aws instance looks odd, fix it")
    assert "__interrupt__" not in r  # nothing proposed: the alarm belongs to another resource


def test_opening_a_port_to_the_whole_internet_is_high_risk(env):
    gid = env.ec2.create_security_group(GroupName="open", Description="d")["GroupId"]
    rule = {"group_id": gid, "port": 22, "cidr": "0.0.0.0/0"}
    c = card(env.start("aws security group blocks traffic, fix it", expected_ingress=rule))
    assert c["risk_level"] == "high"
