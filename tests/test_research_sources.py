import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from research_sources import (
    group_by_keyword,
    group_done,
    group_on_hold,
    research_slug,
    source_files,
)


def page(page_id, keyword, title, url, rank, done=False, hold=False):
    return {
        "id": page_id,
        "properties": {
            "キーワード": {"type": "rich_text", "rich_text": [{"plain_text": keyword}]},
            "タイトル": {"type": "title", "title": [{"plain_text": title}]},
            "URL": {"type": "url", "url": url},
            "順位": {"type": "number", "number": rank},
            "下書き": {"type": "checkbox", "checkbox": done},
            "執筆保留": {"type": "checkbox", "checkbox": hold},
        },
    }


class ResearchSourcesTest(unittest.TestCase):
    def test_same_keyword_rows_become_one_group_in_rank_order(self):
        pages = [
            page("b", "牛乳パック", "資料B", "https://example.com/b", 2),
            page("a", "牛乳パック", "資料A", "https://example.com/a", 1),
            page("c", "洋上風力", "資料C", "https://example.com/c", 1),
            page("d", "", "資料D", "https://example.com/d", 1),
        ]
        groups = group_by_keyword(pages)
        self.assertEqual([keyword for keyword, _rows in groups], ["洋上風力", "牛乳パック"])
        milk = dict(groups)["牛乳パック"]
        self.assertEqual([row["id"] for row in milk], ["a", "b"])

    def test_group_is_done_only_when_every_row_is_checked(self):
        rows = [
            page("a", "牛乳パック", "資料A", "https://example.com/a", 1, True),
            page("b", "牛乳パック", "資料B", "https://example.com/b", 2, False),
        ]
        self.assertFalse(group_done(rows))
        rows[1]["properties"]["下書き"]["checkbox"] = True
        self.assertTrue(group_done(rows))

    def test_group_on_hold_when_any_row_is_checked(self):
        rows = [
            page("a", "牛乳パック", "資料A", "https://example.com/a", 1, hold=False),
            page("b", "牛乳パック", "資料B", "https://example.com/b", 2, hold=True),
        ]
        self.assertTrue(group_on_hold(rows))
        rows[1]["properties"]["執筆保留"]["checkbox"] = False
        self.assertFalse(group_on_hold(rows))

    def test_slug_stays_the_same_for_the_same_keyword(self):
        self.assertEqual(research_slug("牛乳パック"), research_slug("牛乳パック"))
        self.assertNotEqual(research_slug("牛乳パック"), research_slug("洋上風力"))
        self.assertTrue(research_slug("牛乳パック").startswith("theme-"))

    def test_source_files_skip_empty_bodies(self):
        rows = [
            page("a", "牛乳パック", "資料A", "https://example.com/a", 1),
            page("b", "牛乳パック", "資料B", "https://example.com/b", 2),
        ]
        bodies = {"a": "本文A", "b": "  "}
        files = source_files("牛乳パック", rows, bodies.get)
        slug = research_slug("牛乳パック")
        self.assertEqual(files[f"sources/{slug}/01.txt"], "本文A\n")
        self.assertNotIn(f"sources/{slug}/02.txt", files)
        self.assertIn("https://example.com/a", files[f"sources/{slug}/manifest.json"])
        self.assertNotIn("https://example.com/b", files[f"sources/{slug}/manifest.json"])


if __name__ == "__main__":
    unittest.main()
