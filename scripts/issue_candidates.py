#!/usr/bin/env python3
"""Pick up to 10 existing issues. Does not write an integrated article."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline_lib import (  # noqa: E402
    GitLabStore,
    extract_json_object,
    jaccard,
    openrouter_chat,
)

ROOT = Path(__file__).resolve().parents[1]
PROGRAM_KEEP = 20
FINAL_KEEP = 10


def load_prompt() -> str:
    return (ROOT / "prompts" / "rank_issue_candidates.md").read_text(encoding="utf-8")


def load_snapshot(store: GitLabStore) -> list[dict]:
    raw = store.get_file("issues-snapshot/index.json")
    if not raw:
        return []
    data = json.loads(raw)
    issues = []
    for item in data.get("issues") or []:
        issue_id = item.get("id") or ""
        body = store.get_file(item.get("path") or f"issues-snapshot/{issue_id}.md") or ""
        issues.append(
            {
                "id": issue_id,
                "title": item.get("title") or "",
                "theme": item.get("theme") or "",
                "body": body,
            }
        )
    return issues


def program_rank(material: str, theme: str, issues: list[dict]) -> list[dict]:
    scored = []
    for issue in issues:
        score = jaccard(material, f"{issue['title']}\n{issue['body']}")
        same = 1 if theme and issue.get("theme") == theme else 0
        scored.append({**issue, "score": round(score, 4), "same_theme": same})
    scored.sort(key=lambda row: (row["same_theme"], row["score"]), reverse=True)
    same_theme = [row for row in scored if row["same_theme"]]
    others = [row for row in scored if not row["same_theme"]]
    picked = same_theme[:PROGRAM_KEEP]
    if len(picked) < PROGRAM_KEEP:
        picked.extend(others[: PROGRAM_KEEP - len(picked)])
    return picked


def ai_rank(material: str, candidates: list[dict]) -> tuple[list[dict], bool]:
    slim = [
        {
            "issue_id": row["id"],
            "title": row["title"],
            "theme": row["theme"],
            "score": row["score"],
            "excerpt": row["body"][:800],
        }
        for row in candidates
    ]
    user = json.dumps(
        {"material": material[:4000], "candidates": slim},
        ensure_ascii=False,
    )
    try:
        raw = openrouter_chat(load_prompt(), user, "OPENROUTER_RANK_MODEL")
        data = extract_json_object(raw)
    except Exception:
        return candidates[:FINAL_KEEP], False
    by_id = {row["id"]: row for row in candidates}
    ordered = []
    for item in data.get("ordered") or []:
        issue_id = item.get("issue_id")
        if issue_id in by_id and issue_id not in {row["id"] for row in ordered}:
            row = dict(by_id[issue_id])
            row["reason"] = str(item.get("reason") or "")
            row["do_not_merge"] = str(item.get("do_not_merge") or "")
            ordered.append(row)
        if len(ordered) >= FINAL_KEEP:
            break
    if not ordered:
        return candidates[:FINAL_KEEP], False
    return ordered, True


def packet_markdown(material: str, chosen: list[dict], ai_used: bool) -> str:
    lines = [
        (ROOT / "prompts" / "notebooklm_issue_merge.md").read_text(encoding="utf-8"),
        "",
        "# 新しい issue 素材",
        material,
        "",
        f"AI 並べ替え: {'あり' if ai_used else 'なし'}",
        "",
    ]
    for index, row in enumerate(chosen, start=1):
        lines.extend(
            [
                f"# 候補 {index}: {row['id']}",
                f"題名: {row['title']}",
                f"テーマ: {row['theme']}",
                f"理由: {row.get('reason') or ''}",
                f"統合しない理由: {row.get('do_not_merge') or ''}",
                "",
                row["body"],
                "",
            ]
        )
    return "\n".join(lines)


def main() -> int:
    slug = os.environ.get("ISSUE_SLUG", "").strip()
    if not slug:
        print("missing ISSUE_SLUG")
        return 1
    store = GitLabStore()
    store.check_access()
    material = store.get_file(f"issue-inbox/{slug}/material.md")
    meta_raw = store.get_file(f"issue-inbox/{slug}/meta.json") or "{}"
    if not material:
        print("material missing")
        return 1
    meta = json.loads(meta_raw)
    theme = str(meta.get("theme") or "")
    issues = load_snapshot(store)
    ranked = program_rank(material, theme, issues)
    chosen, ai_used = ai_rank(material, ranked) if ranked else ([], False)
    public_rows = [
        {
            "issue_id": row["id"],
            "score": row.get("score"),
            "reason": row.get("reason") or "",
            "do_not_merge": row.get("do_not_merge") or "",
        }
        for row in chosen
    ]
    store.commit_files(
        "pipeline: issue candidates",
        {
            f"issue-candidates/{slug}/candidates.json": json.dumps(
                {"count": len(public_rows), "ai_used": ai_used, "candidates": public_rows},
                ensure_ascii=False,
                indent=2,
            ),
            f"issue-candidates/{slug}/packet.md": packet_markdown(
                material, chosen, ai_used
            ),
            f"issue-candidates/{slug}/run.json": json.dumps(
                {
                    "at": datetime.now(timezone.utc).isoformat(),
                    "snapshot_count": len(issues),
                    "candidate_count": len(chosen),
                    "ai_used": ai_used,
                },
                ensure_ascii=False,
                indent=2,
            ),
        },
    )
    print(f"candidates {len(chosen)} ai_used {str(ai_used).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
