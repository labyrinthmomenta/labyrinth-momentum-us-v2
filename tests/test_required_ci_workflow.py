"""A6c.47 — Offline required-CI workflow regression contract.

These tests protect the checked-in CI workflow from
accidental weakening. GitHub's independently configured
server-side ruleset remains the enforcement authority.

This test file does not authenticate a workflow run,
verify GitHub branch protection or approve production.
"""

from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/validation.yml"


def require_offline_ci_contract(content):
    """Check the pinned textual CI security contract."""

    assert content.startswith(
        "name: Offline core validation\n"
    )

    assert (
        "on: [push, pull_request, workflow_dispatch]\n"
        in content
    )

    assert (
        "permissions:\n"
        "  contents: read\n"
        "jobs:\n"
        "  test:\n"
    ) in content

    assert (
        "      - run: python -m pytest -q\n"
    ) in content

    assert "pull_request_target" not in content
    assert "A6C38_PG_INTEGRATION" not in content
    assert "A6C38_PG_DSN" not in content
    assert "secrets." not in content


def test_current_required_ci_workflow():
    assert WORKFLOW.is_file()

    require_offline_ci_contract(
        WORKFLOW.read_text(encoding="utf-8")
    )


@pytest.mark.parametrize(
    "original,replacement",
    [
        (
            "name: Offline core validation",
            "name: Other validation",
        ),
        (
            "on: [push, pull_request, workflow_dispatch]",
            "on: [push, workflow_dispatch]",
        ),
        (
            "on: [push, pull_request, workflow_dispatch]",
            "on: pull_request_target",
        ),
        (
            "  contents: read",
            "  contents: write",
        ),
        (
            "jobs:\n  test:",
            "jobs:\n  renamed:",
        ),
        (
            "      - run: python -m pytest -q",
            "      - run: echo tests-disabled",
        ),
        (
            "name: Offline core validation",
            (
                "name: Offline core validation\n"
                "A6C38_PG_INTEGRATION: '1'"
            ),
        ),
        (
            "name: Offline core validation",
            (
                "name: Offline core validation\n"
                "secrets.CI_TOKEN"
            ),
        ),
    ],
)
def test_ci_contract_rejects_unsafe_mutation(
    original, replacement
):
    content = WORKFLOW.read_text(encoding="utf-8")

    assert original in content

    altered = content.replace(
        original, replacement, 1
    )

    assert altered != content

    with pytest.raises(AssertionError):
        require_offline_ci_contract(altered)
