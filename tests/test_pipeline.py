import hashlib
import json

import httpx
import pytest
from openai import OpenAI

from src import pipeline
from src.classification import ClassificationResult
from src.models import Prediction
from src.prompts import PROMPTS


def make_email(email_id, body=None):
    return {
        "id": email_id,
        "subject": "Update",
        "from": "supplier@hotel.example",
        "to": "supply@agency.example",
        "cc": "",
        "date": "Fri, 01 May 2026 10:00:00 +0000",
        "body": body or f"Request {email_id}",
        "attachments": [],
    }


CALL = {
    "model": "test-model",
    "latency_seconds": 0.5,
    "input_tokens": 100,
    "cached_input_tokens": 0,
    "output_tokens": 20,
    "reasoning_tokens": 5,
}


class StubClassifier:
    def __init__(self, failing=()):
        self.failing = set(failing)
        self.called_ids = []

    def __call__(self, email):
        self.called_ids.append(email["id"])
        if email["id"] in self.failing:
            return ClassificationResult(
                None, "APITimeoutError", CALL | {"input_tokens": None, "output_tokens": None}
            )
        prediction = Prediction(id=email["id"], disposition="tasks", categories=["contracts"])
        return ClassificationResult(prediction, None, CALL)


def dispositions(result):
    return [(item["id"], item["disposition"]) for item in result.predictions]


def test_predictions_follow_input_order_and_cover_every_email():
    classifier = StubClassifier()

    result = pipeline.run([make_email("z"), make_email("a"), make_email("m")], classifier)

    assert dispositions(result) == [("z", "tasks"), ("a", "tasks"), ("m", "tasks")]
    assert result.failures == []


def test_duplicate_bypasses_the_model():
    classifier = StubClassifier()
    emails = [make_email("a", "Same"), make_email("b"), make_email("c", "Same")]

    result = pipeline.run(emails, classifier)

    assert classifier.called_ids == ["a", "b"]
    assert result.predictions[2] == {"id": "c", "disposition": "duplicate", "categories": []}
    assert result.duplicates == {"c": "a"}


def test_failure_is_recorded_without_a_prediction_and_processing_continues():
    result = pipeline.run([make_email("a"), make_email("b")], StubClassifier(failing=["a"]))

    assert dispositions(result) == [("b", "tasks")]
    assert result.failures == [{"id": "a", "error": "APITimeoutError", "duplicate_ids": []}]


def test_duplicates_of_a_failed_original_remain_traceable():
    classifier = StubClassifier(failing=["a"])
    emails = [make_email("a", "Same"), make_email("b", "Same"), make_email("c", "Same")]

    result = pipeline.run(emails, classifier)

    assert classifier.called_ids == ["a"]
    assert dispositions(result) == [("b", "duplicate"), ("c", "duplicate")]
    assert result.failures == [
        {"id": "a", "error": "APITimeoutError", "duplicate_ids": ["b", "c"]}
    ]


def test_selected_emails_are_checked_against_all_preceding_arrivals():
    classifier = StubClassifier()
    emails = [make_email("a", "Same"), make_email("b", "Same"), make_email("c")]

    result = pipeline.run(emails, classifier, selected_ids={"b", "c"})

    assert classifier.called_ids == ["c"]
    assert dispositions(result) == [("b", "duplicate"), ("c", "tasks")]
    assert result.duplicates == {"b": "a"}


