import json
from pathlib import Path

import pytest

from src import files

KNOWN_IDS = ["a", "b", "c"]


def write_manifest(tmp_path, development_ids, evaluation_ids):
    path = tmp_path / "manifest.json"
    manifest = {"development_ids": development_ids, "evaluation_ids": evaluation_ids}
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("name", "expected"), [("development_ids", ["a", "b"]), ("evaluation_ids", ["c"])]
)
def test_valid_partition_is_returned(tmp_path, name, expected):
    path = write_manifest(tmp_path, ["a", "b"], ["c"])

    assert files.read_partition(path, name, KNOWN_IDS) == expected


@pytest.mark.parametrize(
    ("development_ids", "evaluation_ids", "message"),
    [
        pytest.param(["a", "b"], ["b"], "IDs in both partitions: b", id="overlap"),
        pytest.param(["a", "a"], ["b"], "Duplicate development IDs: a", id="repeated-development"),
        pytest.param(["a"], ["b", "b"], "Duplicate evaluation IDs: b", id="repeated-evaluation"),
        pytest.param(["a", "x"], ["b"], "Development IDs not in emails: x", id="unknown-development"),
        pytest.param(["a"], ["x"], "Evaluation IDs not in emails: x", id="unknown-evaluation"),
        pytest.param([], ["b"], "development_ids must not be empty", id="empty-required"),
        pytest.param(["a", " "], ["b"], "array of IDs in development_ids", id="blank-id"),
        pytest.param([["a"]], ["b"], "array of IDs in development_ids", id="non-string-id"),
        pytest.param(["a"], None, "array of IDs in evaluation_ids", id="missing-partition"),
    ],
)
def test_invalid_manifest_is_rejected(tmp_path, development_ids, evaluation_ids, message):
    path = write_manifest(tmp_path, development_ids, evaluation_ids)

    with pytest.raises(ValueError, match=message):
        files.read_partition(path, "development_ids", KNOWN_IDS)


def test_interrupted_write_leaves_the_previous_file_intact(tmp_path, monkeypatch):
    path = tmp_path / "output.json"
    files.write_json(path, ["complete"])

    def write_partially(self, text, **options):
        with self.open("w") as file:
            file.write(text[:3])
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "write_text", write_partially)
    with pytest.raises(KeyboardInterrupt):
        files.write_json(path, ["replacement"])

    assert json.loads(path.read_text(encoding="utf-8")) == ["complete"]
