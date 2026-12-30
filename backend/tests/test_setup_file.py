"""The setup file: what goes into the installed Echo, and what removing it leaves alone."""
import importlib.util
import json
import re
from pathlib import Path

import pytest
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent.parent
RECIPE = (ROOT / "setup" / "Echo.iss").read_text(encoding="utf-8")


def _name(text):
    return re.sub(r"[-_.]+", "-", text).lower()


def _packages():
    lines = (ROOT / "setup" / "packages.txt").read_text(encoding="utf-8").splitlines()
    return dict((_name(a), b) for a, b in (line.split("==") for line in lines if line and not line.startswith("#")))


@pytest.fixture
def build():
    spec = importlib.util.spec_from_file_location("setup_build", ROOT / "setup" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_package_list_fits_echos_requirements():
    have = _packages()
    for line in (ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            wanted = Requirement(line)
            assert _name(wanted.name) in have, f"{wanted.name} is missing in setup/packages.txt"
            assert wanted.specifier.contains(have[_name(wanted.name)]), f"{wanted.name}: another version is wanted"


def test_no_leftover_tools_go_out():
    assert not {"edge-tts", "onnx", "pytest", "ruff", "pymupdf", "phonemizer", "espeakng-loader"} & set(_packages())


def test_no_package_that_windows_blocks_and_echo_does_not_need():
    assert not {"docling-parse", "spacy", "thinc", "blis", "preshed", "srsly", "cymem", "murmurhash"} & set(_packages())


def test_pythons_ready_files_stay_usable_after_installing(build):
    """Installing changes the files' times: files checked by time were made again, and the first start took 47 s."""
    assert "unchecked-hash" in build.READY


def test_echo_uses_only_its_own_python_folders(build):
    lines = build.PATHS.splitlines()
    assert "..\\backend" in lines and "Lib\\site-packages" in lines
    assert not [line for line in lines if ":" in line]
    assert "import site" not in lines  # it brings in the packages of the person's own Python


def test_every_backend_file_the_window_needs_is_copied(build):
    window_files = {p.name for p in (ROOT / "backend").glob("*.py")}
    assert window_files <= set(build.BACKEND_FILES)


def test_slimming_keeps_the_programs_and_drops_what_only_developers_use(build, tmp_path):
    packages = tmp_path / "Lib" / "site-packages"
    keep = [packages / "torch/lib/torch_cpu.dll", packages / "numpy/tests/x.py", packages / "scipy/linalg/a.py"]
    drop = [packages / "torch/include/a.h", packages / "torch/lib/torch.lib", packages / "scipy/linalg/tests/t.py",
            tmp_path / "Lib/test/t.py"]
    for file in keep + drop:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    build.slim(tmp_path)
    assert all(f.exists() for f in keep)
    assert not any(f.exists() for f in drop)


def test_the_setup_file_has_echos_version():
    version = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["version"]
    assert f'#define Version "{version}"' in RECIPE


def test_the_setup_file_says_bookhearth_and_takes_no_store_files():
    shown = [line for line in RECIPE.splitlines() if not line.lstrip().startswith((";", "{", "//"))]
    left = [line for line in shown if re.search(r"\bEcho\b", line.replace("{#Work}\\Echo", "").replace("}\\Echo'", ""))]
    assert not left
    assert "OutputBaseFilename=Bookhearth-Setup-{#Version}" in RECIPE
    for name in ("AppxManifest.xml", "resources.pri", "store"):
        assert name in re.search(r'Excludes: "([^"]+)"', RECIPE)[1]


def test_updates_and_removal_never_touch_the_books_by_themselves():
    for section in ("InstallDelete", "UninstallDelete"):
        body = re.search(rf"\[{section}\](.*?)\n\[", RECIPE, re.S)[1]
        for name in re.findall(r'Name: "([^"]+)"', body):
            assert name == "{app}" or name.startswith("{app}\\"), name
    assert "localappdata}\\Echo'" in RECIPE and "MB_DEFBUTTON2" in RECIPE and "UninstallSilent" in RECIPE
    assert not re.search(r"DefaultDirName=\{localappdata\}\\Echo\s*$", RECIPE, re.M)


def test_windows_10_and_11_are_welcome_and_get_the_part_that_shows_the_screens():
    assert "MinVersion=10.0.19045" in RECIPE
    assert len(re.findall(r"MicrosoftEdgeWebview2Setup\.exe.*Check: NeedsWebView2", RECIPE)) == 2
