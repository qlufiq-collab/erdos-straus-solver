import sys
import json
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure repo root is importable from tests dir
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import deepseek_verifier


def test_verify_solution_valid():
    # 4/24 = 1/8 + 1/8 + 1/12 -> check: 4*8*8*12 = 24*(8*12 + 8*12 + 8*8)
    # 4*768 = 3072; 24*(96+96+64) = 24*256 = 6144 ... let's use known triple
    # n=24: Identity 1 (mod4=0): k=6, triple=(18,18,18)
    # 1/18+1/18+1/18 = 3/18 = 1/6 = 4/24 ✓
    assert deepseek_verifier.verify_solution(24, 18, 18, 18) is True


def test_verify_solution_invalid():
    # 1/1 + 1/1 + 1/1 = 3 != 4/24 = 1/6
    assert deepseek_verifier.verify_solution(24, 1, 1, 1) is False


def test_verify_solution_zero_guard():
    assert deepseek_verifier.verify_solution(0, 1, 1, 1) is False
    assert deepseek_verifier.verify_solution(4, 0, 1, 1) is False


def test_get_deepseek_key_from_env():
    with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "sk-test-key-123"}):
        key = deepseek_verifier.get_deepseek_key()
        assert key == "sk-test-key-123"


def test_get_deepseek_key_returns_none_when_missing():
    with patch.dict("os.environ", {}, clear=True):
        # Also ensure the .env file doesn't exist in test env
        with patch.object(deepseek_verifier, "HERMES_ENV", Path("/nonexistent/.env")):
            key = deepseek_verifier.get_deepseek_key()
            assert key is None


def test_verify_top_n_no_api_key(capsys):
    """verify_top_n gracefully skips when no API key is available."""
    solutions = [{"n": 24, "triple": [18, 18, 18]}]
    with patch.dict("os.environ", {}, clear=True):
        with patch.object(deepseek_verifier, "HERMES_ENV", Path("/nonexistent/.env")):
            result = deepseek_verifier.verify_top_n(solutions, "/tmp/test.jsonl")
    assert result == []
    captured = capsys.readouterr()
    assert "No API key" in captured.out


def test_verify_top_n_appends_to_jsonl():
    """verify_top_n appends verification records to the JSONL file."""
    solutions = [
        {"n": 24, "triple": [18, 18, 18]},
        {"n": 48, "triple": [36, 36, 36]},
    ]

    with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
        jsonl_path = f.name

    mock_response = "Verified: 4/24 = 1/18 + 1/18 + 1/18 is correct."

    with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "sk-test"}):
        with patch.object(deepseek_verifier, "ask_deepseek", return_value=mock_response):
            with patch.object(deepseek_verifier, "RATE_LIMIT_DELAY", 0):
                result = deepseek_verifier.verify_top_n(solutions, jsonl_path)

    assert len(result) == 2
    assert result[0]["n"] == 24
    assert result[0]["math_verified"] is True
    assert result[0]["type"] == "deepseek_verification"
    assert "deepseek_response" in result[0]
    assert "verification_timestamp" in result[0]

    # Verify records were actually written to the file
    with open(jsonl_path) as f:
        lines = f.read().strip().split("\n")
    assert len(lines) == 2
    record = json.loads(lines[0])
    assert record["n"] == 24
    assert record["type"] == "deepseek_verification"

    Path(jsonl_path).unlink()


def test_verify_top_n_respects_top_n_limit():
    """verify_top_n only processes the last top_n solutions."""
    solutions = [{"n": i * 24, "triple": [i * 18, i * 18, i * 18]} for i in range(1, 20)]

    with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
        jsonl_path = f.name

    with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "sk-test"}):
        with patch.object(deepseek_verifier, "ask_deepseek", return_value="OK"):
            with patch.object(deepseek_verifier, "RATE_LIMIT_DELAY", 0):
                result = deepseek_verifier.verify_top_n(solutions, jsonl_path, top_n=3)

    # Should only verify the last 3
    assert len(result) == 3
    assert result[0]["n"] == 17 * 24  # solutions[-3]
    assert result[1]["n"] == 18 * 24  # solutions[-2]
    assert result[2]["n"] == 19 * 24  # solutions[-1]

    Path(jsonl_path).unlink()


def test_verify_top_n_empty_solutions():
    """verify_top_n handles empty solution list gracefully."""
    with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "sk-test"}):
        result = deepseek_verifier.verify_top_n([], "/tmp/test.jsonl")
    assert result == []


def test_rate_limit_delay_constant():
    """RATE_LIMIT_DELAY is set to a positive value for free-tier compliance."""
    assert deepseek_verifier.RATE_LIMIT_DELAY > 0


def test_sieve_imports_verifier():
    """sieve_l40s_hot_corridor imports verify_top_n from deepseek_verifier."""
    import sieve_l40s_hot_corridor
    assert hasattr(sieve_l40s_hot_corridor, "verify_top_n")
    assert sieve_l40s_hot_corridor.verify_top_n is deepseek_verifier.verify_top_n
