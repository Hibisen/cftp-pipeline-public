#!/usr/bin/env python3
"""Shared helpers. Never print secret values or article bodies."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

FREE_SUFFIX = ":free"
NOTION_VERSION = "2022-06-28"
DEFAULT_GITLAB_API = "https://gitlab.com/api/v4"
RETRYABLE_HTTP = {429, 500, 502, 503, 504}
RETRY_ATTEMPTS = 4
# Ultra is the earlier default. Use Lightning first while Ultra returns provider 404.
DEFAULT_FREE_MODEL = "nvidia/nemotron-3.5-lightning:free"
FREE_MODEL_FALLBACKS = (
    DEFAULT_FREE_MODEL,
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
)
OPENROUTER_FALLBACK_MARKERS = (
    "http 404",
    "http 408",
    "http 429",
    "http 500",
    "http 502",
    "http 503",
    "http 504",
    "openrouter returned no choices",
    "openrouter returned empty content",
)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def require_env(name: str) -> str:
    value = env(name)
    if not value:
        raise SystemExit(f"missing environment variable: {name}")
    return value


def free_model(name: str) -> str:
    model = env(name) or DEFAULT_FREE_MODEL
    if not model.endswith(FREE_SUFFIX):
        raise SystemExit("refusing non-free OpenRouter model")
    return model


def free_model_chain(name: str) -> list[str]:
    preferred = free_model(name)
    chain = [preferred]
    for model in FREE_MODEL_FALLBACKS:
        if model not in chain:
            chain.append(model)
    return chain


def provider_can_fallback(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, urllib.error.URLError)):
        return True
    text = str(exc)
    return any(marker in text for marker in OPENROUTER_FALLBACK_MARKERS)


def safe_failure_label(exc: Exception) -> str:
    text = str(exc).replace("\n", " ")
    match = re.search(r"http (\d{3})", text)
    if match:
        return f"http {match.group(1)}"
    known = {
        "openrouter returned no choices",
        "openrouter returned empty content",
        "openrouter free models failed",
        "model output was not JSON",
        "model output was not a JSON object",
        "manifest missing",
        "no source bodies",
    }
    if text in known:
        return text
    return type(exc).__name__


def gitlab_api_base(raw: str) -> str:
    value = (raw or "").strip() or DEFAULT_GITLAB_API
    if "://" not in value:
        value = "https://" + value.lstrip("/")
    parsed = urllib.parse.urlsplit(value)
    host = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    if host in {"gitlab.com", "www.gitlab.com"} and path != "/api/v4":
        return DEFAULT_GITLAB_API
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", "")).rstrip("/")


def gitlab_project_id(raw: str) -> str:
    value = raw.strip()
    if "://" in value:
        value = urllib.parse.urlsplit(value).path
    value = value.strip("/")
    if value.endswith(".git"):
        value = value[:-4]
    if "/-/" in value:
        value = value.split("/-/", 1)[0]
    return value.strip("/")


def request_with_retry(
    build_request: Callable[[], urllib.request.Request],
    timeout: int,
    *,
    attempts: int = RETRY_ATTEMPTS,
):
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return urllib.request.urlopen(build_request(), timeout=timeout)
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in RETRYABLE_HTTP or attempt == attempts:
                raise
            exc.read()
            print(f"transient http {exc.code}, retry {attempt}")
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt == attempts:
                raise
            print(f"transient network error, retry {attempt}")
        time.sleep(2 ** (attempt - 1))
    raise RuntimeError("request retries exhausted") from last_error


def response_detail(exc: urllib.error.HTTPError) -> str:
    raw = exc.read().decode("utf-8", "replace")
    content_type = (exc.headers.get("content-type") or "").lower()
    if "json" in content_type:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            message = data.get("message") or data.get("error") or ""
            if isinstance(message, dict):
                message = json.dumps(message, ensure_ascii=False)
            text = str(message).replace("\n", " ").strip()
            if text:
                return text[:180]
    if "html" in content_type or raw.lstrip().startswith("<"):
        return "response was HTML, not the GitLab API"
    return raw.replace("\n", " ").strip()[:180]


def http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 120,
) -> Any:
    data = None if payload is None else json.dumps(payload).encode("utf-8")

    def build_request() -> urllib.request.Request:
        req = urllib.request.Request(url, data=data, method=method)
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        if payload is not None:
            req.add_header("Content-Type", "application/json")
        return req

    try:
        if method == "GET":
            resp_cm = request_with_retry(build_request, timeout)
        else:
            resp_cm = urllib.request.urlopen(build_request(), timeout=timeout)
        with resp_cm as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = response_detail(exc)
        suffix = f": {detail}" if detail else ""
        raise RuntimeError(f"http {exc.code} for {method} {safe_url(url)}{suffix}") from exc
    if not raw:
        return None
    return json.loads(raw)


def safe_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def extract_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("model output was not JSON")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("model output was not a JSON object")
    return data


def slugify(title: str, page_id: str) -> str:
    ascii_part = re.sub(r"[^a-zA-Z0-9]+", "-", title).strip("-").lower()
    tail = re.sub(r"[^a-zA-Z0-9]", "", page_id)[-8:] or "item"
    if ascii_part:
        return f"{ascii_part[:40]}-{tail}"
    return f"theme-{tail}"


def bigrams(text: str) -> set[str]:
    compact = re.sub(r"\s+", "", text.lower())
    if len(compact) < 2:
        return {compact} if compact else set()
    return {compact[i : i + 2] for i in range(len(compact) - 1)}


def jaccard(a: str, b: str) -> float:
    left, right = bigrams(a), bigrams(b)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


class GitLabStore:
    def __init__(self) -> None:
        self.base = gitlab_api_base(env("GITLAB_API_BASE"))
        self.project = urllib.parse.quote(gitlab_project_id(require_env("GITLAB_PROJECT")), safe="")
        self.token = require_env("GITLAB_TOKEN")
        self.branch = env("GITLAB_BRANCH") or "main"

    def _headers(self) -> dict[str, str]:
        return {"PRIVATE-TOKEN": self.token}

    def check_access(self) -> None:
        # A missing file still proves the token can read the repository.
        self.get_file("README.md")

    def get_file(self, path: str) -> str | None:
        encoded = urllib.parse.quote(path, safe="")
        url = (
            f"{self.base}/projects/{self.project}/repository/files/{encoded}/raw"
            f"?ref={urllib.parse.quote(self.branch)}"
        )
        def build_request() -> urllib.request.Request:
            return urllib.request.Request(url, headers=self._headers())

        try:
            with request_with_retry(build_request, 60) as resp:
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                detail = response_detail(exc)
                if "project not found" in detail.lower():
                    raise RuntimeError("gitlab project was not found") from exc
                return None
            detail = response_detail(exc)
            suffix = f": {detail}" if detail else ""
            raise RuntimeError(f"gitlab read failed: {exc.code}{suffix}") from exc

    def list_tree(self, path: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        page = 1
        while True:
            query = urllib.parse.urlencode(
                {"path": path, "ref": self.branch, "per_page": 100, "page": page}
            )
            url = f"{self.base}/projects/{self.project}/repository/tree?{query}"
            try:
                data = http_json(url, headers=self._headers())
            except RuntimeError as exc:
                if "http 404" in str(exc):
                    return []
                raise
            batch = data if isinstance(data, list) else []
            results.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return results

    def commit_files(self, message: str, files: dict[str, str]) -> None:
        actions = []
        for path, content in files.items():
            exists = self.get_file(path) is not None
            actions.append(
                {
                    "action": "update" if exists else "create",
                    "file_path": path,
                    "content": content,
                }
            )
        http_json(
            f"{self.base}/projects/{self.project}/repository/commits",
            method="POST",
            headers=self._headers(),
            payload={
                "branch": self.branch,
                "commit_message": message,
                "actions": actions,
            },
        )


class NotionClient:
    def __init__(self) -> None:
        self.token = require_env("NOTION_API_TOKEN")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": NOTION_VERSION,
        }

    def query_database(self, database_id: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor = None
        while True:
            payload: dict[str, Any] = {"page_size": 100}
            if cursor:
                payload["start_cursor"] = cursor
            data = http_json(
                f"https://api.notion.com/v1/databases/{database_id}/query",
                method="POST",
                headers=self._headers(),
                payload=payload,
            )
            results.extend(data.get("results") or [])
            if not data.get("has_more"):
                break
            cursor = data.get("next_cursor")
        return results

    def find_page_by_title(self, database_id: str, title: str) -> dict[str, Any] | None:
        for page in self.query_database(database_id):
            if page_title(page) == title:
                return page
        return None

    def find_page_by_theme_title(
        self, database_id: str, title_prop: str, theme_title: str
    ) -> dict[str, Any] | None:
        needle = theme_title.strip()
        if not needle:
            return None
        exact = self.find_page_by_title(database_id, needle)
        if exact is not None:
            return exact
        data = http_json(
            f"https://api.notion.com/v1/databases/{database_id}/query",
            method="POST",
            headers=self._headers(),
            payload={
                "page_size": 20,
                "filter": {
                    "property": title_prop,
                    "title": {"contains": needle[:100]},
                },
            },
        )
        results = data.get("results") or []
        if not results:
            return None
        for page in results:
            if page_title(page) == needle:
                return page
        return results[0]

    def create_page(self, database_id: str, title_prop: str, title: str) -> dict[str, Any]:
        return http_json(
            "https://api.notion.com/v1/pages",
            method="POST",
            headers=self._headers(),
            payload={
                "parent": {"database_id": database_id},
                "properties": {
                    title_prop: {"title": [{"text": {"content": title[:200]}}]}
                },
            },
        )

    def replace_body(self, page_id: str, paragraphs: list[str]) -> None:
        children = self._list_children(page_id)
        for block in children:
            http_json(
                f"https://api.notion.com/v1/blocks/{block['id']}",
                method="DELETE",
                headers=self._headers(),
            )
        blocks = []
        for paragraph in paragraphs:
            for chunk in chunk_text(paragraph, 1800):
                blocks.append(
                    {
                        "object": "block",
                        "type": "paragraph",
                        "paragraph": {
                            "rich_text": [{"type": "text", "text": {"content": chunk}}]
                        },
                    }
                )
        for i in range(0, len(blocks), 90):
            http_json(
                f"https://api.notion.com/v1/blocks/{page_id}/children",
                method="PATCH",
                headers=self._headers(),
                payload={"children": blocks[i : i + 90]},
            )

    def page_text(self, page_id: str) -> str:
        return "\n".join(self._block_texts(page_id, 0)).strip()

    def _block_texts(self, block_id: str, depth: int) -> list[str]:
        if depth > 4:
            return []
        lines: list[str] = []
        for block in self._list_children(block_id):
            text = block_plain(block)
            if text:
                lines.append(text)
            if block.get("has_children"):
                lines.extend(self._block_texts(block["id"], depth + 1))
        return lines

    def _list_children(self, page_id: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor = None
        while True:
            query = "page_size=100"
            if cursor:
                query += f"&start_cursor={urllib.parse.quote(cursor)}"
            data = http_json(
                f"https://api.notion.com/v1/blocks/{page_id}/children?{query}",
                headers=self._headers(),
            )
            results.extend(data.get("results") or [])
            if not data.get("has_more"):
                break
            cursor = data.get("next_cursor")
        return results


def rich_text_plain(page: dict[str, Any], name: str) -> str:
    prop = (page.get("properties") or {}).get(name) or {}
    parts = prop.get("rich_text") or prop.get("title") or []
    return "".join(part.get("plain_text", "") for part in parts).strip()


def block_plain(block: dict[str, Any]) -> str:
    kind = block.get("type") or ""
    data = block.get(kind) or {}
    parts = data.get("rich_text") or []
    return "".join(part.get("plain_text", "") for part in parts).strip()


def page_title(page: dict[str, Any]) -> str:
    props = page.get("properties") or {}
    for prop in props.values():
        if prop.get("type") == "title":
            parts = prop.get("title") or []
            return "".join(part.get("plain_text", "") for part in parts).strip()
    return ""


def checkbox_on(page: dict[str, Any], name: str) -> bool:
    prop = (page.get("properties") or {}).get(name) or {}
    return bool(prop.get("checkbox"))


def notion_jst_date_start(when: datetime | None = None) -> str:
    dt = when or datetime.now(timezone.utc)
    jst = dt.astimezone(ZoneInfo("Asia/Tokyo"))
    return jst.strftime("%Y-%m-%dT%H:%M:%S+09:00")


def page_number_value(page: dict[str, Any], name: str) -> int | None:
    prop = (page.get("properties") or {}).get(name) or {}
    if prop.get("type") != "number":
        return None
    value = prop.get("number")
    if value is None:
        return None
    return int(value)


def chunk_text(text: str, size: int) -> list[str]:
    text = text or " "
    return [text[i : i + size] for i in range(0, len(text), size)] or [" "]


def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    text = str(content).strip()
    if text:
        return text
    reasoning = message.get("reasoning") or ""
    if isinstance(reasoning, list):
        reasoning = "".join(
            part.get("text", "") for part in reasoning if isinstance(part, dict)
        )
    return str(reasoning).strip()


def _openrouter_chat_once(
    model: str,
    system_prompt: str,
    user_prompt: str,
    key: str,
    timeout: int = 180,
) -> str:
    data = http_json(
        "https://openrouter.ai/api/v1/chat/completions",
        method="POST",
        headers={"Authorization": f"Bearer {key}"},
        payload={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
        timeout=timeout,
    )
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("openrouter returned no choices")
    message = choices[0].get("message") or {}
    content = _message_text(message if isinstance(message, dict) else {})
    if not content:
        raise RuntimeError("openrouter returned empty content")
    return content


def _openrouter_chat_with_retry(
    model: str,
    system_prompt: str,
    user_prompt: str,
    key: str,
    timeout: int = 180,
) -> str:
    last_error: Exception | None = None
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            return _openrouter_chat_once(
                model, system_prompt, user_prompt, key, timeout=timeout
            )
        except RuntimeError as exc:
            last_error = exc
            text = str(exc)
            retryable = any(
                marker in text
                for marker in ("http 429", "http 500", "http 502", "http 503", "http 504")
            )
            if not retryable or attempt == RETRY_ATTEMPTS:
                raise
            print(f"transient openrouter error, retry {attempt}")
            time.sleep(2 ** (attempt - 1))
        except (TimeoutError, urllib.error.URLError) as exc:
            last_error = exc
            if attempt == RETRY_ATTEMPTS:
                raise
            print(f"transient openrouter network error, retry {attempt}")
            time.sleep(2 ** (attempt - 1))
    raise RuntimeError("openrouter free models failed") from last_error


def openrouter_chat(
    system_prompt: str,
    user_prompt: str,
    model_env: str,
    timeout: int = 180,
) -> str:
    key = require_env("OPENROUTER_API_KEY")
    last_error: Exception | None = None
    chain = free_model_chain(model_env)
    for index, model in enumerate(chain):
        try:
            return _openrouter_chat_with_retry(
                model, system_prompt, user_prompt, key, timeout=timeout
            )
        except Exception as exc:  # noqa: BLE001 - caller logs a safe label only
            last_error = exc
            if not provider_can_fallback(exc) or index == len(chain) - 1:
                raise
            print("free model unavailable, trying next")
    raise RuntimeError("openrouter free models failed") from last_error
