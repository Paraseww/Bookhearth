"""Collects everything the installed Echo needs in one clean folder, ready for Echo.iss.

    python setup\\build.py <work folder> --python <unpacked python.org NuGet package>\\tools --uv <uv.exe> --models <models folder>

Run it on Windows with any Python 3.12, after ``scripts\\dev.ps1 build`` (the screens). The models folder is the one
``backend\\scripts\\download_models.py`` fills. Nothing of the person who builds is copied: only the lists below.
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ROOT / "setup" / "packages.txt"
BACKEND_FILES = ("desktop.py", "window_bar.py", "window_taskbar.py", "window_zoom.py", "bookhearth.ico")
MODELS = ("RapidOcr", "docling-project--docling-layout-heron", "docling-project--docling-models", "espeak-ng", "kokoro")

# Python's own parts and package folders that only developers use.
UNUSED = (
    "include", "libs", "Lib/test", "Lib/idlelib", "Lib/tkinter", "Lib/turtledemo", "Lib/ensurepip", "Lib/lib2to3",
    "Lib/site-packages/torch/include", "Lib/site-packages/torch/share", "Lib/site-packages/bin",
)
UNUSED_FILES = ("Lib/site-packages/torch/**/*.lib", "Lib/site-packages/**/*.pdb", "Lib/site-packages/**/*.pyi")
TEST_FOLDERS = ("pandas", "scipy", "sympy", "networkx", "shapely")

# Echo's Python looks only at its own folders. "import site" must stay out: it would also bring in the packages the
# person has in AppData\\Roaming\\Python. The two win32 folders are what pywin32 would have added through it.
PATHS = ("python312.zip\nDLLs\nLib\nLib\\site-packages\nLib\\site-packages\\win32\nLib\\site-packages\\win32\\lib\n"
         "..\\backend\n")

# Python's ready files are not checked against the files' times: installing changes those.
READY = ("-m", "compileall", "-q", "-j", "4", "--invalidation-mode", "unchecked-hash")

ESPEAK = """espeak-ng says unusual names. It is a separate program that Echo starts; it is not part of Echo's own code.
Licence: GNU General Public License, version 3 or later (https://www.gnu.org/licenses/gpl-3.0.html)
Source code: https://github.com/espeak-ng/espeak-ng/releases
"""


def copy(source, target, *skip):
    shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", *skip))


def slim(python):
    for name in UNUSED:
        shutil.rmtree(python / name, ignore_errors=True)
    for pattern in UNUSED_FILES:
        for file in list(python.glob(pattern)):
            file.unlink()
    for package in TEST_FOLDERS:
        for folder in list((python / "Lib/site-packages" / package).rglob("tests")):
            shutil.rmtree(folder, ignore_errors=True)


def kept_licences(packages, target):
    """Texts from the projects' own pages, for packages that bring none. Returns the packages still without one."""
    left = []
    for package in packages:
        kept = sorted((ROOT / "setup" / "licences").glob(f"{package.rsplit('-', 1)[0]}*.txt"))
        for file in kept:
            place = target / "python-packages" / package / file.name.replace(file.stem.split("-")[0], "LICENSE", 1)
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, place)
        if not kept:
            left.append(package)
    return left


def licences(python, target, screens=ROOT / "frontend" / "node_modules"):
    """The licence texts of everything inside Echo. Returns the packages that bring no text."""
    target.mkdir(parents=True, exist_ok=True)
    wanted = re.compile(r"(licen[cs]e|copying|notice|authors)", re.IGNORECASE)
    without = []
    for info in sorted((python / "Lib/site-packages").glob("*.dist-info")):
        files = [f for f in info.rglob("*") if f.is_file() and wanted.search(str(f.relative_to(info)))]
        for file in files:
            place = target / "python-packages" / info.name.removesuffix(".dist-info") / file.relative_to(info)
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, place)
        if not files:
            without.append(info.name.removesuffix(".dist-info"))
    for name in ("next", "react", "react-dom", "lucide-react", "clsx", "tailwind-merge", "@fontsource/literata",
                 "@fontsource-variable/nunito-sans"):
        for file in (f for f in (screens / name).iterdir() if f.is_file() and wanted.search(f.name)):
            place = target / "screens-and-fonts" / name.replace("/", " ").lstrip("@") / file.name
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, place)
    shutil.copyfile(python / "LICENSE.txt", target / "Python.txt")
    shutil.copyfile(ROOT / "backend/app/services/kokoro/LICENSE-misaki.txt", target / "Kokoro and misaki (Apache 2.0).txt")
    shutil.copyfile(ROOT / "backend/app/services/kokoro/LICENSE-spacy.txt", target / "spaCy (MIT).txt")
    (target / "espeak-ng.txt").write_text(ESPEAK, encoding="utf-8")
    return kept_licences(without, target)


def main():
    ask = argparse.ArgumentParser()
    ask.add_argument("work", type=Path)
    ask.add_argument("--python", type=Path, required=True)
    ask.add_argument("--uv", type=Path, required=True)
    ask.add_argument("--models", type=Path, required=True)
    given = ask.parse_args()
    if not (ROOT / "frontend/out/index.html").is_file():
        sys.exit("The screens are missing: run scripts\\dev.ps1 build first.")
    echo = given.work / "Echo"
    if echo.exists():
        shutil.rmtree(echo)
    python = echo / "python"

    print("1/5 Python", flush=True)
    copy(given.python, python)
    print("2/5 Packages", flush=True)
    subprocess.run([given.uv, "pip", "install", "--python", python / "python.exe", "--no-deps", "--link-mode", "copy",
                    "--index", "https://download.pytorch.org/whl/cpu", "--index-strategy", "unsafe-best-match",
                    "--break-system-packages", "-r", PACKAGES], check=True)
    slim(python)
    for file in (python / "Lib/site-packages/pywin32_system32").glob("*.dll"):
        shutil.copyfile(file, python / file.name)  # where they are found without "import site"
    print("3/5 Echo, its voices and its reading models", flush=True)
    copy(ROOT / "backend/app", echo / "backend/app")
    for name in BACKEND_FILES:
        shutil.copyfile(ROOT / "backend" / name, echo / "backend" / name)
    for name in MODELS:
        copy(given.models / name, echo / "backend/models" / name, ".cache")
    copy(ROOT / "frontend/out", echo / "frontend/out")
    print("4/5 Licences", flush=True)
    shutil.copyfile(ROOT / "LICENSE.md", echo / "LICENSE.md")
    without = licences(python, echo / "licences")
    print("   no licence text inside:", ", ".join(without) or "none")
    print("5/5 Getting Python's files ready, for a quick first start", flush=True)
    subprocess.run([python / "python.exe", *READY, python / "Lib", echo / "backend"], check=False,
                   stdout=subprocess.DEVNULL)
    (python / "python312._pth").write_text(PATHS, encoding="utf-8")

    files = [f for f in echo.rglob("*") if f.is_file()]
    print(f"Done: {len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.0f} MB, "
          f"longest path {max(len(str(f.relative_to(echo))) for f in files)} letters: {echo}")


if __name__ == "__main__":
    main()
