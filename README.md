# cftp-pipeline-public

product / issue / entity の下書きを作る仕組み。文章は置かない。

- 調査資料: Notion「キーワード調査 2026-10」の同じキーワードを1テーマにまとめ、GitLab の `sources/<slug>/` へ置く
- 執筆: 1時間に1回、1テーマ。`.github/workflows/write-hourly.yml`
- 以前の調査案: Google Apps Script と Gemini。概要は `docs/GAS_GEMINI.md`
- issue 候補: 手動実行。`.github/workflows/issue-candidates.yml`
- 保存先: GitLab `cftp-wrtedt` と Notion
- 設定: `docs/SETUP.md`

サイトへの掲載と、完成稿の合否判断はしない。
