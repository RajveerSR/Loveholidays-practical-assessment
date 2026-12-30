import json
import os
import subprocess
import sys

import pytest

from src import evaluation


def record(email_id, disposition, *categories, **extra):
    return {"id": email_id, "disposition": disposition, "categories": list(categories), **extra}


INPUTS = [{"id": email_id} for email_id in ("a", "b", "c", "d")]
MANIFEST = {"development_ids": ["a", "b"], "evaluation_ids": ["c", "d"]}
LABELS = [
    record("a", "tasks", "contracts"),
    record("b", "human_review", "contracts", rationale="SECRET"),
    record("c", "no_action"),
    record("d", "duplicate"),
]
PREDICTIONS = [
    record("a", "tasks", "contracts"),
    record("b", "no_action"),
    record("c", "no_action"),
    record("d", "duplicate"),
]


@pytest.fixture
def files(tmp_path):
    contents = {
        "predictions": PREDICTIONS,
        "labels": LABELS,
        "emails": INPUTS,
        "manifest": MANIFEST,
    }
    paths = {name: tmp_path / f"{name}.json" for name in contents}
    for name, value in contents.items():
        write(paths[name], value)
    paths["report"] = tmp_path / "new" / "folder" / "report.json"
    return paths


def write(path, value):
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def arguments(files, *extra):
    return [part for name, path in files.items() for part in (f"--{name}", str(path))] + list(extra)


def run(files, *extra):
    evaluation.main(arguments(files, *extra))
    return json.loads(files["report"].read_text(encoding="utf-8"))


def test_development_is_the_default_mode(files, capsys):
    report = run(files)

    output = capsys.readouterr().out
    assert report["mode"] == "development"
    assert report["metrics"]["routing_accuracy"] == {
        "count": 1,
        "denominator": 2,
        "percentage": 50.0,
    }
    assert "Routing accuracy" in output
    assert "1/2" in output
    assert "50.0%" in output
    assert "SECRET" not in output + json.dumps(report)


def test_held_out_mode_scores_the_evaluation_partition(files):
    report = run(files, "--mode", "held-out")

    assert report["mode"] == "held-out"
    assert report["metrics"]["routing_accuracy"]["count"] == 2
    assert report["metrics"]["routing_accuracy"]["denominator"] == 2


def test_missing_predictions_in_the_scored_partition_are_distinguished(files):
    write(files["predictions"], [record("a", "tasks", "contracts")])

    report = run(files)

    assert report["integrity"]["missing"] == ["b", "c", "d"]
    assert report["missing_in_scored_partition"] == ["b"]


def test_processing_failures_are_reported_and_still_count_as_missing(files, tmp_path, capsys):
    failures = [{"id": "b", "error": "APITimeoutError", "duplicate_ids": ["d"]}]
    write(tmp_path / "failures.json", failures)
    write(files["predictions"], [item for item in PREDICTIONS if item["id"] != "b"])

    report = run(files, "--failures", str(tmp_path / "failures.json"))

    assert report["processing_failures"] == failures
    assert report["integrity"]["missing"] == ["b"]
    assert report["metrics"]["routing_accuracy"]["denominator"] == 2
    assert "b: APITimeoutError" in capsys.readouterr().out


def test_absent_failure_file_is_not_reported_as_zero_failures(files, capsys):
    report = run(files)

    assert report["processing_failures"] is None
    assert "Processing failures: not supplied" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        pytest.param("predictions", "[{", "not valid JSON", id="predictions-invalid-json"),
        pytest.param("predictions", {"id": "a"}, "must contain a JSON array", id="predictions-not-array"),
        pytest.param("emails", {"id": "a"}, "must contain a JSON array", id="emails-not-array"),
        pytest.param("labels", [record("a", "SECRET")], "Invalid reference label: a", id="unknown-disposition"),
        pytest.param("labels", [record("a", "tasks")], "Invalid reference label: a", id="task-without-categories"),
        pytest.param("labels", [{"disposition": "SECRET"}], "position 0", id="label-without-id"),
        pytest.param("labels", LABELS[:1], "Held-out IDs without reference labels: b", id="label-missing"),
        pytest.param("manifest", [], "development_ids", id="manifest-not-object"),
        pytest.param("manifest", {"development_ids": "ab"}, "development_ids", id="manifest-ids-not-array"),
        pytest.param("manifest", MANIFEST | {"evaluation_ids": ["b"]}, "both partitions: b", id="partitions-overlap"),
    ],
)
def test_malformed_files_are_rejected_without_exposing_labels(files, name, content, message):
    write(files[name], content)

    with pytest.raises(SystemExit, match=message) as error:
        run(files)

    assert "SECRET" not in str(error.value)
    assert not files["report"].exists()


@pytest.mark.parametrize(
    ("failures", "message"),
    [
        pytest.param([{"id": "x", "error": "Timeout"}], "Failure IDs not in input IDs: x", id="unknown-id"),
        pytest.param([{"id": "a", "error": "Timeout"}], "both a prediction and a failure: a", id="also-predicted"),
        pytest.param([{"id": "a"}], "position 0", id="missing-error"),
    ],
)
def test_inconsistent_failure_file_is_rejected(files, tmp_path, failures, message):
    write(tmp_path / "failures.json", failures)

    with pytest.raises(SystemExit, match=message):
        run(files, "--failures", str(tmp_path / "failures.json"))


def test_missing_file_is_reported(files):
    files["predictions"].unlink()

    with pytest.raises(SystemExit, match="Evaluation not completed"):
        run(files)


def test_command_runs_without_credentials_or_the_openai_package(files):
    environment = {key: value for key, value in os.environ.items() if key != "OPENAI_API_KEY"}
    script = (
        "import sys; sys.modules['openai'] = None\n"
        "from src.evaluation import main\n"
        "main(sys.argv[1:])"
    )

    result = subprocess.run(
        [sys.executable, "-c", script, *arguments(files)],
        env=environment,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert files["report"].exists()
