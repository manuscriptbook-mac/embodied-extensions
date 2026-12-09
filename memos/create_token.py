"""コンパニオンの Memos 個人用アクセストークンを作り、標準出力に 1 行で出す。

usage: python3 memos/create_token.py <username> <password-file> [base-url]
  base-url の既定は http://127.0.0.1:8081。出たトークンは sense-hub の .env に入れる（コミットしない）。
標準ライブラリだけを使う。
"""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path


def call(base: str, path: str, body: dict, token: str | None = None) -> dict:
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}
        | ({"Authorization": f"Bearer {token}"} if token else {}),
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 127.0.0.1 宛て
    with opener.open(req, timeout=10) as resp:
        return json.load(resp)


def main() -> None:
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    user, password_file = sys.argv[1], Path(sys.argv[2])
    base = (sys.argv[3] if len(sys.argv) == 4 else "http://127.0.0.1:8081").rstrip("/")
    # Memos は ${file:...} のパスワードの末尾の改行を落として保存する。サインインでも落として送る
    password = password_file.read_text().strip()
    try:
        session = call(base, "/api/auth/signin",
                       {"passwordCredentials": {"username": user, "password": password}})
        created = call(
            base, f"/api/users/{user}/personalAccessTokens",
            {"parent": f"users/{user}", "description": "sense-hub", "expiresInDays": 0},
            token=session["accessToken"],
        )
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        sys.exit(f"Memos が {e.code} を返した（{e.url}）: {detail}")
    except urllib.error.URLError as e:
        sys.exit(f"Memos につながらない（{base}）: {e.reason}")
    print(created["token"])


if __name__ == "__main__":
    main()
