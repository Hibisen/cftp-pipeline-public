# 設定

秘密の値は、このリポジトリにもチャットにも書かない。

## GitHub Secrets

| 名前 | 用途 |
|------|------|
| `GITLAB_TOKEN` | GitLab の個人アクセストークン。Fine-grained なら、対象を `cftp-wrtedt` にし、`Repository` の Read と `Commit` の Create を付ける。Legacy なら scope は `api` |
| `GITLAB_PROJECT` | 例: `名前空間/cftp-wrtedt`。プロジェクトの URL でもよい |
| `GITLAB_API_BASE` | 省略、または空のときは `https://gitlab.com/api/v4`。プロジェクト画面の URL は使わない |
| `OPENROUTER_API_KEY` | OpenRouter。モデルは `:free` のみ |
| `OPENROUTER_MODEL` | 省略時は `nvidia/nemotron-3.5-lightning:free`。その無料モデルが応答しないときは、別の `:free` モデルを順に試す |
| `OPENROUTER_RANK_MODEL` | 省略時は執筆と同じ無料モデル |
| `NOTION_API_TOKEN` | Notion |
| `NOTION_KEYWORD_DB_ID` | キーワードリスト。`NOTION_KEYWORD_RESEARCH_DB_ID` が空のときだけ使う |
| `NOTION_KEYWORD_RESEARCH_DB_ID` | 「キーワード調査 2026-10」。同じ `キーワード` の行を1テーマにまとめる |
| `NOTION_DRAFT_DB_ID` | 執筆 DB |

執筆 DB の列名は Secret ではなく環境変数で上書きできる（workflow の `env` に追加）。

| 環境変数 | 既定 | 用途 |
|----------|------|------|
| `NOTION_DRAFT_PROP_TITLE` | `テーマ名` | タイトル列 |
| `NOTION_DRAFT_PROP_CATEGORY` | `カテゴリ` | カテゴリ（rich_text） |
| `NOTION_DRAFT_PROP_URLS` | `参照url` | 参考資料 URL（`;` 区切り） |
| `NOTION_DRAFT_PROP_UPDATED_AT` | `更新日時` | 保存のたび JST 時刻で上書き（date） |
| `NOTION_DRAFT_PROP_SERIAL` | `管理番号` | 新規行は既存最大+1（number）。既存行で空なら採番 |

キーワードリストを使うときは、タイトル列と、チェックボックス `下書き済` を用意する。列名は Secret ではなく、必要なら環境変数 `NOTION_KEYWORD_PROP_DRAFT_DONE` で変える。

執筆プロンプトは `prompts/write_mode_b.md`。内容は choicefortheplanet のモード B 正本（`docs/article-writing/記事作成・三分割指示文.md`＋`tools/article-sprint/lib/editorial-rules.mjs`）に揃える。正本を直したらパイプライン側も同期する。

調査データベースを使うときは、列 `キーワード`、`URL`、`順位`、チェックボックス `下書き`、チェックボックス `執筆保留` と、ページ本文が必要。列名を変えるときは環境変数 `NOTION_KEYWORD_RESEARCH_PROP_HOLD`（既定 `執筆保留`）を使う。`執筆保留` がオンになっているキーワードは自動実行の対象外。執筆ジョブは、未完了かつ執筆保留でないキーワード1件について、本文と `manifest.json` を GitLab に置いてから下書きを書く。執筆DBへ保存するときは、カテゴリも入れる。product、issue、entity の各本文は、空白を除いて1000字以上にする。足りないときは書き直す。保存する各本文の末尾には、参考資料の名前と URL を付ける。1000字は、その一覧を除いた本文で数える。成功したら、そのキーワードの行の `下書き` をオンにする。`write failed` または検証不合格（`draft saved with`）で終わったときは、同じキーワードの行すべての `執筆保留` をオンにし、次の自動実行では別キーワードへ進む。手動で `執筆保留` をオフにすれば再挑戦できる。

## 動かないとき

- Secrets が空なら、ジョブは変数名だけを出して止まる。
- GitLab の読み取りが 403 なら、ログの `gitlab read failed` の後ろを見る。`response was HTML` なら `GITLAB_API_BASE` が API の住所ではない。JSON の権限メッセージなら、トークンの権限か対象プロジェクトが足りない。
- リポジトリが空でも、権限があれば読み取りは 404 になり、ジョブは「参考資料なし」で止まる。
- GitLab が 502 や 503 を返したときは、読み取りを数回やり直す。それでも失敗したら、少し待ってから workflow を再実行する。
- 調査データベースを使うときは、Secret `NOTION_KEYWORD_RESEARCH_DB_ID` を入れる。Notion の連携に、そのデータベースを共有する。
- 参考資料の本文が1件も無いキーワードは飛ばす。
- ログが `sources saved` のあと `write failed` なら、参考資料は GitLab に残っている。`write failed:` の後ろが `http 404` なら、無料モデルの提供側が応答していない。同じ資料でもう一度実行できる。
- ログが `draft saved with` で、理由に `short` があるときは、本文が1000字に届いていない。そのキーワードの `執筆保留` がオンになり、次の自動実行ではスキップされる。
- サイトへの掲載はしない。
