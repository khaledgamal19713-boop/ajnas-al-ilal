import unittest
from build_isnad_supervision import SplitComponents, normalised_text_hash


class SplitComponentTests(unittest.TestCase):
    def test_identical_text_hash_ignores_whitespace_and_unicode_composition(self):
        self.assertEqual(normalised_text_hash("قال  رسول\nالله"), normalised_text_hash("قال رسول الله"))

    def test_connected_meaning_groups_share_one_split_component(self):
        components = SplitComponents()
        components.union("group:477", "group:36")
        self.assertEqual(components.find("group:477"), components.find("group:36"))

    def test_unrelated_groups_remain_separate(self):
        components = SplitComponents()
        components.add("group:1")
        components.add("group:2")
        self.assertNotEqual(components.find("group:1"), components.find("group:2"))


if __name__ == "__main__":
    unittest.main()
