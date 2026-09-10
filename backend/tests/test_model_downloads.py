from pathlib import Path
from types import SimpleNamespace

from app.api.models import (
    _get_model_dir,
    _list_downloadable_model_files,
    _resolve_downloadable_model_file,
)
from app.config import settings


def test_merged_and_adapter_artifacts_are_downloadable(tmp_path):
    (tmp_path / "model.safetensors").write_bytes(b"weights")
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "adapter").mkdir()
    (tmp_path / "adapter" / "adapter_model.safetensors").write_bytes(b"adapter")
    (tmp_path / "stdout.log").write_text("private log")

    files = _list_downloadable_model_files(str(tmp_path))

    assert [item["name"] for item in files] == [
        "adapter/adapter_model.safetensors",
        "config.json",
        "model.safetensors",
    ]
    assert _resolve_downloadable_model_file(
        str(tmp_path), "adapter/adapter_model.safetensors"
    ) == tmp_path / "adapter" / "adapter_model.safetensors"
    assert _resolve_downloadable_model_file(str(tmp_path), "stdout.log") is None
    assert _resolve_downloadable_model_file(str(tmp_path), "../config.json") is None


def test_model_dir_resolves_relative_models_dir_path(tmp_path, monkeypatch):
    model_dir = tmp_path / "nested" / "model"
    model_dir.mkdir(parents=True)
    monkeypatch.setattr(settings, "MODELS_DIR", str(tmp_path))
    model = SimpleNamespace(path="nested/model", task_id=None)

    assert _get_model_dir(model) == str(model_dir.resolve())
