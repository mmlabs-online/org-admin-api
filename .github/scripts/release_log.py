#!/usr/bin/env python3
"""Build the body of the mmlabs release log write (org-admin-api ADM-034/ADM-037).

Writes the JSON body for `PUT /api/v1/apps/<key>/releases/production/<tag>` to --out. The release
workflow then sends it with the app's `MMLABS_RELEASE_CREDENTIAL` (contract: org-admin-api
docs/release-log.md). Stdlib only; `gh` (with GH_TOKEN) reads the PR titles.

`changes` = the pull requests merged into this release since the previous vX.Y.Z tag, found in the
first-parent commit subjects ("Merge pull request #N ..." or a squash "... (#N)"). Only public facts
are sent: PR URL, PR title, ticket id, `risk:<tier>` label (PII rule in docs/release-log.md).
Anything that cannot be read is left out; the body is still valid.
"""

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from typing import Any

VERSION_RE = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA_RE = re.compile(r"[0-9a-f]{40}")
DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
DEPLOYMENT_PR_RE = re.compile(r"https://github\.com/mmlabs-online/deployment/pull/[1-9][0-9]{0,9}")
PR_URL_RE = re.compile(
    r"https://github\.com/mmlabs-online/[A-Za-z0-9_.-]{1,100}/pull/[1-9][0-9]{0,9}"
)
SUBJECT_PR_RE = re.compile(r"^Merge pull request #([1-9][0-9]*) |\(#([1-9][0-9]*)\)$")
TICKET_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9]{0,9}-[0-9]{1,6}[a-z]?)(?![A-Za-z0-9])")
BOOKKEEPING_RE = re.compile(r"chore:\s*(board|batch)\b", re.IGNORECASE)
RISKS = ("low", "medium", "high")
DISALLOWED = frozenset({"Cc", "Cf", "Zl", "Zp", "Co", "Cs", "Cn"})  # org-admin-api app/core/text.py
MAX_CHANGES = 200
MAX_TITLE = 200


def version_key(tag: str) -> tuple[int, int, int]:
    major, minor, patch = tag[1:].split(".")
    return int(major), int(minor), int(patch)


def previous_tag(tag: str, tags: list[str]) -> str | None:
    """The highest strict vX.Y.Z tag below `tag`, or None for the first release."""
    lower = [t for t in tags if VERSION_RE.fullmatch(t) and version_key(t) < version_key(tag)]
    return max(lower, key=version_key) if lower else None


def pr_numbers(subjects: list[str]) -> list[int]:
    """PR numbers in the order of the subjects (newest first), without repeats."""
    seen: list[int] = []
    for subject in subjects:
        match = SUBJECT_PR_RE.search(subject.strip())
        if match:
            number = int(match.group(1) or match.group(2))
            if number not in seen:
                seen.append(number)
    return seen


def clean_title(title: str) -> str:
    """Same cleanup as the API (NFC, drop control/format/line/paragraph code points, trim), then
    cut to the API's limit."""
    text = unicodedata.normalize("NFC", title)
    text = "".join(ch for ch in text if unicodedata.category(ch) not in DISALLOWED)
    return text.strip()[:MAX_TITLE].strip()


def is_bookkeeping(pr: dict[str, Any]) -> bool:
    """Board/batch bookkeeping PRs (`chore: board ...`, `chore: batch ...`) are not changes."""
    return BOOKKEEPING_RE.match(clean_title(pr.get("title") or "")) is not None


def change_item(pr: dict[str, Any]) -> dict[str, Any] | None:
    """One `changes` item from a GitHub pull request object, or None when it does not qualify."""
    url = pr.get("html_url") or ""
    title = clean_title(pr.get("title") or "")
    if not pr.get("merged_at") or not PR_URL_RE.fullmatch(url) or not title:
        return None
    item: dict[str, Any] = {"pr_url": url, "title": title}
    ticket = TICKET_RE.search(title)
    if ticket:
        item["ticket_id"] = ticket.group(1)
    labels = {label.get("name") for label in pr.get("labels") or [] if isinstance(label, dict)}
    for risk in RISKS:
        if f"risk:{risk}" in labels:
            item["risk"] = risk
    return item


def build_body(
    *,
    sha: str,
    images: list[tuple[str, str]],
    changes: list[dict[str, Any]],
    deployment_pr: str | None,
    has_migrations: bool | None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "git_sha": sha,
        "images": [{"name": name, "digest": digest} for name, digest in images],
        "changes": changes[:MAX_CHANGES],
    }
    if deployment_pr and DEPLOYMENT_PR_RE.fullmatch(deployment_pr):
        body["deployment_pr"] = deployment_pr
    if has_migrations is not None:
        body["has_migrations"] = has_migrations
    return body


def run(*args: str) -> str:
    # Fixed argv (git/gh), never a shell; the arguments are validated tags, SHAs and numbers.
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout  # noqa: S603


def fetch_pr(repo: str, number: int) -> dict[str, Any] | None:
    try:
        data = json.loads(run("gh", "api", f"repos/{repo}/pulls/{number}"))
    except (subprocess.CalledProcessError, json.JSONDecodeError, OSError):
        print(f"::warning::release log: could not read PR #{number}; left out", file=sys.stderr)
        return None
    return data if isinstance(data, dict) else None


def parse_image(value: str) -> tuple[str, str]:
    name, sep, digest = value.partition("@")
    if not sep or not name or not DIGEST_RE.fullmatch(digest):
        raise argparse.ArgumentTypeError("--image must be <name>@sha256:<64 hex>")
    return name, digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tag", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--repo", required=True, help="owner/name of this repository")
    parser.add_argument("--image", action="append", type=parse_image, required=True)
    parser.add_argument("--deployment-pr", default="")
    parser.add_argument("--migrations-path", default="", help="has_migrations: files changed here")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if not VERSION_RE.fullmatch(args.tag) or not SHA_RE.fullmatch(args.sha):
        print(f"::warning::release log: {args.tag} or the SHA is malformed", file=sys.stderr)
        return 1

    prev = previous_tag(args.tag, run("git", "tag", "--list", "v*").split())
    span = f"{prev}..{args.sha}" if prev else args.sha
    subjects = run("git", "log", "--first-parent", "--format=%s", span).splitlines()
    changes = []
    skipped = 0
    for number in pr_numbers(subjects)[:MAX_CHANGES]:
        pr = fetch_pr(args.repo, number)
        if pr and is_bookkeeping(pr):
            skipped += 1
            continue
        item = change_item(pr) if pr else None
        if item:
            changes.append(item)

    has_migrations = None
    if args.migrations_path and prev:
        changed = run("git", "diff", "--name-only", span, "--", args.migrations_path)
        has_migrations = bool(changed.strip())

    body = build_body(
        sha=args.sha,
        images=args.image,
        changes=changes,
        deployment_pr=args.deployment_pr or None,
        has_migrations=has_migrations,
    )
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(body, handle)
    print(
        f"release log: {args.tag}, {len(changes)} change(s) since {prev or 'the first commit'}, "
        f"{skipped} board/batch PR(s) skipped"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
