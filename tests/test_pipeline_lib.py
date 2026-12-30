import io
import os
import sys
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from pipeline_lib import (
    DEFAULT_FREE_MODEL,
    GitLabStore,
    extract_json_object,
    free_model,
    free_model_chain,
    gitlab_api_base,
    gitlab_project_id,
    jaccard,
    notion_jst_date_start,
    openrouter_chat,
    page_number_value,
    request_with_retry,
    safe_failure_label,
    slugify,
)


class FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class PipelineLibTest(unittest.TestCase):
    def test_slug_uses_page_tail_when_title_is_japanese(self):
        self.assertEqual(slugify("牛乳パック", "abcd1234efgh"), "theme-1234efgh")

    def test_jaccard_higher_for_related_text(self):
        related = jaccard("食品ロスを減らす", "食品ロスの削減")
        unrelated = jaccard("食品ロスを減らす", "洋上風力の送電")
        self.assertGreater(related, unrelated)

    def test_extract_json_from_fence(self):
        data = extract_json_object("```json\n{\"ok\": true}\n```")
        self.assertTrue(data["ok"])

    def test_free_model_rejects_paid(self):
        os.environ["OPENROUTER_MODEL"] = "openai/gpt-4"
        with self.assertRaises(SystemExit):
            free_model("OPENROUTER_MODEL")
        os.environ.pop("OPENROUTER_MODEL", None)

    def test_empty_model_uses_available_free_default(self):
        os.environ.pop("OPENROUTER_MODEL", None)
        self.assertEqual(free_model("OPENROUTER_MODEL"), DEFAULT_FREE_MODEL)
        self.assertTrue(DEFAULT_FREE_MODEL.endswith(":free"))
        self.assertEqual(free_model_chain("OPENROUTER_MODEL")[0], DEFAULT_FREE_MODEL)

    def test_safe_failure_label_keeps_status_only(self):
        exc = RuntimeError(
            "http 404 for POST https://openrouter.ai/api/v1/chat/completions: Provider returned error"
        )
        self.assertEqual(safe_failure_label(exc), "http 404")
        self.assertEqual(safe_failure_label(ValueError("model output was not JSON")), "model output was not JSON")

    def test_openrouter_falls_back_when_first_free_model_returns_404(self):
        os.environ["OPENROUTER_API_KEY"] = "test-key"
        os.environ.pop("OPENROUTER_MODEL", None)
        calls = []

        def fake_http_json(url, **kwargs):
            model = (kwargs.get("payload") or {}).get("model")
            calls.append(model)
            if model == DEFAULT_FREE_MODEL:
                raise RuntimeError(
                    "http 404 for POST https://openrouter.ai/api/v1/chat/completions: Provider returned error"
                )
            return {"choices": [{"message": {"content": "{\"ok\": true}"}}]}

        with patch("pipeline_lib.http_json", side_effect=fake_http_json):
            text = openrouter_chat("system", "user", "OPENROUTER_MODEL")
        self.assertEqual(text, "{\"ok\": true}")
        self.assertEqual(calls[0], DEFAULT_FREE_MODEL)
        self.assertNotEqual(calls[1], DEFAULT_FREE_MODEL)
        os.environ.pop("OPENROUTER_API_KEY", None)

    def test_openrouter_does_not_fallback_on_auth_error(self):
        os.environ["OPENROUTER_API_KEY"] = "test-key"
        os.environ.pop("OPENROUTER_MODEL", None)

        def fake_http_json(url, **kwargs):
            raise RuntimeError(
                "http 401 for POST https://openrouter.ai/api/v1/chat/completions: unauthorized"
            )

        with patch("pipeline_lib.http_json", side_effect=fake_http_json):
            with self.assertRaises(RuntimeError):
                openrouter_chat("system", "user", "OPENROUTER_MODEL")
        os.environ.pop("OPENROUTER_API_KEY", None)

    def test_empty_gitlab_api_base_uses_default(self):
        os.environ["GITLAB_API_BASE"] = ""
        os.environ["GITLAB_PROJECT"] = "group/cftp-wrtedt"
        os.environ["GITLAB_TOKEN"] = "token"
        store = GitLabStore()
        self.assertEqual(store.base, "https://gitlab.com/api/v4")
        os.environ.pop("GITLAB_API_BASE", None)
        os.environ.pop("GITLAB_PROJECT", None)
        os.environ.pop("GITLAB_TOKEN", None)

    def test_gitlab_web_url_is_not_used_as_api_base(self):
        self.assertEqual(gitlab_api_base("https://gitlab.com"), "https://gitlab.com/api/v4")
        self.assertEqual(
            gitlab_api_base("https://gitlab.com/group/cftp-wrtedt"),
            "https://gitlab.com/api/v4",
        )
        self.assertEqual(
            gitlab_api_base("https://gitlab.com/api/v4/"),
            "https://gitlab.com/api/v4",
        )

    def test_gitlab_project_accepts_full_url(self):
        self.assertEqual(
            gitlab_project_id("https://gitlab.com/group/cftp-wrtedt.git"),
            "group/cftp-wrtedt",
        )

    def test_retries_transient_gitlab_502(self):
        calls = {"count": 0}

        def fake_urlopen(req, timeout=0):
            calls["count"] += 1
            if calls["count"] < 3:
                raise urllib.error.HTTPError(
                    req.full_url,
                    502,
                    "Bad Gateway",
                    hdrs=None,
                    fp=io.BytesIO(b"error code: 502\n"),
                )
            return FakeResponse(b"ok")

        with patch("pipeline_lib.urllib.request.urlopen", side_effect=fake_urlopen), patch(
            "pipeline_lib.time.sleep"
        ):
            with request_with_retry(
                lambda: urllib.request.Request("https://gitlab.com/api/v4/projects"),
                5,
            ) as resp:
                self.assertEqual(resp.read(), b"ok")
        self.assertEqual(calls["count"], 3)

    def test_notion_jst_date_start_uses_tokyo_offset(self):
        dt = datetime(2026, 1, 2, 15, 4, 5, tzinfo=timezone.utc)
        self.assertEqual(notion_jst_date_start(dt), "2026-01-03T00:04:05+09:00")

    def test_page_number_value_reads_number_property(self):
        page = {"properties": {"管理番号": {"type": "number", "number": 328}}}
        self.assertEqual(page_number_value(page, "管理番号"), 328)


if __name__ == "__main__":
    unittest.main()
