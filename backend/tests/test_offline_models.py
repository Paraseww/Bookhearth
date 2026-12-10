"""Docling's models come from Echo's own folder, so reading PDFs never needs the internet."""
import os

import pytest

from app import config
from app.services import docling_service
from app.services.docling_service import MODEL_FOLDERS, DoclingService, docling_models_dir

# conftest replaces _get_converter in every test; keep the real one to check what it builds.
_REAL_GET_CONVERTER = DoclingService.__dict__["_get_converter"]


def _fill(folder):
    for name in MODEL_FOLDERS:
        (folder / name).mkdir(parents=True)
        (folder / name / "model.bin").write_bytes(b"x")


@pytest.fixture
def models(monkeypatch, tmp_path):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setattr(config, "MODELS_DIR", str(tmp_path / "models"))
    docling_models_dir.cache_clear()
    yield tmp_path / "models"
    docling_models_dir.cache_clear()


def test_full_models_folder_is_used(models):
    _fill(models)
    assert docling_models_dir() == models
    assert os.environ.get("HF_HUB_OFFLINE") == "1"


def test_missing_or_partial_folder_means_download(models):
    assert docling_models_dir() is None
    _fill(models)
    for f in (models / MODEL_FOLDERS[0]).iterdir():
        f.unlink()  # an empty model folder is as good as none
    docling_models_dir.cache_clear()
    assert docling_models_dir() is None
    assert "HF_HUB_OFFLINE" not in os.environ


def test_converters_read_models_from_the_folder(models, tmp_path):
    from docling.datamodel.base_models import InputFormat

    _fill(models)
    svc = DoclingService(storage_dir=str(tmp_path / "storage"))
    for kwargs in ({}, {"ocr": True}, {"ocr": True, "full_page": True}):
        converter = _REAL_GET_CONVERTER(svc, **kwargs)
        assert converter.format_to_options[InputFormat.PDF].pipeline_options.artifacts_path == models


def test_converters_without_folder_keep_docling_download(models, tmp_path):
    from docling.datamodel.base_models import InputFormat

    svc = DoclingService(storage_dir=str(tmp_path / "storage"))
    converter = _REAL_GET_CONVERTER(svc)
    assert converter.format_to_options[InputFormat.PDF].pipeline_options.artifacts_path is None


def test_models_dir_setting(monkeypatch):
    import importlib

    monkeypatch.setenv("ECHO_MODELS_DIR", "/somewhere/models")
    try:
        assert importlib.reload(config).MODELS_DIR == "/somewhere/models"
    finally:
        monkeypatch.delenv("ECHO_MODELS_DIR")
        importlib.reload(config)
    assert config.MODELS_DIR == os.path.join(config.BASE_DIR, "models")
    assert docling_service.config is config


def test_models_complete(tmp_path):
    from app.services.docling_service import models_complete

    assert not models_complete(tmp_path)
    _fill(tmp_path)
    assert models_complete(tmp_path)
    for f in (tmp_path / MODEL_FOLDERS[-1]).iterdir():
        f.unlink()
    assert not models_complete(tmp_path)
