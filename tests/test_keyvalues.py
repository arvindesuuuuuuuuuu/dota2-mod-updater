import unittest

from d2thoughts_updater.keyvalues import fix_kv_format, merge_items_game


OFFICIAL = '''"items_game"
{
    "items"
    {
        "100"
        {
            "name"        "official_name"
            "item_description"        "Official description"
            "visuals"
            {
                "skin"        "default"
            }
        }
        "200"
        {
            "name"        "new_official_item"
        }
    }
}
'''

MODDED = '''"items_game"
{
    "items"
    {
        "100"
        {
            "name"        "custom_name"
            "item_description"        "DOWNLOAD MODS ON DOTATHOUGHTS YOUTUBE"
            "visuals"
            {
                "asset_modifier"
                {
                    "type"        "particle"
                }
            }
        }
        "300"
        {
            "name"        "mod_only_item"
        }
    }
}
'''


class KeyValuesTests(unittest.TestCase):
    def test_merge_preserves_official_and_applies_mod_changes(self) -> None:
        merged, stats = merge_items_game(OFFICIAL, MODDED)

        self.assertIn('"custom_name"', merged)
        self.assertIn('"Official description"', merged)
        self.assertNotIn("DOWNLOAD MODS", merged)
        self.assertIn('"asset_modifier0"', merged)
        self.assertIn('"new_official_item"', merged)
        self.assertIn('"mod_only_item"', merged)
        self.assertEqual(stats.official_items, 2)
        self.assertEqual(stats.mod_items, 2)
        self.assertEqual(stats.common, 1)
        self.assertEqual(stats.patched, 1)
        self.assertEqual(stats.added, 1)

    def test_compact_keyvalues_are_expanded(self) -> None:
        compact = '"items_game" { "items" { "1" { "name" "value" } } }'
        fixed = fix_kv_format(compact)
        self.assertGreaterEqual(fixed.count("\n"), 7)
        self.assertIn('"name"\t\t"value"', fixed)


if __name__ == "__main__":
    unittest.main()
