"""Turns the folder build.py collected into a package for the Microsoft Store.

    python setup\\store.py <work folder>\\Echo --makeappx <makeappx.exe> --out <Echo.msix> --name <identity name>
        --publisher <CN=...> --display "Bookhearth" --maker <publisher's shown name>

The names are the ones Partner Center shows under "Product identity". Without them a test package is made, which can
only be registered on a PC with Developer Mode. The Store signs the package itself.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ROOT = Path(__file__).resolve().parent.parent
TEST = {"name": "EchoAudioBooks.Test", "publisher": "CN=EchoTest", "display": "Bookhearth Store test", "maker": "Bookhearth test"}
# Windows 11 only, until Echo was tried on Windows 10 (that would be 10.0.19045.0).
OLDEST_WINDOWS = "10.0.22000.0"
NEWEST_TRIED = "10.0.26300.0"

# makeappx refuses files in these. Echo uses neither: a Word template in parts, and espeak-ng's voice variants.
NOT_IN_A_PACKAGE = ("default-docx-template", "!v")

MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
  xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
  xmlns:uap10="http://schemas.microsoft.com/appx/manifest/uap/windows10/10"
  xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
  IgnorableNamespaces="uap uap10 rescap">
  <Identity Name={name} Publisher={publisher} Version="{version}.0" ProcessorArchitecture="x64"/>
  <Properties>
    <DisplayName>{display_text}</DisplayName>
    <PublisherDisplayName>{maker_text}</PublisherDisplayName>
    <Logo>store\\Logo50.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="{oldest}" MaxVersionTested="{newest}"/>
  </Dependencies>
  <Resources><Resource Language="en-us"/></Resources>
  <Applications>
    <Application Id="Bookhearth" Executable="python\\pythonw.exe" uap10:RuntimeBehavior="packagedClassicApp"
      uap10:TrustLevel="mediumIL" uap10:Parameters="-m desktop">
      <uap:VisualElements DisplayName={display} Description="Your own books, read aloud to you."
        BackgroundColor="transparent" Square150x150Logo="store\\Logo150.png" Square44x44Logo="store\\Logo44.png"/>
    </Application>
  </Applications>
  <Capabilities><rescap:Capability Name="runFullTrust"/></Capabilities>
</Package>
"""


def echo_version():
    return json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["version"]


def manifest(name, publisher, display, maker, version):
    return MANIFEST.format(name=quoteattr(name), publisher=quoteattr(publisher), display=quoteattr(display),
                           display_text=escape(display), maker_text=escape(maker), version=version,
                           oldest=OLDEST_WINDOWS, newest=NEWEST_TRIED)


def pictures(echo):
    from PIL import Image

    icon = Image.open(echo / "backend" / "bookhearth.ico")
    icon.size = max(icon.info["sizes"])
    icon = icon.convert("RGBA")
    (echo / "store").mkdir(exist_ok=True)

    def put(name, size, part=1.0):
        side = int(size * part)
        page = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        page.alpha_composite(icon.resize((side, side), Image.LANCZOS), ((size - side) // 2, (size - side) // 2))
        page.save(echo / "store" / f"{name}.png")

    put("Logo50", 50)
    put("Logo150", 150, 0.66)
    put("Logo44", 44)
    for size in (16, 24, 32, 48, 256):  # the taskbar and the Start menu, without a coloured plate behind
        put(f"Logo44.targetsize-{size}_altform-unplated", size)
        put(f"Logo44.targetsize-{size}_altform-lightunplated", size)  # the same, when Windows is light


def index_icons(echo, makepri, run=subprocess.run):
    """Windows finds the see-through icons only through resources.pri; without it the icon gets a coloured square."""
    with tempfile.TemporaryDirectory() as spare:
        only = Path(spare) / "icons"  # the whole program would be read otherwise
        shutil.copytree(echo / "store", only / "store")
        shutil.copyfile(echo / "AppxManifest.xml", only / "AppxManifest.xml")
        config = Path(spare) / "priconfig.xml"
        for command in ([makepri, "createconfig", "/cf", config, "/dq", "en-US", "/o"],
                        [makepri, "new", "/pr", only, "/cf", config, "/mn", only / "AppxManifest.xml",
                         "/of", echo / "resources.pri", "/o"]):
            made = run(command, capture_output=True, text=True, errors="replace", check=False)
            if made.returncode:
                sys.exit(f"The icons could not be listed:\n{(made.stdout + made.stderr)[-1500:]}")


def leave_out(echo):
    for name in NOT_IN_A_PACKAGE:
        for found in list(echo.rglob(name)):
            shutil.rmtree(found) if found.is_dir() else found.unlink()


def main():
    ask = argparse.ArgumentParser()
    ask.add_argument("echo", type=Path)
    ask.add_argument("--makeappx", type=Path)
    ask.add_argument("--out", type=Path)
    for key, value in TEST.items():
        ask.add_argument(f"--{key}", default=value)
    given = ask.parse_args()
    leave_out(given.echo)
    pictures(given.echo)
    names = {key: getattr(given, key) for key in TEST}
    (given.echo / "AppxManifest.xml").write_text(manifest(version=echo_version(), **names), encoding="utf-8")
    print(f"Ready for the Store: {names['display']} {echo_version()}", flush=True)
    if given.makeappx:
        index_icons(given.echo, given.makeappx.with_name("makepri.exe"))
    if given.makeappx and given.out:
        packing = subprocess.run([given.makeappx, "pack", "/o", "/d", given.echo, "/p", given.out],
                                 capture_output=True, text=True, errors="replace", check=False)
        if packing.returncode:
            sys.exit("Packing stopped:\n" + "\n".join(line for line in packing.stdout.splitlines()
                                                       if line.strip() and not line.startswith("Processing"))[-1500:])
        print(f"{given.out}: {given.out.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
