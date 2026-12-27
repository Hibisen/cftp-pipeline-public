import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from write_one import article_chars, draft_category, normalize_category, validate_draft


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


if __name__ == "__main__":
    unittest.main()
