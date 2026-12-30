import json

import pytest

from src import split


def make_email(email_id, body=None):
    return {
        "id": email_id,
        "from": "supplier@hotel.example",
        "body": body or f"Request {email_id}",
        "attachments": [],
    }


def make_config(reserved=(), groups=(), seed=7):
    return {
        "seed": seed,
        "reserved_development_ids": list(reserved),
        "groups": [{"reason": "Related requests", "ids": list(ids)} for ids in groups],
    }


def create(email_ids, label_ids=None, config=None, emails=None):
    return split.create_split(
        emails=emails or [make_email(email_id) for email_id in email_ids],
        label_ids=email_ids if label_ids is None else label_ids,
        config=config or make_config(),
    )


def numbered_ids(count):
    return [f"e{number}" for number in range(count)]


def partition_of(manifest, email_id):
    return "development" if email_id in manifest["development_ids"] else "evaluation"


def test_same_seed_produces_the_same_split():
    ids = numbered_ids(20)

    assert create(ids) == create(ids)


def test_label_order_does_not_affect_the_split():
    ids = numbered_ids(20)

    assert create(ids) == create(ids, label_ids=ids[::-1])


def test_different_seeds_can_produce_different_splits():
    ids = numbered_ids(20)
    development_sets = {
        tuple(create(ids, config=make_config(seed=seed))["development_ids"]) for seed in range(5)
    }

    assert len(development_sets) > 1


def test_every_labelled_id_appears_in_exactly_one_partition():
    ids = numbered_ids(40)

    manifest = create(ids, config=make_config(groups=[["e1", "e2", "e3"]]))

    assert sorted(manifest["development_ids"] + manifest["evaluation_ids"]) == sorted(ids)
    assert not set(manifest["development_ids"]) & set(manifest["evaluation_ids"])
    assert manifest["counts"] == {"development": 20, "evaluation": 20}


@pytest.mark.parametrize("seed", range(5))
def test_related_groups_stay_together(seed):
    manifest = create(numbered_ids(10), config=make_config(groups=[["e1", "e5", "e9"]], seed=seed))

    assert len({partition_of(manifest, email_id) for email_id in ("e1", "e5", "e9")}) == 1


@pytest.mark.parametrize("seed", range(5))
def test_exact_duplicates_stay_together_without_being_configured(seed):
    emails = [make_email("a", "Same"), make_email("b"), make_email("c"), make_email("d", "Same")]

    manifest = create(["a", "b", "c", "d"], emails=emails, config=make_config(seed=seed))

    assert partition_of(manifest, "a") == partition_of(manifest, "d")


def test_duplicates_extend_reviewed_groups_through_unlabelled_records():
    # "a" and "d" are related only through "b", which has no label.
    emails = [make_email("a"), make_email("b", "Same"), make_email("c"), make_email("d", "Same")]

    manifest = create(
        ["a", "b", "c", "d"],
        label_ids=["a", "c", "d"],
        emails=emails,
        config=make_config(groups=[["a", "b"]]),
    )

    assert {"ids": ["a", "d"], "partition": partition_of(manifest, "a")} in manifest["groups"]


@pytest.mark.parametrize("seed", range(5))
def test_reserved_ids_and_their_groups_go_to_development(seed):
    config = make_config(reserved=["e1"], groups=[["e1", "e2"]], seed=seed)

    manifest = create(numbered_ids(10), config=config)

    assert {"e1", "e2"} <= set(manifest["development_ids"])
    assert manifest["counts"] == {"development": 5, "evaluation": 5}


def test_uneven_groups_are_balanced_without_being_divided():
    groups = [["e0", "e1", "e2", "e3", "e4"], ["e5", "e6", "e7"], ["e8", "e9"]]

    manifest = create(numbered_ids(12), config=make_config(groups=groups))

    assert manifest["counts"] == {"development": 6, "evaluation": 6}
    for group in groups:
        assert len({partition_of(manifest, email_id) for email_id in group}) == 1


