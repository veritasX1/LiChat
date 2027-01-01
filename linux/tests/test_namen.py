"""Account and the window are put together from many files: a name given twice hides the one behind it, without a word (31.12.2026)."""
import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "lichat"


class Names(unittest.TestCase):
    def test_no_name_twice(self):
        classes = {}
        for file in SOURCE.glob("*.py"):
            for node in ast.parse(file.read_text()).body:
                if isinstance(node, ast.ClassDef):
                    classes.setdefault(node.name, []).append((file.stem, node))

        def parts(home, name):
            found = [c for c in classes.get(name, []) if c[0] == home] or (classes.get(name, []) if len(classes.get(name, [])) == 1 else [])
            for file, node in found:
                yield file, node
                for base in node.bases:
                    yield from parts(file, base.attr if isinstance(base, ast.Attribute) else base.id)
        for home, name, least in (("account", "Account", 10), ("app", "Window", 25)):
            seen, twice, all_parts = {}, [], dict.fromkeys(parts(home, name))
            self.assertGreaterEqual(len(all_parts), least)
            for file, node in all_parts:
                for made in {n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))} \
                        | {t.id for n in node.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}:
                    if made in seen:
                        twice.append(f"{made}: {seen[made]} und {file}")
                    seen[made] = file
            self.assertEqual(twice, [], name)


if __name__ == "__main__":
    unittest.main()
