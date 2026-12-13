"""Check migration graph shape without executing migrations or importing the app."""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def graph(directory: Path) -> dict[str, tuple[str, ...]]:
    revisions: dict[str, tuple[str, ...]] = {}
    for path in directory.glob("*.py"):
        values = {}
        for node in ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path)).body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            targets = node.targets if isinstance(node, ast.Assign) else (node.target,)
            for target in targets:
                if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                    values[target.id] = ast.literal_eval(node.value)
        if "revision" not in values:
            continue
        revision = values["revision"]
        if revision in revisions:
            raise ValueError(f"duplicate revision: {revision}")
        parents = values.get("down_revision")
        revisions[revision] = (
            () if parents is None else (parents,) if isinstance(parents, str) else tuple(parents)
        )
    return revisions


class MigrationGraphTests(unittest.TestCase):
    def check_graph(self, revisions, *, root, head):
        parents = {parent for edges in revisions.values() for parent in edges}
        self.assertEqual(parents - revisions.keys(), set(), "missing parent revisions")
        self.assertEqual({key for key, edges in revisions.items() if not edges}, {root})
        self.assertEqual(revisions.keys() - parents, {head})
        active, visited = set(), set()

        def visit(revision):
            self.assertNotIn(revision, active, "cycle in migration graph")
            if revision in visited:
                return
            active.add(revision)
            for parent in revisions[revision]:
                visit(parent)
            active.remove(revision)
            visited.add(revision)

        for revision in revisions:
            visit(revision)
        self.assertEqual(visited, revisions.keys())

    def test_alembic_main_graph(self):
        revisions = graph(ROOT / "alembic/versions")
        self.check_graph(revisions, root="20260418_01", head="20261111_23")
        self.assertEqual(set(revisions["20261111_23"]), {"20260914_22", "20261111_21a"})
        # The authorized native preview targets 22; 23 merges its runtime sibling.
        self.assertEqual(set(revisions["20260914_22"]), {"20260912_20", "20260913_21"})
        self.assertEqual(revisions["20261111_21a"], ("20260913_21",))
        self.assertNotIn("20260914_22", revisions["20261111_21a"])

    def test_selection_graph_is_separate(self):
        revisions = graph(ROOT / "src/multilang/db/selection_migrations/versions")
        self.check_graph(revisions, root="selection_0001", head="selection_0001")

    def test_missing_parent_is_rejected(self):
        with self.assertRaisesRegex(AssertionError, "missing parent"):
            self.check_graph({"a": (), "b": ("absent",)}, root="a", head="b")

    def test_cycle_is_rejected(self):
        with self.assertRaisesRegex(AssertionError, "cycle"):
            self.check_graph(
                {"a": (), "b": ("c",), "c": ("b",), "head": ("a", "b")},
                root="a", head="head",
            )


if __name__ == "__main__":
    unittest.main()