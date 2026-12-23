import unittest

from exchange import build_exchange, canonical, digest, directed_exchange, extract_terms


class ExchangeTests(unittest.TestCase):
    def observation(self, name, terms, status="observed"):
        core = {"repository": name, "status": status,
                "terms": [{"term": term, "count": 1} for term in terms]}
        if status == "observed":
            core["observation_digest"] = digest(core)
        return core

    def test_canonical_digest_is_order_independent(self):
        self.assertEqual(canonical({"b": 2, "a": 1}), canonical({"a": 1, "b": 2}))
        self.assertEqual(digest({"b": 2, "a": 1}), digest({"a": 1, "b": 2}))

    def test_token_extraction_is_deterministic_and_filters_common_words(self):
        self.assertEqual(extract_terms("The structural observer observes structural data"),
                         [{"term": "structural", "count": 2},
                          {"term": "observer", "count": 1},
                          {"term": "observes", "count": 1}])

    def test_tokenizer_removes_urls_markup_code_and_boilerplate(self):
        source = (
            "Invariant observer relation [proof](https://github.com/Kier73/example)\\n"
            "```python\\n"
            "hiddenconcept = 1\\n"
            "```\\n"
            "| build | linux |"
        )
        self.assertEqual(extract_terms(source),
                         [{"term": "invariant", "count": 1},
                          {"term": "observer", "count": 1},
                          {"term": "proof", "count": 1},
                          {"term": "relation", "count": 1}])

    def test_exchange_is_directed_and_evidence_bound(self):
        left = self.observation("owner/left", ["invariant", "observer", "structure", "proof"])
        right = self.observation("owner/right", ["invariant", "observer", "structure", "compiler"])
        forward = directed_exchange(left, right)
        reverse = directed_exchange(right, left)
        self.assertEqual(forward["signal"], "shared_vocabulary_candidate")
        self.assertEqual(forward["source"], "owner/left")
        self.assertEqual(forward["recipient"], "owner/right")
        self.assertNotEqual(forward["exchange_digest"], reverse["exchange_digest"])
        self.assertEqual(forward["interpretation_status"], "lexical_candidate_only")

    def test_all_ordered_pairs_are_present_and_inboxes_receive_all_peers(self):
        peers = [
            self.observation("owner/a", ["alpha", "invariant", "structure"]),
            self.observation("owner/b", ["beta", "invariant", "structure"]),
            self.observation("owner/c", ["gamma", "invariant", "structure"]),
        ]
        bundle = build_exchange(peers, "2026-12-23T00:00:00+00:00")
        self.assertEqual(bundle["summary"]["directed_exchange_count"], 6)
        self.assertEqual(len(bundle["inboxes"]["owner/a"]["messages"]), 2)
        self.assertEqual({m["source"] for m in bundle["inboxes"]["owner/a"]["messages"]},
                         {"owner/b", "owner/c"})

    def test_unavailable_peer_is_not_misrepresented_as_a_discovery(self):
        left = self.observation("owner/left", ["invariant", "observer", "structure"])
        right = self.observation("owner/right", [], status="unavailable")
        self.assertEqual(directed_exchange(left, right)["signal"], "insufficient_observation")


if __name__ == "__main__":
    unittest.main()
