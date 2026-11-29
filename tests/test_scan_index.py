"""Indexed issue/conflict lookups must match the original pairwise rules."""
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import file_ops
from file_ops import IssueIndex, ScanIssue, affected


class IssueIndexTests(unittest.TestCase):
    def test_matches_pairwise_rule_for_random_trees(self):
        generator = random.Random(7)
        parts = ["a", "A", "b", "doc", "Doc", "x y", "ą"]
        def path():
            return "/".join(generator.choice(parts) for _ in range(generator.randint(1, 4)))
        for _ in range(40):
            issues = [ScanIssue(generator.choice(["", path(), path()]) if generator.random() < 0.1 else path(),
                                generator.choice(["source", "destination"]), f"m{index}", generator.random() < 0.5)
                      for index in range(generator.randint(0, 8))]
            index = IssueIndex(issues)
            for name in {path() for _ in range(80)}:
                expected = [issue for issue in issues if affected(name, issue)]
                self.assertEqual(index.matching(name), expected, name)
                self.assertEqual(index.affects(name), bool(expected), name)

    def test_conflict_propagates_to_descendants_only(self):
        import tempfile
        from config import Settings
        with tempfile.TemporaryDirectory() as temp:
            source, backup = Path(temp, "s"), Path(temp, "b")
            (source / "item").mkdir(parents=True)
            (source / "item" / "child.txt").write_text("x")
            (source / "item2.txt").write_text("y")
            backup.mkdir()
            (backup / "item").write_text("file instead of folder")
            rows = {row.relative: row.status for row in file_ops.compare(Settings(str(source), str(backup))).rows}
        self.assertEqual(rows["item"], "conflict")
        self.assertEqual(rows["item/child.txt"], "conflict")
        self.assertEqual(rows["item2.txt"], "source_only")


if __name__ == "__main__":
    unittest.main()
