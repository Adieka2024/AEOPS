"""Runtime wiring and ToolContext (approval token check, secrets, artifacts)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from aeops.errors import MissingCredential, NotApproved
from aeops.plugins.ledger import Audit, InMemoryAudit, InMemoryLedger, Ledger
from aeops.plugins.registry import PluginRegistry
from aeops.secrets.env import EnvSecretProvider
from aeops.secrets.provider import SecretProvider


class EventSink(Protocol):
    def emit(self, thread_id: str, type: str, data: dict[str, Any]) -> None: ...


class NullSink:
    def emit(self, thread_id: str, type: str, data: dict[str, Any]) -> None:
        return None


@dataclass
class ListSink:
    events: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)

    def emit(self, thread_id: str, type: str, data: dict[str, Any]) -> None:
        self.events.append((thread_id, type, data))

    def types(self) -> list[str]:
        return [t for _, t, _ in self.events]


@dataclass
class Runtime:
    registry: PluginRegistry
    ledger: Ledger = field(default_factory=InMemoryLedger)
    audit: Audit = field(default_factory=InMemoryAudit)
    events: EventSink = field(default_factory=NullSink)
    secrets: SecretProvider = field(default_factory=EnvSecretProvider)
    artifacts_dir: Path = Path("artifacts")
    llm: Any = None
    # hooks (P8): recall(text)->str|None ; on_verified(thread_id, plugin, summary)
    recall: Callable[[str], str | None] | None = None
    on_verified: Callable[[str, str, str, str], None] | None = None
    on_incident: Callable[[str, str, str, str], None] | None = None
    classifier: Callable[[str, list[str]], list[str]] | None = None
    knowledge: Any = None
    approval_ttl_minutes: int = 60
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)


class ToolContext:
    """Handed to plugin code. execute/revert tools must call require_approval()."""

    def __init__(
        self,
        rt: Runtime,
        thread_id: str,
        plugin: str,
        *,
        approved_action: str | None = None,
        approved_kind: str | None = None,
        knowledge_hint: str | None = None,
        target: dict[str, Any] | None = None,
        findings: list[dict[str, Any]] | None = None,
    ) -> None:
        self.knowledge_hint = knowledge_hint
        self.findings: list[dict[str, Any]] = findings or []
        self.target: dict[str, Any] = target or {}
        self._rt = rt
        self.thread_id = thread_id
        self.plugin = plugin
        self._approved_action = approved_action
        self._approved_kind = approved_kind

    @property
    def knowledge(self) -> Any:
        return self._rt.knowledge

    @property
    def llm(self) -> Any:
        return self._rt.llm

    def approved(self, kind: str, action_id: str) -> ToolContext:
        """Return a context carrying proof of approval; raises NotApproved if none exists."""
        if not self._rt.ledger.is_approved(action_id, kind):
            raise NotApproved(f"no approved {kind} record for action {action_id}")
        return ToolContext(
            self._rt,
            self.thread_id,
            self.plugin,
            approved_action=action_id,
            approved_kind=kind,
            knowledge_hint=self.knowledge_hint,
            target=self.target,
            findings=self.findings,
        )

    def require_approval(self, kind: str) -> str:
        """Tools that change anything call this first. Re-checks the ledger every time."""
        if self._approved_action is None or self._approved_kind != kind:
            raise NotApproved(f"{kind} attempted without approval")
        if not self._rt.ledger.is_approved(self._approved_action, kind):
            raise NotApproved(f"no approved {kind} record for {self._approved_action}")
        return self._approved_action

    def secret(self, name: str) -> str:
        value = self._rt.secrets.get(self.plugin, name)
        if not value:
            raise MissingCredential(self.plugin, [name])
        return value

    def artifact_dir(self) -> Path:
        d = self._rt.artifacts_dir / self.thread_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write_artifact(self, name: str, text: str) -> str:
        path = self.artifact_dir() / name
        path.write_text(text)
        return str(path)
