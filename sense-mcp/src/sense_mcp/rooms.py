"""居室の感覚。sense-hub の /v1/rooms を呼び、1 部屋 1 行の短い文章にして返す。"""

import httpx

UNREACHABLE = "居室の感覚が途切れている（sense-hub に届かない）"


class _Unexpected(Exception):
    """sense-hub らしくない応答（同じポートで別のものが動いているなど）。"""


def _parse(data: object) -> tuple[list[dict[str, str]], str | None]:
    if not isinstance(data, dict) or not isinstance(data.get("rooms"), list):
        raise _Unexpected
    rooms = []
    for r in data["rooms"]:
        if not isinstance(r, dict):
            raise _Unexpected
        fields = (r.get("id"), r.get("name"), r.get("line"))
        if not all(isinstance(f, str) for f in fields):
            raise _Unexpected
        rooms.append({"id": fields[0], "name": fields[1], "line": fields[2]})
    notice = data.get("notice")
    return rooms, notice if isinstance(notice, str) and notice else None


def _match(room: dict[str, str], query: str) -> bool:
    q = query.lower()
    return q in (room["id"].lower(), room["name"].lower())


async def check_rooms(client: httpx.AsyncClient, room: str | None = None) -> str:
    try:
        resp = await client.get("/v1/rooms")
        resp.raise_for_status()
        rooms, notice = _parse(resp.json())
    except (httpx.HTTPError, ValueError, _Unexpected):
        return UNREACHABLE

    query = room.strip() if room else ""
    if query:
        picked = [r for r in rooms if _match(r, query)]
        if not picked:
            names = "、".join(r["name"] for r in rooms) or "なし"
            return f"「{query}」という部屋は感じられない（感じられる部屋: {names}）"
        rooms = picked

    lines = [r["line"] for r in rooms]
    if notice:
        lines.insert(0, f"※ {notice}")
    return "\n".join(lines) if lines else "感じられる部屋がない"
