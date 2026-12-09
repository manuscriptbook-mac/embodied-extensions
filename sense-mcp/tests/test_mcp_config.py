import pytest
from sense_mcp.config import DEFAULT_HUB_URL, Config, ConfigError


def test_defaults():
    c = Config.from_env({})
    assert (c.hub_url, c.agent_id, c.disabled, c.timeout) == (DEFAULT_HUB_URL, None, frozenset(), 3.0)


def test_values():
    c = Config.from_env({
        "SENSE_HUB_URL": "http://127.0.0.1:9000/", "SENSE_AGENT_ID": "saki",
        "SENSE_MCP_DISABLE": " rooms ", "SENSE_HUB_TIMEOUT": "1.5",
    })
    assert c.hub_url == "http://127.0.0.1:9000"
    assert c.agent_id == "saki" and not c.enabled("rooms") and c.timeout == 1.5


@pytest.mark.parametrize(
    "env",
    [{"SENSE_AGENT_ID": "Claude Code"}, {"SENSE_AGENT_ID": "saki_2"}, {"SENSE_AGENT_ID": "-saki"},
     {"SENSE_AGENT_ID": "saki-"}, {"SENSE_AGENT_ID": "a" * 38}, {"SENSE_MCP_DISABLE": "smell"},
     {"SENSE_HUB_TIMEOUT": "soon"}, {"SENSE_HUB_TIMEOUT": "0"}, {"SENSE_HUB_TIMEOUT": "-1"},
     {"SENSE_HUB_TIMEOUT": "nan"}, {"SENSE_HUB_TIMEOUT": "inf"}],
)
def test_invalid(env):
    with pytest.raises(ConfigError):
        Config.from_env(env)
