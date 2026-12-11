"""Make Echo's Kokoro voice folder, once, so Echo speaks without the internet.

    cd backend && .venv/bin/pip install -r requirements-setup.txt
    .venv/bin/python scripts/setup_voices.py [folder]      # also run by scripts/download_models.py

Downloads Kokoro-82M's own files from Hugging Face (hexgrad/Kokoro-82M: model, config, 12 voices) and turns
the model into an ONNX file that also gives each sound's length (Kokoro's KModelForONNX; word timings for
read-along). Also fetches spaCy's small English model, and on Windows espeak-ng (run by Echo as a separate
program for unknown words; its own GPL licence ships beside it). About 330 MB. Builds in "<folder>.tmp" and
renames it at the end, so a broken run never leaves a half folder.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import config  # noqa: E402
from app.services.kokoro.engine import FOLDER_VERSION, ONNX_NAME, VOICE_IDS, voices_complete  # noqa: E402

REPO = "hexgrad/Kokoro-82M"
MODEL_FILE = "kokoro-v1_0.pth"
SPACY_WHEEL = ("https://github.com/explosion/spacy-models/releases/download/"
               "en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl")
ESPEAK_MSI = "https://github.com/espeak-ng/espeak-ng/releases/download/1.52.0/espeak-ng.msi"
CHECK_TEXT_PHONEMES = "hˈɛlO ðˈɛɹ."  # "Hello there."


def _download(url: str, dest: Path) -> Path:
    print(f"  downloading {url.rsplit('/', 1)[-1]} ...", flush=True)
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    return dest


def export_onnx(config_path: Path, model_path: Path, out: Path) -> None:
    """Kokoro's built-in KModelForONNX, with the ONNX-safe STFT, as an ONNX file (inputs input_ids, style,
    speed; outputs waveform, duration)."""
    import torch

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from kokoro_model.model import KModel, KModelForONNX

    model = KModel(repo_id=REPO, config=str(config_path), model=str(model_path), disable_complex=True).eval()
    ids = torch.randint(1, 100, (1, 60), dtype=torch.long)
    ids[0, 0] = ids[0, -1] = 0
    torch.onnx.export(
        KModelForONNX(model).eval(), (ids, torch.randn(1, 256), torch.tensor([1.0])), str(out),
        input_names=["input_ids", "style", "speed"], output_names=["waveform", "duration"],
        dynamic_axes={"input_ids": {1: "tokens"}, "waveform": {0: "samples"}, "duration": {0: "tokens"}},
        opset_version=20, do_constant_folding=True, dynamo=False,
    )


def save_voices(paths: dict, folder: Path) -> None:
    """Each voice pack (.pt, [510, 1, 256]) as float32 .npy, so the app never needs torch to read it."""
    import numpy as np
    import torch

    folder.mkdir(parents=True, exist_ok=True)
    for vid, path in paths.items():
        np.save(folder / f"{vid}.npy", torch.load(path, map_location="cpu", weights_only=True).numpy().astype(np.float32))


def fetch_spacy(folder: Path, work: Path) -> None:
    wheel = _download(SPACY_WHEEL, work / "en_core_web_sm.whl")
    with zipfile.ZipFile(wheel) as z:
        z.extractall(work / "spacy-wheel")
    shutil.copytree(work / "spacy-wheel" / "en_core_web_sm", folder / "spacy" / "en_core_web_sm")


def fetch_espeak_windows(models_dir: Path, work: Path) -> None:
    """espeak-ng.exe + espeak-ng-data unpacked from the official installer (no install, no admin)."""
    target = models_dir / "espeak-ng"
    if (target / "espeak-ng.exe").is_file():
        return
    msi = _download(ESPEAK_MSI, work / "espeak-ng.msi")
    unpacked = work / "espeak-msi"
    subprocess.run(["msiexec", "/a", str(msi), "/qn", f"TARGETDIR={unpacked}"], check=True, timeout=600)
    exe = next(unpacked.rglob("espeak-ng.exe"))
    shutil.copytree(exe.parent, target)
    (target / "ABOUT.txt").write_text(
        "espeak-ng 1.52.0 (https://github.com/espeak-ng/espeak-ng), GPL-3.0-or-later, source at that address.\n"
        "Echo runs it as a separate program to pronounce words its own dictionaries don't know.\n")


def self_check(folder: Path) -> None:
    """Speak one sentence: sound and one duration per input id, else fail loudly."""
    import numpy as np
    import onnxruntime as ort

    vocab = json.loads((folder / "config.json").read_text(encoding="utf-8"))["vocab"]
    ids = [0, *[vocab[p] for p in CHECK_TEXT_PHONEMES if p in vocab], 0]
    style = np.load(folder / "voices" / "af_heart.npy")[len(ids) - 3]
    sess = ort.InferenceSession(str(folder / ONNX_NAME), providers=["CPUExecutionProvider"])
    audio, dur = sess.run(None, {"input_ids": np.array([ids], dtype=np.int64), "style": style.astype(np.float32),
                                 "speed": np.array([1.0], dtype=np.float32)})
    if len(dur) != len(ids) or len(audio) == 0 or len(audio) != int(dur.sum()) * 600:
        raise RuntimeError(f"Voice check failed: {len(audio)} samples, {len(dur)} durations for {len(ids)} ids")


def build(folder: Path) -> None:
    from huggingface_hub import hf_hub_download

    tmp = folder.with_name(folder.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as w:
        work = Path(w)
        print("Kokoro files ...", flush=True)
        cfg = Path(hf_hub_download(REPO, "config.json", cache_dir=work / "hf"))
        pth = Path(hf_hub_download(REPO, MODEL_FILE, cache_dir=work / "hf"))
        voices = {vid: hf_hub_download(REPO, f"voices/{vid}.pt", cache_dir=work / "hf") for vid in VOICE_IDS}
        shutil.copy(cfg, tmp / "config.json")
        print("Making the voice file with word timings ...", flush=True)
        export_onnx(cfg, pth, tmp / ONNX_NAME)
        save_voices(voices, tmp / "voices")
        print("spaCy English model ...", flush=True)
        fetch_spacy(tmp, work)
        if os.name == "nt":
            print("espeak-ng ...", flush=True)
            fetch_espeak_windows(folder.parent, work)
    (tmp / "VERSION").write_text(FOLDER_VERSION)
    self_check(tmp)
    if not voices_complete(tmp):
        raise RuntimeError(f"Voice folder incomplete in {tmp}")
    shutil.rmtree(folder, ignore_errors=True)
    tmp.rename(folder)


def main(folder: str = config.KOKORO_DIR) -> None:
    root = Path(folder)
    if voices_complete(root):
        print(f"Voices already in {root}.")
    else:
        build(root)
        print(f"Voices ready in {root}: Echo speaks without the internet.")
    if not config.espeak_path():
        print("espeak-ng is not installed, so unknown names are spelled out letter by letter. "
              "On Linux: sudo apt install espeak-ng")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else config.KOKORO_DIR)
