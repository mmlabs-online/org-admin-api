"""`.github/scripts/release_log.py` (the release workflow's release-log job) builds a body the
release write accepts. A copy of the script runs in every app repo; this keeps it in step with
`ReleasePut`. Pure: no network, git or database."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

from app.modules.releases.write_schemas import ReleasePut

_SCRIPT = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "release_log.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_log", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rl = _load()

_PR: dict[str, Any] = {
    "html_url": "https://github.com/mmlabs-online/TuDoCuaTui/pull/12",
    "title": " ADM-033: release​ log\n ",
    "merged_at": "2026-12-01T00:00:00Z",
    "labels": [{"name": "risk:medium"}],
}


def test_previous_tag_is_the_highest_strict_tag_below() -> None:
    tags = ["v0.1.9", "v0.1.10", "v0.2.0", "v0.3.0", "v0.1.10-rc1", "latest"]
    assert rl.previous_tag("v0.2.0", tags) == "v0.1.10"
    assert rl.previous_tag("v0.1.0", ["v0.1.0"]) is None


def test_pr_numbers_from_merge_and_squash_subjects() -> None:
    subjects = [
        "Merge pull request #119 from mmlabs-online/claude/x",
        "Fix bugs BUG-014; record BUG-015 (#302)",
        "chore: no PR",
        "again (#302)",
        "Merge pull request #5 from a/b",
    ]
    assert rl.pr_numbers(subjects) == [119, 302, 5]


def test_change_item_cleans_title_and_reads_ticket_and_risk() -> None:
    assert rl.change_item(_PR) == {
        "pr_url": _PR["html_url"],
        "title": "ADM-033: release log",
        "ticket_id": "ADM-033",
        "risk": "medium",
    }
    assert rl.change_item({**_PR, "title": "x" * 500})["title"] == "x" * 200
    assert "ticket_id" not in rl.change_item({**_PR, "title": "bump deps"})


def test_change_item_one_letter_ticket_ids() -> None:
    def item(title: str, n: int = 1) -> dict[str, Any]:
        url = f"https://github.com/mmlabs-online/x/pull/{n}"
        found = rl.change_item({**_PR, "html_url": url, "title": title})
        assert found is not None
        return found  # type: ignore[no-any-return]

    assert item("F-005.2: wardrobe filters")["ticket_id"] == "F-005"
    assert item("T-012: tidy")["ticket_id"] == "T-012"
    assert "ticket_id" not in item("bump deps")
    body = rl.build_body(
        sha="a" * 40,
        images=[("mingming21400/simap", "sha256:" + "b" * 64)],
        changes=[item("F-005.2: wardrobe filters"), item("T-012: tidy", 2)],
        deployment_pr=None,
        has_migrations=None,
    )
    ReleasePut.model_validate_json(json.dumps(body))


def test_change_item_skips_unmerged_foreign_or_empty() -> None:
    assert rl.change_item({**_PR, "merged_at": None}) is None
    assert rl.change_item({**_PR, "html_url": "https://github.com/other/x/pull/1"}) is None
    assert rl.change_item({**_PR, "title": "​ \n"}) is None


def test_body_is_accepted_by_the_release_write() -> None:
    item = rl.change_item(_PR)
    many = [
        {"pr_url": f"https://github.com/mmlabs-online/x/pull/{i}", "title": f"t{i}"}
        for i in range(1, 260)
    ]
    body = rl.build_body(
        sha="a" * 40,
        images=[
            ("mingming21400/ricotdin-api", "sha256:" + "b" * 64),
            ("mingming21400/ricotdin-web", "sha256:" + "c" * 64),
        ],
        changes=[item, *many],
        deployment_pr="https://github.com/mmlabs-online/deployment/pull/145",
        has_migrations=True,
    )
    assert len(body["changes"]) == rl.MAX_CHANGES
    ReleasePut.model_validate_json(json.dumps(body))


def test_body_drops_a_bad_deployment_pr_and_unknown_migrations() -> None:
    body = rl.build_body(
        sha="a" * 40,
        images=[("mingming21400/simap", "sha256:" + "b" * 64)],
        changes=[],
        deployment_pr="https://example.com/pull/1",
        has_migrations=None,
    )
    assert "deployment_pr" not in body
    assert "has_migrations" not in body
    ReleasePut.model_validate_json(json.dumps(body))
