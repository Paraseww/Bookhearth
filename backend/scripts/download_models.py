"""Download the models Echo uses into its models folder, so PDFs are read and spoken without the internet.

    cd backend && .venv/bin/python scripts/download_models.py [folder]

The folder defaults to ECHO_MODELS_DIR, else backend/models. Run it once on a new machine and before
building the desktop app (the installer ships the folder). About 570 MB for Docling, plus about 330 MB\nfor the Kokoro voices (scripts/setup_voices.py; needs `pip install -r requirements-setup.txt`).
"""
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import config  # noqa: E402
from app.services.docling_service import models_complete  # noqa: E402

# Docling's downloader also fetches an ONNX copy of the layout model; Echo never uses it.
UNUSED = ("docling-project--docling-layout-heron-onnx",)


def main() -> None:
    from docling.utils.model_downloader import download_models

    folder = Path(sys.argv[1] if len(sys.argv) > 1 else config.MODELS_DIR)
    if models_complete(folder):
        print(f"Docling models already in {folder}.")
        import setup_voices

        setup_voices.main(os.path.join(str(folder), "kokoro"))
        return
    print(f"Downloading Docling models into {folder} ...")
    download_models(folder, progress=True, with_layout=True, with_tableformer=True, with_rapidocr=True,
                    with_code_formula=False, with_picture_classifier=False)
    for name in UNUSED:
        shutil.rmtree(folder / name, ignore_errors=True)
    if not models_complete(folder):
        sys.exit(f"Some Docling models are missing in {folder}: run this script again.")
    print("Done: Echo reads PDFs from this folder without the internet.")
    import setup_voices

    setup_voices.main(os.path.join(str(folder), "kokoro"))


if __name__ == "__main__":
    main()
