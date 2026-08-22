"""Shared rejection of executable-code-like generated content."""

import re

_FORBIDDEN_TEXT = re.compile(
    r"```|\beval\s*\(|\bexec\s*\(|\bsubprocess\b|\bos\.system\b|"
    r"javascript:|<script|\{\{|\{%|\$\{|#!\s*/|\bselect\s+\*\s+from\b|"
    r"\bdrop\s+table\b|\brm\s+-|\bcurl\s+https?://|\bwhoami\b|"
    r"\bpowershell\b|\bcmd\.exe\b",
    re.IGNORECASE,
)


def contains_executable_content(value: object) -> bool:
    """Recursively inspect JSON-compatible data for disallowed executable markers."""
    if isinstance(value, str):
        return _FORBIDDEN_TEXT.search(value) is not None
    if isinstance(value, dict):
        return any(
            contains_executable_content(key) or contains_executable_content(item)
            for key, item in value.items()
        )
    if isinstance(value, list | tuple | set | frozenset):
        return any(contains_executable_content(item) for item in value)
    return False
