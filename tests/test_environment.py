"""Credentials here are dummies in temporary files. The real .env file is never read."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src import pipeline
from src.classification import ClassificationResult
from src.models import Prediction

# Captured at import, before the shared fixture replaces it. Only the path is checked.
CONFIGURED_ENV_FILE = getattr(pipeline, "ENV_FILE", None)
PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def run_with_env_file(tmp_path, monkeypatch):
    """Run the pipeline with a temporary .env file and return the key the client would use."""
    # Setting before deleting makes monkeypatch remove any value loaded by the test.
    monkeypatch.setenv("OPENAI_API_KEY", "placeholder")
    monkeypatch.delenv("OPENAI_API_KEY")
    keys = []
    call = dict.fromkeys(("model", "latency_seconds", *pipeline.TOKEN_FIELDS))

    def classify(client, email, *settings):
        prediction = Prediction(id=email["id"], disposition="no_action", categories=[])
        return ClassificationResult(prediction, None, call)

    monkeypatch.setattr(pipeline, "create_client", lambda: keys.append(os.getenv("OPENAI_API_KEY")))
    monkeypatch.setattr(pipeline, "classify", classify)
    email = dict.fromkeys(("subject", "from", "to", "cc", "date", "body"), "") | {
        "id": "a",
        "attachments": [],
    }
    emails_path = tmp_path / "emails.json"
    emails_path.write_text(json.dumps([email]), encoding="utf-8")
    output_dir = tmp_path / "outputs"

    def run(content, encoding="utf-8"):
        env_file = tmp_path / "test.env"
        if content is not None:
            env_file.write_text(content, encoding=encoding)
        monkeypatch.setattr(pipeline, "ENV_FILE", env_file)
        pipeline.main(
            ["--mode", "full", "--emails", str(emails_path), "--output-dir", str(output_dir)]
        )
        return keys

    run.keys = keys
    run.output_dir = output_dir
    return run


def test_env_file_is_in_the_project_root():
    assert CONFIGURED_ENV_FILE == PROJECT_ROOT / ".env"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"], ids=["plain", "byte-order-mark"])
def test_key_is_loaded_from_the_env_file(run_with_env_file, encoding):
    assert run_with_env_file("OPENAI_API_KEY=dummy-from-file\n", encoding) == ["dummy-from-file"]


def test_existing_environment_variable_takes_precedence(run_with_env_file, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-from-environment")

    assert run_with_env_file("OPENAI_API_KEY=dummy-from-file\n") == ["dummy-from-environment"]


@pytest.mark.parametrize(
    "content",
    [None, "", "OPENAI_API_KEY=\n", 'OPENAI_API_KEY="  "\n'],
    ids=["no-file", "empty-file", "empty-key", "blank-key"],
)
def test_missing_or_blank_key_stops_before_the_run(run_with_env_file, content):
    with pytest.raises(SystemExit, match="OPENAI_API_KEY"):
        run_with_env_file(content)

    assert run_with_env_file.keys == []
    assert not run_with_env_file.output_dir.exists()


def test_loaded_key_is_not_written_or_printed(run_with_env_file, capsys):
    run_with_env_file("OPENAI_API_KEY=dummy-from-file\n")

    captured = capsys.readouterr()
    written = "".join(
        path.read_text(encoding="utf-8") for path in run_with_env_file.output_dir.iterdir()
    )
    assert "dummy-from-file" not in written + captured.out + captured.err


def test_evaluation_does_not_load_credentials_support():
    script = "import sys, src.evaluation; sys.exit(bool({'dotenv', 'openai'} & set(sys.modules)))"

    assert subprocess.run([sys.executable, "-c", script], cwd=PROJECT_ROOT).returncode == 0
