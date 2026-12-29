"""The window is put together from many parts (mixins). A name two of them use is one function in place of the other, without a word: „Neues Gespräch beginnen …“ would have
opened „LiChat neu einrichten?“ that way (29.12.2026). Reads the source only, no window: python3 -m unittest test_fensterteile"""
import ast
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "lichat"

def parts_of(tree, name):
    window = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
    return window, [ast.unparse(base).rpartition(".")[2] for base in window.bases if not ast.unparse(base).startswith(("Adw.", "Gtk."))]


class Parts(unittest.TestCase):
    def test_no_name_twice(self):
        classes = {}
        for path in HERE.glob("*.py"):
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(node, ast.ClassDef):
                    classes[node.name] = node
        window, parts = parts_of(ast.parse((HERE / "app.py").read_text(encoding="utf-8")), "Window")
        self.assertGreater(len(parts), 20)
        seen, twice = {}, []
        for node in (window, *(classes[p] for p in parts)):
            functions = {n.name for n in node.body if isinstance(n, ast.FunctionDef)}
            dialogs = set(re.findall(r"self\.(\w+_dialog)\s*=(?!=)\s*(?:Adw|Gtk)", ast.unparse(node)))
            for name in functions | dialogs:
                if name in seen and not name.startswith("__"):
                    twice.append(f"{name}: {seen[name]} und {node.name}")
                seen.setdefault(name, node.name)
        self.assertEqual(twice, [])


if __name__ == "__main__":
    unittest.main()
