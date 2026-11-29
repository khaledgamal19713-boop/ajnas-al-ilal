import unittest
from build_route_contrasts import narrator_chain, lcs_matches, difference_events


class RouteContrastTests(unittest.TestCase):
    def test_excludes_collection_author_and_null_ids(self):
        route = {"narrators_source_order": [
            {"pos": 0, "rawi_id": 999},
            {"pos": 1, "rawi_id": 10},
            {"pos": 2, "rawi_id": None},
            {"pos": 3, "rawi_id": 20},
        ]}
        self.assertEqual(narrator_chain(route), [10, 20])

    def test_lcs_and_gap_events(self):
        left = [1, 2, 3, 4]
        right = [1, 8, 3, 4, 5]
        matches = lcs_matches(left, right)
        self.assertEqual([left[i] for i, _ in matches], [1, 3, 4])
        events = difference_events(left, right, matches)
        self.assertEqual(events, [
            {"after_shared_narrator_id": 1, "before_shared_narrator_id": 3,
             "baseline_only_ids": [2], "comparison_only_ids": [8]},
            {"after_shared_narrator_id": 4, "before_shared_narrator_id": None,
             "baseline_only_ids": [], "comparison_only_ids": [5]},
        ])

    def test_identical_sequences_have_no_events(self):
        seq = [3, 4, 5]
        self.assertEqual(difference_events(seq, seq, lcs_matches(seq, seq)), [])


if __name__ == "__main__":
    unittest.main()