def test_calls_are_recorded_by_email_id():
    result = pipeline.run([make_email("a"), make_email("b")], StubClassifier())

    assert result.calls == [{"id": "a", **CALL}, {"id": "b", **CALL}]


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """Run the command with a fake transport and return its output directory."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret")
    requests = []

    def handle(request):
        requests.append(request)
        body = json.loads(json.loads(request.content)["input"])["body"]
        if "FAIL" in body:
            return httpx.Response(400, json={"error": {"message": "sk-test-secret"}})
        text = json.dumps({"disposition": "no_action", "categories": []})
        return httpx.Response(
            200,
            json={
                "id": "r",
                "object": "response",
                "created_at": 0,
                "status": "completed",
                "model": "test-model",
                "output": [
                    {
                        "id": "m",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [{"type": "output_text", "text": text, "annotations": []}],
                    }
                ],
                "usage": {
                    "input_tokens": 100,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 20,
                    "output_tokens_details": {"reasoning_tokens": 5},
                    "total_tokens": 120,
                },
            },
        )

    client = OpenAI(http_client=httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(pipeline, "create_client", lambda: client)
    emails_path, manifest_path = tmp_path / "emails.json", tmp_path / "manifest.json"
    output_dir = tmp_path / "new" / "run"

    def run(emails, *arguments, development_ids=()):
        text = emails if isinstance(emails, str) else json.dumps(emails)
        emails_path.write_text(text, encoding="utf-8")
        manifest_path.write_text(
            json.dumps({"development_ids": list(development_ids), "evaluation_ids": []}),
            encoding="utf-8",
        )
        pipeline.main(
            [
                "--emails", str(emails_path),
                "--manifest", str(manifest_path),
                "--output-dir", str(output_dir),
                *arguments,
            ]
        )

    run.requests = requests
    run.output_dir = output_dir
    return run


def read_output(cli, name):
    return json.loads((cli.output_dir / name).read_text(encoding="utf-8"))


def test_full_command_writes_separate_sanitised_outputs(cli, capsys):
    cli([make_email("a"), make_email("b", "FAIL"), make_email("c", "FAIL")], "--mode", "full")

    metadata = read_output(cli, "metadata.json")
    assert read_output(cli, "predictions.json") == [
        {"id": "a", "disposition": "no_action", "categories": []},
        {"id": "c", "disposition": "duplicate", "categories": []},
    ]
    assert read_output(cli, "failures.json") == [
        {"id": "b", "error": "BadRequestError (status 400)", "duplicate_ids": ["c"]}
    ]
    assert metadata["mode"] == "full"
    assert metadata["model"] == "gpt-5.4-mini"
    assert metadata["reasoning_effort"] == "low"
    assert len(metadata["prompt_sha256"]) == 64
    assert metadata["counts"] == {
        "arrivals": 3,
        "selected": 3,
        "predictions": 2,
        "duplicates": 1,
        "model_calls": 2,
        "failures": 1,
    }
    assert metadata["token_totals"] == {
        "input_tokens": 100,
        "cached_input_tokens": 0,
        "output_tokens": 20,
        "reasoning_tokens": 5,
    }
    written = "".join(path.read_text(encoding="utf-8") for path in cli.output_dir.iterdir())
    assert "sk-test-secret" not in written + capsys.readouterr().out


def test_development_mode_is_the_default_and_limits_model_calls(cli):
    emails = [make_email("a", "Same"), make_email("b", "Same"), make_email("c"), make_email("d")]

    cli(emails, development_ids=["b", "c"])

    assert [item["id"] for item in read_output(cli, "predictions.json")] == ["b", "c"]
    assert len(cli.requests) == 1


@pytest.mark.parametrize(
    ("emails", "development_ids", "message"),
    [
        pytest.param("{not json", ["a"], "not valid JSON", id="invalid-json"),
        pytest.param({"a": 1}, ["a"], "must contain a JSON array", id="not-an-array"),
        pytest.param([{"subject": "No id"}], ["a"], "position 0", id="missing-id"),
        pytest.param([{"id": "a"}], ["a"], "position 0", id="missing-fields"),
        pytest.param([make_email("a"), make_email("a")], ["a"], "Duplicate email IDs: a", id="repeated-id"),
        pytest.param([make_email("a")], ["x"], "Development IDs not in emails: x", id="unknown-development-id"),
    ],
)
def test_malformed_input_stops_before_any_model_call(cli, emails, development_ids, message):
    with pytest.raises(SystemExit, match=message):
        cli(emails, development_ids=development_ids)

    assert cli.requests == []
    assert not cli.output_dir.exists()


def test_missing_api_key_is_reported_clearly(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    emails_path = tmp_path / "emails.json"
    emails_path.write_text(json.dumps([make_email("a")]), encoding="utf-8")

    with pytest.raises(SystemExit, match="OPENAI_API_KEY"):
        pipeline.main(
            ["--mode", "full", "--emails", str(emails_path), "--output-dir", str(tmp_path / "out")]
        )


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        pytest.param({"development_ids": ["a"], "evaluation_ids": ["a"]}, "both partitions: a", id="overlap"),
        pytest.param({"development_ids": ["a", "a"], "evaluation_ids": []}, "Duplicate development IDs: a", id="repeated"),
    ],
)
def test_invalid_manifest_stops_before_any_model_call(tmp_path, cli, manifest, message):
    emails_path, manifest_path = tmp_path / "emails.json", tmp_path / "bad-manifest.json"
    emails_path.write_text(json.dumps([make_email("a")]), encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(SystemExit, match=message):
        pipeline.main(
            [
                "--emails", str(emails_path),
                "--manifest", str(manifest_path),
                "--output-dir", str(cli.output_dir),
            ]
        )

    assert cli.requests == []
    assert not cli.output_dir.exists()


def test_completed_run_is_marked_and_cannot_be_replaced(cli):
    cli([make_email("a")], "--mode", "full")
    original = {path.name: path.read_bytes() for path in cli.output_dir.iterdir()}

    with pytest.raises(SystemExit, match="already contains results"):
        cli([make_email("b")], "--mode", "full")

    assert read_output(cli, "metadata.json")["status"] == "completed"
    assert {path.name: path.read_bytes() for path in cli.output_dir.iterdir()} == original
    assert len(cli.requests) == 1


def test_interrupted_run_preserves_completed_work(cli, monkeypatch):
    classifier = StubClassifier(failing=["b"])

    def interrupt_on_d(client, email, *settings):
        if email["id"] == "d":
            raise KeyboardInterrupt
        return classifier(email)

    monkeypatch.setattr(pipeline, "classify", interrupt_on_d)
    emails = [make_email("a", "Same"), make_email("b"), make_email("c", "Same"), make_email("d")]

    with pytest.raises(SystemExit, match="Run interrupted"):
        cli(emails, "--mode", "full")

    metadata = read_output(cli, "metadata.json")
    assert [item["id"] for item in read_output(cli, "predictions.json")] == ["a", "c"]
    assert [item["id"] for item in read_output(cli, "failures.json")] == ["b"]
    assert [call["id"] for call in metadata["calls"]] == ["a", "b"]
    assert metadata["duplicates"] == {"c": "a"}
    assert metadata["status"] == "incomplete"
    with pytest.raises(SystemExit, match="already contains results"):
        cli(emails, "--mode", "full")


def test_results_are_saved_before_the_next_model_call(cli, monkeypatch):
    classifier = StubClassifier()
    saved_counts = []

    def record_saved_state(client, email, *settings):
        saved_counts.append(
            (
                len(read_output(cli, "predictions.json")),
                len(read_output(cli, "metadata.json")["calls"]),
                len(read_output(cli, "failures.json")),
            )
        )
        return classifier(email)

    monkeypatch.setattr(pipeline, "classify", record_saved_state)

    cli([make_email("a"), make_email("b"), make_email("c")], "--mode", "full")

    assert saved_counts == [(0, 0, 0), (1, 1, 0), (2, 2, 0)]


def test_unavailable_token_counts_are_distinguished_from_zero(cli, monkeypatch):
    calls = {
        "a": CALL | {"cached_input_tokens": 0, "reasoning_tokens": None},
        "b": CALL | {"cached_input_tokens": None, "reasoning_tokens": None},
    }

    def classify_with_partial_usage(client, email, *settings):
        prediction = Prediction(id=email["id"], disposition="no_action", categories=[])
        return ClassificationResult(prediction, None, calls[email["id"]])

    monkeypatch.setattr(pipeline, "classify", classify_with_partial_usage)

    cli([make_email("a"), make_email("b")], "--mode", "full")

    metadata = read_output(cli, "metadata.json")
    assert metadata["token_totals"] == {
        "input_tokens": 200,
        "cached_input_tokens": 0,
        "output_tokens": 40,
        "reasoning_tokens": None,
    }
    assert metadata["calls_without_token_count"] == {
        "input_tokens": 0,
        "cached_input_tokens": 1,
        "output_tokens": 0,
        "reasoning_tokens": 2,
    }


@pytest.mark.parametrize(
    ("arguments", "variant"),
    [
        pytest.param([], "baseline", id="default"),
        pytest.param(["--prompt", "baseline"], "baseline", id="baseline"),
        pytest.param(["--prompt", "uncertainty_check"], "uncertainty_check", id="uncertainty-check"),
    ],
)
def test_prompt_variant_is_sent_and_recorded(cli, arguments, variant):
    cli([make_email("a")], "--mode", "full", *arguments)

    instructions = json.loads(cli.requests[0].content)["instructions"]
    metadata = read_output(cli, "metadata.json")
    assert instructions == PROMPTS[variant]
    assert metadata["prompt_variant"] == variant
    assert metadata["prompt_sha256"] == hashlib.sha256(instructions.encode("utf-8")).hexdigest()


def test_unknown_prompt_variant_is_rejected_before_any_model_call(cli, capsys):
    with pytest.raises(SystemExit):
        cli([make_email("a")], "--mode", "full", "--prompt", "unknown")

    assert "invalid choice: 'unknown'" in capsys.readouterr().err
    assert cli.requests == []
    assert not cli.output_dir.exists()
