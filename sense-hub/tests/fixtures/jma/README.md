# 気象庁ホームページの JSON（実物）

2026-12-10 22:2x（JST）に取得した実物。場所は手元と関係のない東京にした（府県予報区 `130000`、アメダス `44132`）。

| ファイル | 取得元 |
|---|---|
| `forecast_130000_1700.json` | `https://www.jma.go.jp/bosai/forecast/data/forecast/130000.json`（17 時発表） |
| `amedas_point_44132.json` | `https://www.jma.go.jp/bosai/amedas/data/point/44132/20261210_21.json` |
| `overview_forecast_130000.json` | `https://www.jma.go.jp/bosai/forecast/data/overview_forecast/130000.json`（天気概況。府県の名前 `targetArea` だけを使う） |
| `latest_time.txt` | `https://www.jma.go.jp/bosai/amedas/data/latest_time.txt` |
| `amedastable.json` | `https://www.jma.go.jp/bosai/amedas/const/amedastable.json` から 3 地点だけ抜き出したもの |

公開された仕様書はない。値の意味は、気象庁のアメダスのページ（`https://www.jma.go.jp/bosai/amedas/`）の
スクリプトで確かめた（2026-12-10）:

- アメダスの値は `[値, 品質]`。ページは品質が `0` か `1` で、値が `null` でないものだけを表示に使う
- 風向（`windDirection`）は 16 方位の番号。`0` は静穏、`1` が北北東で時計回りに、`16` が北
- 観測地点の種類によって、ない要素がある（例: 江戸川臨海 `44136` は降水などだけ）

天気予報の JSON は 2 つの報からなる。`[0]` が今日〜明後日（天気の文、6 時間ごとの降水確率、代表地点の気温）、
`[1]` が週間予報（天気は番号だけ）。17 時発表の `[0]` の気温は、翌日の `00:00`（朝の最低）と `09:00`（日中の最高）。
