from aeops.config import get_settings


def test_settings_defaults():
    s = get_settings()
    assert s.session_ttl_hours == 24
    assert s.llm_provider in {"fake", "anthropic", "openai"}
