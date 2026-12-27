"""Echo runs without a console on Windows: a program it starts must not open a black window of its own."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
STARTS = {"run", "Popen", "call", "check_call", "check_output", "_run"}


def _starts_a_program(call: ast.Call) -> bool:
    f = call.func
    if not isinstance(f, ast.Attribute) or f.attr not in STARTS or not isinstance(f.value, ast.Name):
        return False
    return f.value.id == "subprocess" or (f.attr == "_run" and any(k.arg == "capture_output" for k in call.keywords))


def test_every_program_is_started_without_a_window():
    found, bare = 0, []
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and _starts_a_program(node):
                found += 1
                if not any(k.arg == "creationflags" for k in node.keywords):
                    bare.append(f"{path.relative_to(APP)}:{node.lineno}")
    assert found >= 10 and bare == []
