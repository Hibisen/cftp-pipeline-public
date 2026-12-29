#!/usr/bin/env python3
"""Group keyword-research rows into one theme and copy sources to GitLab."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

from pipeline_lib import (
    GitLabStore,
    NotionClient,
    checkbox_on,
    env,
    page_title,
    rich_text_plain,
    slugify,
)

KEYWORD_PROP = "キーワード"
URL_PROP = "URL"
RANK_PROP = "順位"
DONE_PROP = "下書き"
HOLD_PROP = env("NOTION_KEYWORD_RESEARCH_PROP_HOLD", "執筆保留")


def research_slug(keyword: str) -> str:
    digest = hashlib.sha1(keyword.strip().encode("utf-8")).hexdigest()
    return slugify(keyword, digest)


def rank_key(page: dict[str, Any]) -> tuple[bool, float]:
    value = ((page.get("properties") or {}).get(RANK_PROP) or {}).get("number")
    if value is None:
        return (True, 0)
    return (False, float(value))


def page_url(page: dict[str, Any]) -> str:
    return str(((page.get("properties") or {}).get(URL_PROP) or {}).get("url") or "").strip()


def group_by_keyword(pages: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for page in pages:
        keyword = rich_text_plain(page, KEYWORD_PROP)
        if not keyword:
            continue
        groups.setdefault(keyword, []).append(page)
    ordered = []
    for keyword in sorted(groups):
        rows = sorted(groups[keyword], key=rank_key)
        ordered.append((keyword, rows))
    return ordered


def group_done(rows: list[dict[str, Any]]) -> bool:
    return bool(rows) and all(checkbox_on(row, DONE_PROP) for row in rows)


def group_on_hold(rows: list[dict[str, Any]], hold_prop: str = HOLD_PROP) -> bool:
    return bool(rows) and any(checkbox_on(row, hold_prop) for row in rows)


def source_files(
    keyword: str,
    rows: list[dict[str, Any]],
    read_body: Callable[[str], str],
) -> dict[str, str] | None:
    slug = research_slug(keyword)
    items = []
    files: dict[str, str] = {}
    for row in rows:
        body = (read_body(row.get("id") or "") or "").strip()
        if not body:
            continue
        name = f"{len(items) + 1:02d}.txt"
        path = f"sources/{slug}/{name}"
        files[path] = body + "\n"
        items.append(
            {
                "title": page_title(row) or page_url(row) or name,
                "url": page_url(row),
                "path": path,
            }
        )
    if not items:
        return None
    files[f"sources/{slug}/manifest.json"] = json.dumps(
        {"title": keyword, "items": items},
        ensure_ascii=False,
        indent=2,
    )
    return files


def pick_research_theme(notion: NotionClient, store: GitLabStore, database_id: str) -> dict | None:
    pages = notion.query_database(database_id)
    existing = {
        item.get("name")
        for item in store.list_tree("sources")
        if item.get("type") == "tree" and item.get("name")
    }
    skipped = 0
    for keyword, rows in group_by_keyword(pages):
        if group_done(rows):
            continue
        if group_on_hold(rows):
            continue
        slug = research_slug(keyword)
        if slug not in existing:
            files = source_files(keyword, rows, notion.page_text)
            if not files:
                skipped += 1
                continue
            store.commit_files("pipeline: save sources", files)
            print(f"sources saved {len(files) - 1}")
        return {
            "title": keyword,
            "slug": slug,
            "page_id": rows[0].get("id", ""),
            "page_ids": [row.get("id", "") for row in rows if row.get("id")],
        }
    if skipped:
        print(f"skipped {skipped} groups without source bodies")
    return None
