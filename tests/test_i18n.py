"""Every Lithuanian message shown to the user has an English translation."""
import ast
from pathlib import Path
import re
import unittest

from i18n import translate

SOURCE = Path(__file__).resolve().parents[1]
# main.py only holds demo file contents and command-line help; portable_bootstrap.py
# (present in the package) shows its own diagnostics. Neither is translated UI.
MODULES = sorted(path for path in SOURCE.glob("*.py") if path.name not in ("main.py", "i18n.py", "portable_bootstrap.py"))
LITHUANIAN = re.compile(r"[ąčęėįšųūžĄČĘĖĮŠŲŪŽ]")


def lithuanian_strings(path):
    """(line, text, composed) for string literals with Lithuanian letters, docstrings excluded.

    composed: a constant part of an f-string. At runtime the whole message is
    translated, so such parts must be covered by fragments, not exact entries.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
                skip.add(id(node.body[0].value))
        if isinstance(node, ast.JoinedStr):
            for value in node.values:
                skip.add(id(value))
                if isinstance(value, ast.Constant) and LITHUANIAN.search(value.value):
                    yield node.lineno, value.value, True
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip
                and LITHUANIAN.search(node.value)):
            yield node.lineno, node.value, False


class TranslationCoverageTests(unittest.TestCase):
    def test_messages_have_english_translations(self):
        missing = []
        for path in MODULES:
            for line, text, composed in lithuanian_strings(path):
                # A marker prevents exact matches, as with a path or number appended at runtime.
                english = translate("\0" + text + "\0", "en")[1:-1] if composed else translate(text, "en")
                if LITHUANIAN.search(english):
                    missing.append(f"{path.name}:{line}: {text!r} -> {english!r}")
        self.assertEqual(missing, [], "\n".join(missing))

    def test_translation_keeps_file_names(self):
        self.assertEqual(translate("Užrašai/Idėjos.md", "en"), "Užrašai/Idėjos.md")


if __name__ == "__main__":
    unittest.main()
