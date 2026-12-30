import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from write_one import (
    append_sources,
    article_chars,
    attach_source_lists,
    body_without_sources,
    build_draft_page_properties,
    draft_category,
    normalize_category,
    next_management_number,
    notion_paragraphs,
    validate_draft,
)


def draft(product_chars, issue_chars, entity_chars, category="food"):
    return {
        "products_article": {
            "body_markdown": "あ" * product_chars,
            "category_guess": category,
        },
        "issue_material": {"body_markdown": "い" * issue_chars},
        "entity_part": {"body_markdown": "う" * entity_chars},
        "sources": [{"title": "例", "url": "https://example.com"}],
    }


class WriteOneTest(unittest.TestCase):
    def test_article_chars_ignores_spaces(self):
        self.assertEqual(article_chars("あい う\nえ"), 4)

    def test_short_sections_are_rejected(self):
        problems = validate_draft(draft(999, 1000, 1000))
        self.assertIn("products_article short", problems)

    def test_thousand_character_sections_pass(self):
        self.assertEqual(validate_draft(draft(1000, 1000, 1000)), [])

    def test_empty_category_is_rejected(self):
        problems = validate_draft(draft(1000, 1000, 1000, category=""))
        self.assertIn("category empty", problems)

    def test_known_alias_becomes_site_category(self):
        self.assertEqual(normalize_category("Drinks"), "food")
        self.assertEqual(draft_category(draft(1000, 1000, 1000, category="beverage")), "food")

    def test_unknown_category_is_rejected(self):
        problems = validate_draft(draft(1000, 1000, 1000, category="unknown-label"))
        self.assertIn("category empty", problems)

    def test_source_list_is_not_counted_as_article_length(self):
        item = draft(999, 1000, 1000)
        item["products_article"]["body_markdown"] = append_sources(
            item["products_article"]["body_markdown"],
            item["sources"],
        )
        problems = validate_draft(item)
        self.assertIn("products_article short", problems)

    def test_each_article_ends_with_source_names_and_urls(self):
        item = attach_source_lists(draft(1000, 1000, 1000))
        for key in ("products_article", "issue_material", "entity_part"):
            body = item[key]["body_markdown"]
            self.assertTrue(body.endswith("https://example.com"))
            self.assertIn("- 例\nhttps://example.com", body)
            self.assertEqual(article_chars(body_without_sources(body)), 1000)
        again = attach_source_lists(item)
        self.assertEqual(
            again["products_article"]["body_markdown"].count("参考資料"),
            1,
        )

    def test_notion_paragraphs_include_sources_on_each_article(self):
        paragraphs = notion_paragraphs(draft(1000, 1000, 1000))
        bodies = [text for text in paragraphs if text.startswith(("あ", "い", "う"))]
        self.assertEqual(len(bodies), 3)
        for body in bodies:
            self.assertIn("参考資料", body)
            self.assertIn("https://example.com", body)

    def test_next_management_number_uses_highest_plus_one(self):
        class FakeNotion:
            def query_database(self, _database_id):
                return [
                    {"properties": {"管理番号": {"type": "number", "number": 10}}},
                    {"properties": {"管理番号": {"type": "number", "number": 327}}},
                ]

        self.assertEqual(next_management_number(FakeNotion(), "db", "管理番号"), 328)

    def test_build_draft_properties_assigns_serial_for_new_page(self):
        class FakeNotion:
            def query_database(self, _database_id):
                return []

        props = build_draft_page_properties(
            FakeNotion(),
            "db",
            page=None,
            category="food",
            source_urls="https://example.com",
            category_prop="カテゴリ",
            urls_prop="参照url",
            updated_at_prop="更新日時",
            serial_prop="管理番号",
        )
        self.assertEqual(props["管理番号"]["number"], 1)
        self.assertTrue(props["更新日時"]["date"]["start"].endswith("+09:00"))


if __name__ == "__main__":
    unittest.main()
