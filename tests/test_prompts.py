import hashlib
import re

from src import prompts

# Recorded by the measured baseline run. A change here would invalidate the comparison.
MEASURED_BASELINE_SHA256 = "bef2286f36842663ebda4b15e9a52183da30ce0641c3a3f6f69f236e8c0ffa96"


def test_baseline_prompt_is_unchanged():
    content = prompts.PROMPTS["baseline"].encode("utf-8")

    assert hashlib.sha256(content).hexdigest() == MEASURED_BASELINE_SHA256


def test_available_variants():
    assert set(prompts.PROMPTS) == {"baseline", "uncertainty_check"}


def test_uncertainty_check_is_the_only_difference_and_precedes_the_disposition_rules():
    variant = prompts.PROMPTS["uncertainty_check"]
    section = prompts.UNCERTAINTY_CHECK

    assert variant.count(section) == 1
    assert variant.replace(section, "") == prompts.BASELINE_PROMPT
    assert variant.index(section) < variant.index("\nDISPOSITION\n")


def test_no_prompt_refers_to_individual_emails():
    assert not any(re.search(r"\bC\d{3}\b", prompt) for prompt in prompts.PROMPTS.values())
