"""Tests for kaggle_push.py — kernel push via Python API."""
import sys
import json
import types
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
import kaggle_push


def test_load_metadata_valid(tmp_path, monkeypatch):
    """load_metadata returns parsed dict when kernel-metadata.json is valid."""
    meta = {
        "id": "user/kernel-name",
        "title": "Test Kernel",
        "code_file": "notebook.ipynb",
        "language": "python",
        "kernel_type": "notebook",
    }
    meta_file = tmp_path / "kernel-metadata.json"
    meta_file.write_text(json.dumps(meta))
    # Create the code file
    (tmp_path / "notebook.ipynb").write_text("{}")

    monkeypatch.setattr(kaggle_push, "METADATA_PATH", meta_file)
    monkeypatch.setattr(kaggle_push, "BASE", tmp_path)

    result = kaggle_push.load_metadata()
    assert result["id"] == "user/kernel-name"
    assert result["title"] == "Test Kernel"


def test_load_metadata_missing_fields(tmp_path, monkeypatch):
    """load_metadata raises ValueError when required fields are missing."""
    meta = {"id": "user/kernel-name"}  # missing title, code_file, etc.
    meta_file = tmp_path / "kernel-metadata.json"
    meta_file.write_text(json.dumps(meta))

    monkeypatch.setattr(kaggle_push, "METADATA_PATH", meta_file)
    monkeypatch.setattr(kaggle_push, "BASE", tmp_path)

    with pytest.raises(ValueError, match="missing required fields"):
        kaggle_push.load_metadata()


def test_load_metadata_file_not_found(tmp_path, monkeypatch):
    """load_metadata raises FileNotFoundError when metadata file is absent."""
    monkeypatch.setattr(kaggle_push, "METADATA_PATH", tmp_path / "nonexistent.json")

    with pytest.raises(FileNotFoundError):
        kaggle_push.load_metadata()


def test_load_metadata_code_file_missing(tmp_path, monkeypatch):
    """load_metadata raises FileNotFoundError when code_file doesn't exist."""
    meta = {
        "id": "user/kernel-name",
        "title": "Test",
        "code_file": "missing.ipynb",
        "language": "python",
        "kernel_type": "notebook",
    }
    meta_file = tmp_path / "kernel-metadata.json"
    meta_file.write_text(json.dumps(meta))

    monkeypatch.setattr(kaggle_push, "METADATA_PATH", meta_file)
    monkeypatch.setattr(kaggle_push, "BASE", tmp_path)

    with pytest.raises(FileNotFoundError, match="Code file not found"):
        kaggle_push.load_metadata()


def test_push_kernel_success(monkeypatch):
    """push_kernel returns ref on successful API push."""
    mock_api = MagicMock()
    mock_result = MagicMock()
    mock_result.ref = "user/kernel-name"
    mock_result.error = None
    mock_api.kernels_push.return_value = mock_result

    monkeypatch.setattr(kaggle_push, "BASE", Path("/tmp"))

    meta = {"id": "user/kernel-name", "code_file": "nb.ipynb", "enable_gpu": True}
    ref = kaggle_push.push_kernel(mock_api, meta)

    assert ref == "user/kernel-name"
    mock_api.kernels_push.assert_called_once_with("/tmp")


def test_push_kernel_api_error(monkeypatch):
    """push_kernel raises RuntimeError on API error response."""
    mock_api = MagicMock()
    mock_result = MagicMock()
    mock_result.ref = None
    mock_result.error = "Invalid kernel metadata"
    mock_api.kernels_push.return_value = mock_result

    monkeypatch.setattr(kaggle_push, "BASE", Path("/tmp"))

    meta = {"id": "user/kernel-name", "code_file": "nb.ipynb", "enable_gpu": False}
    with pytest.raises(RuntimeError, match="Invalid kernel metadata"):
        kaggle_push.push_kernel(mock_api, meta)


def test_poll_kernel_status_complete(monkeypatch):
    """poll_kernel_status returns 'complete' when kernel finishes."""
    mock_api = MagicMock()
    # Simulate: queued -> running -> complete
    responses = [
        MagicMock(status="queued"),
        MagicMock(status="running"),
        MagicMock(status="complete"),
    ]
    mock_api.kernels_status.side_effect = responses

    monkeypatch.setattr(kaggle_push.time, "sleep", lambda x: None)

    status = kaggle_push.poll_kernel_status(mock_api, "user/kernel", timeout=120)
    assert status == "complete"


def test_poll_kernel_status_timeout(monkeypatch):
    """poll_kernel_status returns last status on timeout."""
    mock_api = MagicMock()
    mock_api.kernels_status.return_value = MagicMock(status="running")

    # Make time.time() advance past timeout immediately
    call_count = [0]
    start_time = 1000.0

    def fake_time():
        call_count[0] += 1
        # First call is start, subsequent calls exceed timeout
        return start_time + (call_count[0] * 100)

    monkeypatch.setattr(kaggle_push.time, "time", fake_time)
    monkeypatch.setattr(kaggle_push.time, "sleep", lambda x: None)

    status = kaggle_push.poll_kernel_status(mock_api, "user/kernel", timeout=60)
    assert status in ("running", "timeout")