def test_unlabelled_records_are_excluded():
    manifest = create(
        ["a", "b", "c", "d"], label_ids=["a", "c"], config=make_config(groups=[["a", "b"]])
    )

    assert sorted(manifest["development_ids"] + manifest["evaluation_ids"]) == ["a", "c"]
    assert sorted(group["ids"] for group in manifest["groups"]) == [["a"], ["c"]]


@pytest.mark.parametrize(
    ("label_ids", "config", "message"),
    [
        pytest.param(["a", "a"], make_config(), "Duplicate label IDs: a", id="duplicate-label"),
        pytest.param(["a", "x"], make_config(), "Label IDs not in emails: x", id="unknown-label"),
        pytest.param(["a", "b"], make_config(["a", "a"]), "Duplicate reserved IDs: a", id="duplicate-reserved"),
        pytest.param(["a", "b"], make_config(["c"]), "Reserved IDs without labels: c", id="unlabelled-reserved"),
        pytest.param(["a", "b"], make_config(groups=[["a", "x"]]), "Grouped IDs not in emails: x", id="unknown-grouped"),
        pytest.param(["a", "b"], make_config(groups=[["a", "b"], ["b", "c"]]), "Duplicate grouped IDs: b", id="overlapping-groups"),
        pytest.param(["a", "b"], make_config(groups=[["a"]]), "ids", id="single-member-group"),
        pytest.param(["a", "b"], {"seed": 7}, "reserved_development_ids", id="missing-setting"),
        pytest.param(["a", "b"], make_config() | {"sede": 8}, "sede", id="unknown-setting"),
        pytest.param(["a", "b"], make_config(["a", "b"]), "must not be empty", id="empty-partition"),
    ],
)
def test_inconsistent_configuration_is_rejected(label_ids, config, message):
    with pytest.raises(ValueError, match=message):
        create(["a", "b", "c"], label_ids=label_ids, config=config)


def test_duplicate_email_ids_are_rejected():
    with pytest.raises(ValueError, match="Duplicate email IDs: a"):
        create(["a", "b"], emails=[make_email("a"), make_email("a"), make_email("b")])


@pytest.fixture
def cli_files(tmp_path):
    paths = {
        name: tmp_path / f"{name}.json"
        for name in ("emails", "labels", "config", "manifest", "dev_labels")
    }
    labels = [
        {
            "id": email_id,
            "disposition": "SECRET-DISPOSITION",
            "categories": ["SECRET-CATEGORY"],
            "rationale": "SECRET-RATIONALE",
        }
        for email_id in ("a", "b", "c", "d")
    ]
    write_json(paths["emails"], [make_email(email_id) for email_id in ("a", "b", "c", "d")])
    write_json(paths["labels"], labels)
    write_json(paths["config"], make_config(reserved=["a"]))
    arguments = []
    for name, path in paths.items():
        arguments += [f"--{name.replace('_', '-')}", str(path)]
    return paths, labels, arguments


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def test_command_writes_development_labels_without_exposing_answers(cli_files, capsys):
    paths, labels, arguments = cli_files

    split.main(arguments)

    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    development_labels = json.loads(paths["dev_labels"].read_text(encoding="utf-8"))
    captured = capsys.readouterr()
    assert manifest["seed"] == 7
    assert development_labels == [
        label for label in labels if label["id"] in manifest["development_ids"]
    ]
    assert len(development_labels) == 2
    assert "SECRET" not in paths["manifest"].read_text(encoding="utf-8")
    assert "SECRET" not in captured.out + captured.err


@pytest.mark.parametrize(
    "malformed_labels",
    [
        pytest.param({"a": "SECRET"}, id="not-a-list"),
        pytest.param([{"answer": "SECRET"}], id="missing-id"),
    ],
)
def test_command_rejects_malformed_labels_without_writing_or_exposing_them(
    cli_files, capsys, malformed_labels
):
    paths, _, arguments = cli_files
    write_json(paths["labels"], malformed_labels)

    with pytest.raises(SystemExit) as error:
        split.main(arguments)

    captured = capsys.readouterr()
    assert "SECRET" not in str(error.value) + captured.out + captured.err
    assert not paths["manifest"].exists()
    assert not paths["dev_labels"].exists()
