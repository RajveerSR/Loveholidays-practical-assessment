"""JSON file handling shared by the prediction and evaluation commands."""

import json
import os
from collections import Counter
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Any, Literal

from src.models import is_usable_id


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from None


def read_array(path: Path) -> list[Any]:
    value = read_json(path)
    if not isinstance(value, list):
        raise ValueError(f"{path} must contain a JSON array")
    return value


def read_records(path: Path) -> list[dict[str, Any]]:
    """Read an array of objects that each have a usable ID."""
    records = read_array(path)
    for position, record in enumerate(records):
        if not isinstance(record, dict) or not is_usable_id(record.get("id")):
            raise ValueError(f"{path} has no object with a usable id at position {position}")
    return records


def repeated_ids(ids: Iterable[str]) -> list[str]:
    return [email_id for email_id, count in Counter(ids).items() if count > 1]


def read_partition(
    path: Path,
    required: Literal["development_ids", "evaluation_ids"],
    email_ids: Collection[str],
) -> list[str]:
    """Check the whole split manifest and return the required partition."""
    manifest = read_json(path)
    partitions: dict[str, list[str]] = {}
    for name in ("development_ids", "evaluation_ids"):
        ids = manifest.get(name) if isinstance(manifest, dict) else None
        if not isinstance(ids, list) or not all(is_usable_id(email_id) for email_id in ids):
            raise ValueError(f"{path} must contain an array of IDs in {name}")
        partitions[name] = ids

    development, evaluation = partitions["development_ids"], partitions["evaluation_ids"]
    known = set(email_ids)
    problems = {
        "Duplicate development IDs": repeated_ids(development),
        "Duplicate evaluation IDs": repeated_ids(evaluation),
        "IDs in both partitions": sorted(set(development) & set(evaluation)),
        "Development IDs not in emails": sorted(set(development) - known),
        "Evaluation IDs not in emails": sorted(set(evaluation) - known),
    }
    messages = [f"{problem}: {', '.join(ids)}" for problem, ids in problems.items() if ids]
    if messages:
        raise ValueError("; ".join(messages))
    if not partitions[required]:
        raise ValueError(f"{path}: {required} must not be empty")
    return partitions[required]


def write_json(path: Path, value: Any) -> None:
    """Write through a temporary file so that an interruption cannot leave partial JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(text + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, path)
