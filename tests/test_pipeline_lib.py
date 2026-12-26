import io
import os
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from pipeline_lib import (
    GitLabStore,
    extract_json_object,
    free_model,
    gitlab_api_base,
    gitlab_project_id,
    jaccard,
    request_with_retry,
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


if __name__ == "__main__":
    unittest.main()
