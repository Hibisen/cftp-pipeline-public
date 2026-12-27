# GitLab `cftp-wrtedt` の置き場

中身は空のままでよい。初回の手作業で、次のファイルだけ置く。

## 執筆用

`sources/<slug>/manifest.json`

```json
{
  "title": "テーマ名",
  "items": [
    {
      "title": "資料名",
      "url": "https://example.com",
      "path": "sources/<slug>/01.txt"
    }
  ]
}
```

`sources/<slug>/01.txt` に、取得した本文を置く。

調査データベースを使うときの slug は、`キーワード` から決まる。日本語だけのキーワードなら `theme-` と、そのキーワードから作った8文字。キーワードリストを使うときの slug は、テーマ名と Notion ページ ID から決まる。執筆ジョブは、この manifest があるテーマだけを書く。

## issue 候補用

- `issue-inbox/<slug>/material.md`
- `issue-inbox/<slug>/meta.json`（`theme` を書く）
- `issues-snapshot/index.json`

```json
{
  "issues": [
    {"id": "S0000001", "title": "題名", "theme": "waste", "path": "issues-snapshot/S0000001.md"}
  ]
}
```

既存 issue の本文は `issues-snapshot/<id>.md` に置く。

## ジョブが書く場所

- `drafts/<slug>/` または `done/<slug>/`
- `runs/<slug>/last-error.json`
- `issue-candidates/<slug>/`
