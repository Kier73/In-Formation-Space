import json
import tempfile
import unittest
from pathlib import Path

from ifs_verify.capability_frontier import (
    RECORD_SCHEMA, SCHEMA, build_snapshot, canonical_digest, classify,
    render_markdown, scan_repository,
)

class CapabilityFrontierTests(unittest.TestCase):
    def test_classification_distinguishes_unrealized_states(self):
        cases = [
            ("The adapter is not yet implemented.", "N0", "not_implemented"),
            ("The function exists but is not yet connected.", "N2", "not_yet"),
            ("The path is not independently verified.", "N3", "not_verified"),
            ("The runtime currently supports a restricted subset.", "N4", "unsupported"),
            ("This requires an external host adapter.", "N5", "dependency"),
            ("Future work includes automatic composition.", "N1", "future_work"),
        ]
        for line, stage, marker in cases:
            with self.subTest(line=line):
                actual_stage, markers = classify(line, ".md")
                self.assertEqual(actual_stage, stage)
                self.assertIn(marker, markers)


    def test_classification_avoids_generic_math_and_code_false_positives(self):
        stage, markers = classify("The theorem requires x to be prime.", ".md")
        self.assertNotIn("dependency", markers)
        self.assertEqual(stage, "N1")
        stage, markers = classify('raise ValueError("Unsupported algebra")', ".py")
        self.assertNotIn("unsupported", markers)
        stage, markers = classify("todo = [item_id]", ".py")
        self.assertNotIn("todo", markers)
        stage, markers = classify("# TODO: implement the missing adapter", ".py")
        self.assertIn("todo", markers)
        stage, markers = classify("Capability depends on vld.gtn.delta-patch-repair.", ".md")
        self.assertNotIn("dependency", markers)
        stage, markers = classify("The next build is blocked by their unmerged predecessor.", ".md")
        self.assertEqual(stage, "N5")
        self.assertIn("dependency", markers)
        stage, markers = classify("The runtime requires a host and worker.", ".md")
        self.assertNotIn("dependency", markers)
        stage, markers = classify("This feature requires a missing adapter.", ".md")
        self.assertEqual(stage, "N5")
        stage, markers = classify("The request is awaiting publication.", ".md")
        self.assertNotIn("dependency", markers)
        stage, markers = classify("The roadmap includes several completed milestones.", ".md")
        self.assertNotIn("future_work", markers)

    def test_scan_records_exact_source_line_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "module.py"
            source.write_text(
                "def available_operation():\n    return True\n\n"
                "# TODO: automatic composition is not yet implemented.\n",
                encoding="utf-8",
            )
            items = scan_repository("Kier73/example", root)
            self.assertEqual(len(items), 1)
            item = items[0]
            self.assertEqual(item["schema"], RECORD_SCHEMA)
            self.assertEqual(item["path"], "module.py")
            self.assertIsNone(item["repository_revision"])
            self.assertEqual(item["line"], 4)
            self.assertEqual(item["stage"], "N0")
            self.assertIn("available_operation", item["file_callables"])
            self.assertEqual(len(item["source_sha256"]), 64)
            self.assertEqual(len(item["item_id"]), 64)

    def test_findings_bind_to_enclosing_callable_not_only_file_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "module.py").write_text(
                "def implemented():\\n    return True\\n\\n"
                "def pending_adapter():\\n    # TODO: remote execution is not yet implemented.\\n    pass\\n",
                encoding="utf-8",
            )
            items = scan_repository("Kier73/example", root)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["enclosing_callables"], ["pending_adapter"])
            self.assertIn("implemented", items[0]["file_callables"])

    def test_snapshot_is_deterministic_and_has_stage_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text(
                "Future work includes a real adapter.\n"
                "The adapter is not independently verified.\n",
                encoding="utf-8",
            )
            first = build_snapshot([("Kier73/example", root)], "abc123")
            second = build_snapshot([("Kier73/example", root)], "abc123")
            self.assertEqual(first, second)
            self.assertEqual(first["schema"], SCHEMA)
            self.assertEqual(first["item_count"], 2)
            self.assertEqual(first["stage_counts"]["N1"], 1)
            self.assertEqual(first["stage_counts"]["N3"], 1)
            self.assertEqual(first["snapshot_sha256"], canonical_digest({
                key: value for key, value in first.items() if key != "snapshot_sha256"
            }))


    def test_scan_includes_native_source_and_schema_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "kernel.rs").write_text("// TODO: reversible host adapter is not yet implemented.\nfn execute() {}\n", encoding="utf-8")
            (root / "contract.json").write_text('{"description":"future work: add typed decoder"}\n', encoding="utf-8")
            items = scan_repository("Kier73/native", root)
            self.assertEqual({item["path"] for item in items}, {"kernel.rs", "contract.json"})
            self.assertTrue(all(item["stage"] in {"N0", "N1"} for item in items))
            rust_item = next(item for item in items if item["path"] == "kernel.rs")
            self.assertIn("execute", rust_item["file_callables"])

    def test_missing_repository_is_reported_not_silently_ignored(self):
        snapshot = build_snapshot([("Kier73/missing", Path("/path/that/does/not/exist"))])
        self.assertEqual(snapshot["repositories_scanned"], 0)
        self.assertEqual(len(snapshot["failures"]), 1)
        self.assertEqual(snapshot["item_count"], 0)

    def test_markdown_retains_discovery_only_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("TODO: add a verified adapter.\n", encoding="utf-8")
            rendered = render_markdown(build_snapshot([("Kier73/example", root)]))
            self.assertIn("Promotion boundary", rendered)
            self.assertIn("does not prove capability absence", rendered)

if __name__ == "__main__":
    unittest.main()
