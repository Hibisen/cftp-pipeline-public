#!/usr/bin/env python3
"""Write one theme. Logs counts only. Article text stays on GitLab and Notion."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline_lib import (  # noqa: E402
    GitLabStore,
    NotionClient,
    checkbox_on,
    env,
    extract_json_object,
    notion_jst_date_start,
    openrouter_chat,
    page_number_value,
    page_title,
    require_env,
    safe_failure_label,
    slugify,
)
from research_sources import HOLD_PROP, pick_research_theme  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MAX_SOURCE_CHARS = 24000
MIN_ARTICLE_CHARS = 1000
WRITE_ATTEMPTS = 3
WRITE_TIMEOUT_SECONDS = 360
DONE_PROP = env("NOTION_KEYWORD_PROP_DRAFT_DONE", "下書き済")
PRODUCT_CATEGORIES = {
    "food",
    "beauty",
    "health",
    "kitchen",
    "home",
    "cleaning",
    "appliance",
    "electronics",
    "office",
    "baby",
    "toy",
    "pet",
    "fashion",
    "sports-outdoor",
    "travel",
    "event",
    "energy",
    "mobility",
    "finance",
    "housing",
    "agriculture",
    "material",
    "service",
}
CATEGORY_ALIASES = {
    "drinks": "food",
    "beverage": "food",
    "seafood": "food",
    "personal-care": "beauty",
    "daily-goods": "home",
    "household": "home",
    "lifestyle": "home",
    "sports": "sports-outdoor",
    "outdoor": "sports-outdoor",
}


def load_prompt() -> str:
    return (ROOT / "prompts" / "write_mode_b.md").read_text(encoding="utf-8")


def pick_theme(notion: NotionClient, store: GitLabStore) -> dict | None:
    database_id = require_env("NOTION_KEYWORD_DB_ID")
    for page in notion.query_database(database_id):
        title = page_title(page)
        if not title:
            continue
        if checkbox_on(page, DONE_PROP):
            continue
        slug = slugify(title, page.get("id", ""))
        manifest = store.get_file(f"sources/{slug}/manifest.json")
        if not manifest:
            continue
        return {"title": title, "slug": slug, "page_id": page.get("id", "")}
    return None


def load_sources(store: GitLabStore, slug: str) -> tuple[list[dict], str]:
    raw = store.get_file(f"sources/{slug}/manifest.json")
    if not raw:
        raise RuntimeError("manifest missing")
    manifest = json.loads(raw)
    items = manifest.get("items") or []
    chunks: list[str] = []
    sources: list[dict] = []
    used = 0
    for item in items:
        path = item.get("path") or ""
        url = item.get("url") or ""
        title = item.get("title") or url
        body = store.get_file(path) if path else None
        if not body:
            continue
        sources.append({"title": title, "url": url})
        piece = f"## {title}\nURL: {url}\n{body.strip()}\n"
        if used + len(piece) > MAX_SOURCE_CHARS:
            remain = MAX_SOURCE_CHARS - used
            if remain > 200:
                chunks.append(piece[:remain])
            break
        chunks.append(piece)
        used += len(piece)
    if not chunks:
        raise RuntimeError("no source bodies")
    return sources, "\n".join(chunks)


SOURCE_HEADING = "参考資料"


def article_chars(text: str) -> int:
    return len("".join(str(text or "").split()))


def body_without_sources(text: str) -> str:
    value = str(text or "")
    marker = "\n" + SOURCE_HEADING + "\n"
    index = value.rfind(marker)
    if index == -1:
        if value.startswith(SOURCE_HEADING + "\n"):
            return ""
        return value
    return value[:index].rstrip()


def source_footer(sources: list) -> str:
    lines = []
    for item in sources or []:
        title = str((item or {}).get("title") or "").strip()
        url = str((item or {}).get("url") or "").strip()
        if title and url:
            lines.append(f"- {title}\n{url}")
        elif title or url:
            lines.append(f"- {title or url}")
    if not lines:
        return ""
    return SOURCE_HEADING + "\n" + "\n".join(lines)


def append_sources(body: str, sources: list) -> str:
    base = body_without_sources(body).rstrip()
    footer = source_footer(sources)
    if not footer:
        return base
    if not base:
        return footer
    return base + "\n\n" + footer


def attach_source_lists(draft: dict) -> dict:
    sources = draft.get("sources") or []
    for key in ("products_article", "issue_material", "entity_part"):
        section = dict(draft.get(key) or {})
        section["body_markdown"] = append_sources(str(section.get("body_markdown") or ""), sources)
        draft[key] = section
    return draft


def normalize_category(raw: str) -> str:
    value = str(raw or "").strip().lower().replace("_", "-").replace(" ", "-")
    if value in PRODUCT_CATEGORIES:
        return value
    return CATEGORY_ALIASES.get(value, "")


def draft_category(draft: dict) -> str:
    section = draft.get("products_article") or {}
    return normalize_category(str(section.get("category_guess") or ""))


def validate_draft(draft: dict) -> list[str]:
    problems = []
    for key in ("products_article", "issue_material", "entity_part"):
        section = draft.get(key) or {}
        body = body_without_sources(str(section.get("body_markdown") or ""))
        if not body.strip():
            problems.append(f"{key} empty")
        elif article_chars(body) < MIN_ARTICLE_CHARS:
            problems.append(f"{key} short")
    if not draft.get("sources"):
        problems.append("sources empty")
    if not draft_category(draft):
        problems.append("category empty")
    return problems


def write_draft(user_prompt: str, sources: list[dict]) -> dict:
    prompt = load_prompt()
    last_draft: dict | None = None
    last_problems: list[str] = []
    for attempt in range(1, WRITE_ATTEMPTS + 1):
        request = user_prompt
        if last_problems:
            counts = []
            for key in ("products_article", "issue_material", "entity_part"):
                body = body_without_sources(
                    str(((last_draft or {}).get(key) or {}).get("body_markdown") or "")
                )
                counts.append(f"{key} {article_chars(body)}字")
            request = (
                user_prompt
                + "\n\n前回の出力は条件を満たしていません。"
                + "、".join(counts)
                + "。各 body_markdown を空白を除いて1000字以上にし、category_guess を指定の一覧から入れてください。"
                + " products_article は生活場面から始め、調査報告調にしないこと。"
                + " JSONだけを返してください。"
            )
            print(f"draft incomplete, retry {attempt - 1}")
        raw = openrouter_chat(
            prompt,
            request,
            "OPENROUTER_MODEL",
            timeout=WRITE_TIMEOUT_SECONDS,
        )
        last_draft = extract_json_object(raw)
        if not last_draft.get("sources"):
            last_draft["sources"] = sources
        last_problems = validate_draft(last_draft)
        if not last_problems:
            return last_draft
    return last_draft or {}


def notion_paragraphs(draft: dict) -> list[str]:
    parts = [
        "needs_review: "
        + json.dumps(draft.get("needs_review") or {}, ensure_ascii=False),
        "sources: " + json.dumps(draft.get("sources") or [], ensure_ascii=False),
    ]
    for key in ("products_article", "issue_material", "entity_part"):
        section = draft.get(key) or {}
        parts.append(f"{key}: {section.get('title') or ''}")
        parts.append(append_sources(str(section.get("body_markdown") or ""), draft.get("sources") or []))
    return parts


def next_management_number(
    notion: NotionClient, database_id: str, serial_prop: str
) -> int:
    highest = 0
    for page in notion.query_database(database_id):
        value = page_number_value(page, serial_prop)
        if value is not None and value > highest:
            highest = value
    return highest + 1


def build_draft_page_properties(
    notion: NotionClient,
    database_id: str,
    *,
    page: dict | None,
    category: str,
    source_urls: str,
    category_prop: str,
    urls_prop: str,
    updated_at_prop: str,
    serial_prop: str,
) -> dict:
    properties: dict = {}
    if category_prop and category:
        properties[category_prop] = {
            "rich_text": [{"type": "text", "text": {"content": category[:200]}}]
        }
    if urls_prop and source_urls:
        properties[urls_prop] = {
            "rich_text": [{"type": "text", "text": {"content": source_urls[:2000]}}]
        }
    if updated_at_prop:
        properties[updated_at_prop] = {"date": {"start": notion_jst_date_start()}}
    if serial_prop and page is None:
        properties[serial_prop] = {
            "number": next_management_number(notion, database_id, serial_prop)
        }
    elif serial_prop and page is not None:
        if page_number_value(page, serial_prop) is None:
            properties[serial_prop] = {
                "number": next_management_number(notion, database_id, serial_prop)
            }
    return properties


def save_notion(notion: NotionClient, title: str, draft: dict) -> None:
    from pipeline_lib import http_json

    database_id = require_env("NOTION_DRAFT_DB_ID")
    title_prop = env("NOTION_DRAFT_PROP_TITLE", "テーマ名")
    category_prop = env("NOTION_DRAFT_PROP_CATEGORY", "カテゴリ")
    urls_prop = env("NOTION_DRAFT_PROP_URLS", "参照url")
    updated_at_prop = env("NOTION_DRAFT_PROP_UPDATED_AT", "更新日時")
    serial_prop = env("NOTION_DRAFT_PROP_SERIAL", "管理番号")
    category = draft_category(draft)
    sources = draft.get("sources") or []
    source_urls = ";".join(
        str((item or {}).get("url") or "").strip()
        for item in sources
        if str((item or {}).get("url") or "").strip()
    )
    existing = notion.find_page_by_theme_title(database_id, title_prop, title)
    if existing is None:
        page = notion.create_page(database_id, title_prop, title)
        page_for_serial = None
    else:
        page = existing
        page_for_serial = existing
    properties = build_draft_page_properties(
        notion,
        database_id,
        page=page_for_serial,
        category=category,
        source_urls=source_urls,
        category_prop=category_prop,
        urls_prop=urls_prop,
        updated_at_prop=updated_at_prop,
        serial_prop=serial_prop,
    )
    if properties:
        http_json(
            f"https://api.notion.com/v1/pages/{page['id']}",
            method="PATCH",
            headers={
                "Authorization": f"Bearer {notion.token}",
                "Notion-Version": "2022-06-28",
            },
            payload={"properties": properties},
        )
    notion.replace_body(page["id"], notion_paragraphs(draft))


def mark_keyword_checkbox(
    notion: NotionClient, page_id: str, prop: str, *, on: bool = True
) -> None:
    # Property update is best-effort. Missing checkbox must not fail the draft save.
    from pipeline_lib import http_json

    try:
        http_json(
            f"https://api.notion.com/v1/pages/{page_id}",
            method="PATCH",
            headers={
                "Authorization": f"Bearer {notion.token}",
                "Notion-Version": "2022-06-28",
            },
            payload={"properties": {prop: {"checkbox": on}}},
        )
    except RuntimeError:
        print("keyword checkbox was not updated")


def mark_keyword_done(notion: NotionClient, page_id: str, prop: str = DONE_PROP) -> None:
    mark_keyword_checkbox(notion, page_id, prop, on=True)


def mark_theme_done(notion: NotionClient, theme: dict) -> None:
    prop = theme.get("done_prop") or DONE_PROP
    page_ids = theme.get("page_ids") or [theme.get("page_id", "")]
    for page_id in page_ids:
        if page_id:
            mark_keyword_done(notion, page_id, prop)


def mark_theme_hold(notion: NotionClient, theme: dict) -> None:
    hold_prop = theme.get("hold_prop")
    if not hold_prop:
        return
    page_ids = theme.get("page_ids") or [theme.get("page_id", "")]
    for page_id in page_ids:
        if page_id:
            mark_keyword_checkbox(notion, page_id, hold_prop, on=True)


def main() -> int:
    store = GitLabStore()
    store.check_access()
    notion = NotionClient()
    research_db = env("NOTION_KEYWORD_RESEARCH_DB_ID")
    if research_db:
        theme = pick_research_theme(notion, store, research_db)
        if theme is not None:
            theme["done_prop"] = "下書き"
            theme["hold_prop"] = HOLD_PROP
    else:
        theme = pick_theme(notion, store)
    if theme is None:
        print("no theme with sources")
        return 0

    sources, source_text = load_sources(store, theme["slug"])
    user_prompt = (
        f"テーマ名: {theme['title']}\n"
        f"参考資料件数: {len(sources)}\n\n"
        f"{source_text}"
    )
    try:
        draft = write_draft(user_prompt, sources)
    except Exception as exc:  # noqa: BLE001 - keep the hourly job from printing bodies
        reason = safe_failure_label(exc)
        store.commit_files(
            "pipeline: write failed",
            {
                f"runs/{theme['slug']}/last-error.json": json.dumps(
                    {
                        "ok": False,
                        "stage": "write",
                        "error_type": type(exc).__name__,
                        "reason": reason,
                        "at": datetime.now(timezone.utc).isoformat(),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            },
        )
        print(f"write failed: {reason}")
        mark_theme_hold(notion, theme)
        return 1

    if not draft.get("sources"):
        draft["sources"] = sources
    problems = validate_draft(draft)
    if not problems:
        attach_source_lists(draft)
    folder = "drafts" if problems else "done"
    draft_json = json.dumps(draft, ensure_ascii=False, indent=2)
    store.commit_files(
        "pipeline: save draft",
        {
            f"{folder}/{theme['slug']}/source_article.json": draft_json,
            f"{folder}/{theme['slug']}/lint.json": json.dumps(
                {"ok": not problems, "problems": problems},
                ensure_ascii=False,
                indent=2,
            ),
        },
    )
    if problems:
        print("draft saved with " + ", ".join(problems))
        mark_theme_hold(notion, theme)
        return 1

    save_notion(notion, theme["title"], draft)
    mark_theme_done(notion, theme)
    print("draft saved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
