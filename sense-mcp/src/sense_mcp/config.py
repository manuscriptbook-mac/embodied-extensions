"""設定。MCP 設定の env で渡す。コンパニオンの識別はここで固定し、ツールの引数では変えられない。"""

import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_HUB_URL = "http://127.0.0.1:8790"
DEFAULT_TIMEOUT = 3.0
SENSES = ("rooms", "weather", "board")

# Memos のユーザー名と同じにするので、その規則（英数字と -、先頭と末尾は英数字、37 文字まで）に
# 合わせ、さらに小文字に限る（docs/design/board.md）
_AGENT_ID = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,34}[a-z0-9])?$")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Config:
    hub_url: str = DEFAULT_HUB_URL
    agent_id: str | None = None
    disabled: frozenset[str] = frozenset()
    timeout: float = DEFAULT_TIMEOUT

    def enabled(self, sense: str) -> bool:
        return sense not in self.disabled

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        e = os.environ if env is None else env
        agent_id = e.get("SENSE_AGENT_ID") or None
        if agent_id is not None and not _AGENT_ID.match(agent_id):
            raise ConfigError(
                f"SENSE_AGENT_ID は英小文字・数字・- で 37 文字まで（先頭と末尾は英数字）: {agent_id!r}"
            )
        disabled = frozenset(
            s.strip() for s in (e.get("SENSE_MCP_DISABLE") or "").split(",") if s.strip()
        )
        unknown = disabled - set(SENSES)
        if unknown:
            raise ConfigError(f"SENSE_MCP_DISABLE に知らない感覚がある: {sorted(unknown)}")
        try:
            timeout = float(e.get("SENSE_HUB_TIMEOUT") or DEFAULT_TIMEOUT)
        except ValueError:
            raise ConfigError("SENSE_HUB_TIMEOUT は秒数で書く") from None
        if not math.isfinite(timeout) or timeout <= 0:
            raise ConfigError(f"SENSE_HUB_TIMEOUT は 0 より大きい秒数にする: {timeout}")
        return cls(
            hub_url=(e.get("SENSE_HUB_URL") or DEFAULT_HUB_URL).rstrip("/"),
            agent_id=agent_id,
            disabled=disabled,
            timeout=timeout,
        )
