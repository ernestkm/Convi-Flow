#!/usr/bin/env python3
# Developed By Ernest Manamela
"""Validate Convi-Flow repository identity, secrets, and local links."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
CREDIT = "Developed By Ernest Manamela"
BRANDING_EXCEPTIONS = frozenset(
    {
        "LICENSE",
        "NOTICE.md",
        "CONTRIBUTORS.md",
        "CHANGELOG.md",
        # Owner-approved upstream-alignment planning document (2026-12-01):
        # it must name inherited components precisely to compare them with
        # Convi-Flow. Credit, secret, and link checks still apply.
        "docs/superpowers/specs/2026-12-01-upstream-feature-gap-analysis.md",
    }
)
LINK_EXCEPTIONS = frozenset({"CONTRIBUTORS.md", "CHANGELOG.md"})
# npm rewrites this file on every install and drops unknown top-level keys, so
# a developed_by entry cannot survive there. Credit for the frontend is carried
# by admin_ui/frontend/package.json; secret and branding scans still run here.
JSON_CREDIT_EXCEPTIONS = frozenset({"admin_ui/frontend/package-lock.json"})
MAX_REPORTED_ERRORS = 200

# Split literals keep the validator's own source compliant with the scan.
FORBIDDEN_TOKENS = (
    "A" "VA",
    "Aster" "isk",
    "Free" "PBX",
    "AA" "VA",
    "hk" "jarral",
    "Aster" "isk-ai-voice-agent",
    "A" "VA-AI-Voice-Agent-for-" "Aster" "isk",
    "W1ck3d" "ZA",
)
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\b(?:ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
)
GENERIC_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?:api[_-]?key|password|secret|token)\s*[:=]\s*"
    r"[\"']?(?P<value>[A-Za-z0-9/+_.=-]{16,})"
)
PLACEHOLDER_MARKERS = (
    "another-secret",
    "change-me",
    "changeme",
    "do-not",
    "dummy",
    "example",
    "fake",
    "placeholder",
    "redacted",
    "synthetic",
    "test",
    "validation",
)
INLINE_LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
REFERENCE_LINK = re.compile(r"(?m)^\s*\[[^\]]+\]:\s*(\S+)")
FENCED_CODE = re.compile(r"(?ms)^```.*?^```\s*$")


def candidate_paths() -> list[str]:
    """Return tracked files plus untracked files intended for tracking."""
    result = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
    )
    return sorted(
        path.decode("utf-8")
        for path in result.stdout.split(b"\0")
        if path
    )


def contains_forbidden_token(value: str) -> bool:
    lowered = value.lower()
    for token in FORBIDDEN_TOKENS:
        if token == "A" "VA":
            if token in value:
                return True
        elif token.lower() in lowered:
            return True
    return False


def has_secret_marker(text: str) -> bool:
    if any(pattern.search(text) for pattern in SECRET_PATTERNS):
        return True
    for match in GENERIC_SECRET_ASSIGNMENT.finditer(text):
        value = match.group("value").strip("\"'")
        lowered = value.lower()
        if any(marker in lowered for marker in PLACEHOLDER_MARKERS):
            continue
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+", value):
            continue
        if "_" in value and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
            continue
        return True
    return False


def markdown_targets(text: str) -> list[str]:
    without_code = FENCED_CODE.sub("", text)
    return INLINE_LINK.findall(without_code) + REFERENCE_LINK.findall(without_code)


def link_target_exists(source: Path, raw_target: str) -> bool:
    target = raw_target.strip()
    if target.startswith("<") and ">" in target:
        target = target[1 : target.index(">")]
    else:
        target = target.split(maxsplit=1)[0]
    target = unquote(target.split("#", 1)[0].split("?", 1)[0])
    if not target or target.startswith(("//", "#")):
        return True
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target):
        return True
    resolved = ROOT / target.lstrip("/") if target.startswith("/") else source.parent / target
    return resolved.exists()


def validate() -> tuple[list[str], int, int, int]:
    errors: list[str] = []
    text_count = 0
    binary_count = 0
    link_count = 0
    paths = candidate_paths()
    known_paths = set(paths)

    for relative in paths:
        path = ROOT / relative
        try:
            raw = path.read_bytes()
        except OSError as exc:
            errors.append(f"{relative}: cannot read file: {exc}")
            continue

        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = ""
        is_binary = b"\0" in raw or not text

        if is_binary:
            binary_count += 1
            credit_path = path.with_name(path.name + ".credit.txt")
            credit_relative = credit_path.relative_to(ROOT).as_posix()
            if credit_relative not in known_paths:
                errors.append(f"{relative}: binary asset lacks adjacent {credit_relative}")
            continue

        text_count += 1
        if path.suffix.lower() == ".json":
            if relative in JSON_CREDIT_EXCEPTIONS:
                pass
            else:
                try:
                    document = json.loads(text)
                except json.JSONDecodeError as exc:
                    errors.append(f"{relative}: invalid JSON: {exc}")
                else:
                    if not isinstance(document, dict) or document.get("developed_by") != CREDIT:
                        errors.append(f"{relative}: JSON requires developed_by set to {CREDIT!r}")
        elif CREDIT not in text:
            errors.append(f"{relative}: missing exact credit {CREDIT!r}")

        if relative not in BRANDING_EXCEPTIONS:
            if contains_forbidden_token(relative):
                errors.append(f"{relative}: legacy branding in file path")
            if contains_forbidden_token(text):
                errors.append(f"{relative}: legacy branding or repository identifier")

        if has_secret_marker(text):
            errors.append(f"{relative}: possible committed secret marker")

        if path.suffix.lower() in {".md", ".markdown"} and relative not in LINK_EXCEPTIONS:
            for target in markdown_targets(text):
                link_count += 1
                if not link_target_exists(path, target):
                    errors.append(f"{relative}: broken local link {target!r}")

    return errors, text_count, binary_count, link_count


def main() -> int:
    errors, text_count, binary_count, link_count = validate()
    if errors:
        for error in errors[:MAX_REPORTED_ERRORS]:
            print(f"ERROR: {error}")
        if len(errors) > MAX_REPORTED_ERRORS:
            print(f"ERROR: {len(errors) - MAX_REPORTED_ERRORS} additional errors omitted")
        print(
            f"Convi-Flow repository validation failed: {len(errors)} errors across "
            f"{text_count} text files and {binary_count} binary assets."
        )
        return 1
    print(
        "Convi-Flow repository validation passed: "
        f"{text_count} text files, {binary_count} binary assets, {link_count} local links."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
