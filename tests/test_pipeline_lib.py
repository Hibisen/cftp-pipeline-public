import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from pipeline_lib import extract_json_object, free_model, jaccard, slugify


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


if __name__ == "__main__":
    unittest.main()
