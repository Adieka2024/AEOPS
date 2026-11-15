"""Specific exceptions; the API maps these to HTTP codes."""


class AeopsError(Exception):
    pass


class NotApproved(AeopsError):  # 403
    pass


class SessionExpired(AeopsError):  # 410
    pass


class MissingCredential(AeopsError):  # 422
    def __init__(self, plugin: str, names: list[str]) -> None:
        super().__init__(f"add credential {', '.join(names)} for plugin {plugin}")
        self.plugin = plugin
        self.names = names


class ProposalRefused(AeopsError):
    """A guardrail rejected the proposal before any approval was requested."""


class ConfigError(AeopsError):
    pass


class LifecycleError(AeopsError):  # 409
    pass


class AlreadyDecided(AeopsError):  # 409
    pass
