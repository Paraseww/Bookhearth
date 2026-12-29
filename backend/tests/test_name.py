"""The app is called Bookhearth (user's choice, 2026-12-29). Kokoro's own voice "Echo" keeps its name."""
import ast
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def _texts(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    notes = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}  # docstrings
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)) and id(node) not in notes:
            yield node.value if isinstance(node.value, str) else node.value.decode("utf-8", "ignore")


def test_no_message_says_the_old_name():
    files = [*BACKEND.glob("app/**/*.py"), BACKEND / "desktop.py"]
    left = [(f.name, t) for f in files if f.name != "voices.py" for t in _texts(f) if re.search(r"\bEcho\b", t)]
    # The daily app's books are in this folder: it keeps its name, or they would seem to be gone.
    assert left == [("desktop.py", "Echo")]


def test_links_go_to_the_projects_new_address():
    root = BACKEND.parent
    files = [root / "README.md", root / "LICENSE.md", root / "PRIVACY.md", *root.glob("docs/*.md"), *root.glob("setup/*.*")]
    old = re.compile(r"github\.com/Paraseww/(?!Bookhearth\b)")
    assert [f.name for f in files if old.search(f.read_text(encoding="utf-8"))] == []
