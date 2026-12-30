"""Reproducible, group-aware split of labelled emails into development and evaluation sets."""

import argparse
import json
import random
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.deduplication import find_duplicates


class ReviewedGroup(BaseModel):
    """Emails judged by content review to concern related work."""

    model_config = ConfigDict(extra="forbid")

    reason: str
    ids: list[str] = Field(min_length=2)


class SplitConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: int
    reserved_development_ids: list[str]
    groups: list[ReviewedGroup]


def create_split(
    emails: Sequence[Mapping[str, Any]],
    label_ids: Collection[str],
    config: Mapping[str, Any],
) -> dict[str, Any]:
    """Return a manifest assigning every labelled ID to one partition.

    Only label IDs are accepted, so reference answers cannot influence the split.
    """
    settings = SplitConfig.model_validate(config)
    email_ids = [email["id"] for email in emails]
    _check_ids(email_ids, label_ids, settings)

    links = [group.ids for group in settings.groups]
    links += [[duplicate, original] for duplicate, original in find_duplicates(emails).items()]
    groups = _labelled_groups(email_ids, set(label_ids), links)
    development, evaluation = _assign(
        groups, set(settings.reserved_development_ids), settings.seed
    )
    if not development or not evaluation:
        raise ValueError("Development and evaluation partitions must not be empty")

    development_ids = {email_id for group in development for email_id in group}
    return {
        "seed": settings.seed,
        "counts": {
            "development": len(development_ids),
            "evaluation": sum(len(group) for group in evaluation),
        },
        "development_ids": [i for group in groups if group in development for i in group],
        "evaluation_ids": [i for group in groups if group in evaluation for i in group],
        "groups": [
            {
                "ids": group,
                "partition": "development" if group[0] in development_ids else "evaluation",
            }
            for group in groups
        ],
    }


def _check_ids(
    email_ids: Collection[str], label_ids: Collection[str], settings: SplitConfig
) -> None:
    reserved_ids = settings.reserved_development_ids
    grouped_ids = [email_id for group in settings.groups for email_id in group.ids]
    problems = {
        "Duplicate email IDs": _repeated(email_ids),
        "Duplicate label IDs": _repeated(label_ids),
        "Duplicate reserved IDs": _repeated(reserved_ids),
        "Duplicate grouped IDs": _repeated(grouped_ids),
        "Label IDs not in emails": sorted(set(label_ids) - set(email_ids)),
        "Grouped IDs not in emails": sorted(set(grouped_ids) - set(email_ids)),
        "Reserved IDs without labels": sorted(set(reserved_ids) - set(label_ids)),
    }
    messages = [f"{problem}: {', '.join(ids)}" for problem, ids in problems.items() if ids]
    if messages:
        raise ValueError("; ".join(messages))


def _repeated(ids: Iterable[str]) -> list[str]:
    return [email_id for email_id, count in Counter(ids).items() if count > 1]


def _labelled_groups(
    email_ids: Sequence[str], label_ids: Collection[str], links: Iterable[Collection[str]]
) -> list[list[str]]:
    """Merge linked emails, then keep labelled IDs in arrival order.

    Merging happens first so that two labelled emails related only through an
    unlabelled one still stay together.
    """
    members = {email_id: {email_id} for email_id in email_ids}
    for link in links:
        merged = set().union(*(members[email_id] for email_id in link))
        for email_id in merged:
            members[email_id] = merged

    groups: list[list[str]] = []
    seen: set[str] = set()
    for email_id in email_ids:
        if email_id in label_ids and email_id not in seen:
            group = [i for i in email_ids if i in members[email_id] and i in label_ids]
            groups.append(group)
            seen.update(group)
    return groups


def _assign(
    groups: Sequence[list[str]], reserved_ids: Collection[str], seed: int
) -> tuple[list[list[str]], list[list[str]]]:
    """Give reserved groups to development, then balance the rest by size."""
    development = [group for group in groups if not reserved_ids.isdisjoint(group)]
    evaluation: list[list[str]] = []
    remaining = [group for group in groups if group not in development]

    # Placing larger groups first leaves small ones to even out the totals.
    # The sort is stable, so the seeded shuffle decides between equal sizes.
    random.Random(seed).shuffle(remaining)
    remaining.sort(key=len, reverse=True)
    for group in remaining:
        smaller = min(development, evaluation, key=lambda part: sum(map(len, part)))
        smaller.append(group)
    return development, evaluation


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emails", type=Path, default=Path("data/emails.json"))
    parser.add_argument("--labels", type=Path, default=Path("data/labelled_examples.json"))
    parser.add_argument("--config", type=Path, default=Path("data/split_config.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/split_manifest.json"))
    parser.add_argument("--dev-labels", type=Path, default=Path("data/dev_labels.json"))
    options = parser.parse_args(arguments)

    try:
        labels = _read_json(options.labels)
        label_ids = _label_ids(labels)
        manifest = create_split(
            _read_json(options.emails), label_ids, _read_json(options.config)
        )
    except (OSError, ValueError) as error:
        raise SystemExit(f"Split not created: {error}") from None

    development_ids = set(manifest["development_ids"])
    _write_json(options.manifest, manifest)
    _write_json(options.dev_labels, [i for i in labels if i["id"] in development_ids])
    counts = manifest["counts"]
    print(f"Development: {counts['development']}, evaluation: {counts['evaluation']}")
    print(f"Wrote {options.manifest} and {options.dev_labels}")


def _label_ids(labels: Any) -> list[str]:
    # The message omits the content so that reference answers are never displayed.
    if not isinstance(labels, list) or not all(
        isinstance(label, dict) and isinstance(label.get("id"), str) for label in labels
    ):
        raise ValueError("Labels must be a JSON array of objects with a string id")
    return [label["id"] for label in labels]


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: Any) -> None:
    text = json.dumps(value, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
