# 設定

秘密の値は、このリポジトリにもチャットにも書かない。

## GitHub Secrets

| 名前 | 用途 |
|------|------|
| `GITLAB_TOKEN` | GitLab Free の個人アクセストークン。`api` と `write_repository` |
| `GITLAB_PROJECT` | 例: `名前空間/cftp-wrtedt` |
| `GITLAB_API_BASE` | 省略、または空のときは `https://gitlab.com/api/v4` |
| `OPENROUTER_API_KEY` | OpenRouter。モデルは `:free` のみ |
| `OPENROUTER_MODEL` | 省略時は `nvidia/nemotron-3-ultra-550b-a55b:free` |
| `OPENROUTER_RANK_MODEL` | 省略時は執筆と同じ無料モデル |
| `NOTION_API_TOKEN` | Notion |
| `NOTION_KEYWORD_DB_ID` | キーワードリスト |
| `NOTION_DRAFT_DB_ID` | 執筆 DB |

キーワードリストには、タイトル列と、チェックボックス `下書き済` を用意する。列名は Secret ではなく、必要なら環境変数 `NOTION_KEYWORD_PROP_DRAFT_DONE` で変える。

## 動かないとき

- Secrets が空なら、ジョブは変数名だけを出して止まる。
- 参考資料の manifest が無いテーマは飛ばす。
- サイトへの掲載はしない。
