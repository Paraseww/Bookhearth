"""Echo from the Microsoft Store: its books outlive the app, and the package is one Windows accepts."""
import importlib.util
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import desktop
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
HOME = {"LOCALAPPDATA": "/home/x/AppData/Local", "USERPROFILE": "/home/x"}


@pytest.fixture
def store():
    spec = importlib.util.spec_from_file_location("setup_store", ROOT / "setup" / "store.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_books_are_kept_outside_the_part_windows_deletes_with_the_app():
    folder = desktop.storage_dir(HOME, "win32", from_store=True)
    assert Path(folder) == Path("/home/x/Bookhearth")
    assert "AppData" not in folder


def test_elsewhere_the_books_stay_where_they_were():
    assert Path(desktop.storage_dir(HOME, "win32", from_store=False)) == Path("/home/x/AppData/Local/Echo/storage")
    assert desktop.storage_dir({**HOME, "ECHO_STORAGE_DIR": "/b"}, "win32", from_store=True) == "/b"


def test_only_windows_has_store_apps():
    assert desktop.is_store_app("linux") is False


def _manifest(store, **more):
    given = {"name": "1Echo.EchoAudioBooks", "publisher": "CN=A & B", "display": "Bookhearth", "maker": "Me", **more}
    return ET.fromstring(store.manifest(version="1.0.0", **given))


NS = {"m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
      "u": "http://schemas.microsoft.com/appx/manifest/uap/windows10"}


def test_the_package_carries_the_names_the_store_gave(store):
    made = _manifest(store)
    who = made.find("m:Identity", NS)
    assert (who.get("Name"), who.get("Publisher"), who.get("Version")) == ("1Echo.EchoAudioBooks", "CN=A & B", "1.0.0.0")
    assert made.find("m:Properties/m:DisplayName", NS).text == "Bookhearth"
    app = made.find("m:Applications/m:Application", NS)
    assert app.get("Id") == "Bookhearth"  # pinned icons hang on it: never change it after the first release
    assert app.get("Executable") == "python\\pythonw.exe"


def test_every_picture_the_package_names_is_made(store, tmp_path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "bookhearth.ico").write_bytes((ROOT / "backend" / "bookhearth.ico").read_bytes())
    store.pictures(tmp_path)
    look = _manifest(store).find("m:Applications/m:Application/u:VisualElements", NS)
    names = [look.get("Square150x150Logo"), look.get("Square44x44Logo"), _manifest(store).find("m:Properties/m:Logo", NS).text]
    for name in names:
        assert (tmp_path / name.replace("\\", "/")).is_file(), name


def test_files_the_package_can_not_hold_are_left_out(store, tmp_path):
    bad = [tmp_path / "docx/templates/default-docx-template/_rels/.rels", tmp_path / "backend/models/espeak-ng/espeak-ng-data/voices/!v/f1"]
    good = tmp_path / "a/keep.xml"
    for file in [*bad, good]:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    store.leave_out(tmp_path)
    assert good.exists() and not any(f.exists() for f in bad)


def test_the_version_is_echos(store):
    assert store.echo_version() == json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))["version"]


def _build():
    spec = importlib.util.spec_from_file_location("setup_build", ROOT / "setup" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    return build


def test_a_package_without_a_licence_text_gets_the_kept_one(tmp_path):
    build = _build()
    left = build.kept_licences(["docling-2.157.0", "proxy_tools-0.1.0", "unknown-1.0"], tmp_path)
    assert left == ["unknown-1.0"]
    assert "MIT License" in (tmp_path / "python-packages" / "docling-2.157.0" / "LICENSE.txt").read_text(encoding="utf-8")


def test_licence_texts_in_a_folder_of_their_own_are_found(tmp_path):
    text = tmp_path / "python/Lib/site-packages/pypdfium2-5.dist-info/licenses/BUILD_LICENSES/pdfium.txt"
    text.parent.mkdir(parents=True)
    text.write_text("BSD")
    (tmp_path / "python/LICENSE.txt").write_text("Python")
    screens = tmp_path / "screens"
    for name in ("next", "react", "react-dom", "lucide-react", "clsx", "tailwind-merge", "@fontsource/literata",
                 "@fontsource-variable/nunito-sans"):
        (screens / name).mkdir(parents=True)
    assert _build().licences(tmp_path / "python", tmp_path / "out", screens) == []
    assert list((tmp_path / "out").rglob("pdfium.txt"))


def test_windows_gets_see_through_icons_for_its_dark_and_light_colours(store, tmp_path):
    from PIL import Image

    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "bookhearth.ico").write_bytes((ROOT / "backend" / "bookhearth.ico").read_bytes())
    store.pictures(tmp_path)
    for look in ("unplated", "lightunplated"):
        for size in (16, 24, 32, 48, 256):
            icon = Image.open(tmp_path / "store" / f"Logo44.targetsize-{size}_altform-{look}.png")
            assert icon.size == (size, size)
            assert icon.getpixel((0, 0))[3] == 0, "a corner of the icon is not see-through"


def test_windows_is_told_where_the_icons_are(store, tmp_path):
    """Without resources.pri Windows never finds the see-through icons, and puts the plain one on a coloured square."""
    (tmp_path / "store").mkdir()
    (tmp_path / "store" / "Logo44.png").write_bytes(b"x")
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "other.png").write_bytes(b"x")
    (tmp_path / "AppxManifest.xml").write_text("<x/>")
    seen = []

    def run(command, **_):
        seen.append([str(part) for part in command])
        if "new" in seen[-1]:
            root = Path(seen[-1][seen[-1].index("/pr") + 1])
            assert sorted(p.name for p in root.rglob("*.png")) == ["Logo44.png"]  # not the thousands of other files
            Path(seen[-1][seen[-1].index("/of") + 1]).write_bytes(b"pri")
        return store.subprocess.CompletedProcess(command, 0, "", "")

    store.index_icons(tmp_path, Path("makepri.exe"), run=run)
    assert (tmp_path / "resources.pri").read_bytes() == b"pri"
    assert [line[1] for line in seen] == ["createconfig", "new"]
