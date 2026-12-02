"""SQL extraction and read-only validation."""

from __future__ import annotations

import re

FORBIDDEN_KEYWORDS = (
    "insert",
    "update",
    "delete",
    "merge",
    "drop",
    "alter",
    "create",
    "truncate",
    "grant",
    "revoke",
    "copy",
    "call",
    "do",
    "vacuum",
    "analyze",
    "reindex",
    "refresh",
    "cluster",
    "lock",
    "set",
    "reset",
    "begin",
    "commit",
    "rollback",
    "savepoint",
    "release",
    "listen",
    "notify",
    "unlisten",
    "discard",
    "into",
)

_FORBIDDEN_PATTERN = re.compile(
    r"\b(?:" + "|".join(FORBIDDEN_KEYWORDS) + r")\b",
    re.IGNORECASE,
)
_DOLLAR_TAG = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*\$|\$\$")


class UnsafeQueryError(Exception):
    """Raised when a model response is not a single read-only query."""


def clean_sql(text: str) -> str:
    """Extract SQL from a model response and strip fences or trailing semicolons."""
    cleaned = text.strip()
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1)

    cleaned = cleaned.strip()
    cleaned = re.sub(r"^sql\s*\n", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.rstrip().rstrip(";").rstrip()
    return cleaned


def _blank(segment: str) -> str:
    """Replace a masked segment with spaces while preserving line breaks."""
    return "".join("\n" if char == "\n" else " " for char in segment)


def _scan_quoted(sql: str, quote_index: int, *, backslash: bool = False) -> int:
    """Return the index just past the closing quote."""
    length = len(sql)
    index = quote_index + 1
    while index < length:
        if backslash and sql[index] == "\\":
            index += 2
            continue
        if sql[index] == "'":
            if index + 1 < length and sql[index + 1] == "'":
                index += 2
                continue
            return index + 1
        index += 1
    return length


def _is_prefix(sql: str, index: int) -> bool:
    """True when a string prefix starts a token rather than an identifier."""
    return index == 0 or not (sql[index - 1].isalnum() or sql[index - 1] == "_")


def _mask_literals_and_comments(sql: str) -> str:
    """Blank strings, quoted identifiers, dollar quotes, and comments.

    The remaining text contains only executable SQL tokens, so keyword and
    statement checks cannot be fooled by string contents.
    """
    length = len(sql)
    index = 0
    parts: list[str] = []

    while index < length:
        char = sql[index]

        if sql.startswith("--", index):
            end = sql.find("\n", index)
            end = length if end == -1 else end
            parts.append(_blank(sql[index:end]))
            index = end
            continue

        if sql.startswith("/*", index):
            depth = 1
            end = index + 2
            while end < length and depth:
                if sql.startswith("/*", end):
                    depth += 1
                    end += 2
                elif sql.startswith("*/", end):
                    depth -= 1
                    end += 2
                else:
                    end += 1
            parts.append(_blank(sql[index:end]))
            index = end
            continue

        if char in "Ee" and index + 1 < length and sql[index + 1] == "'" and _is_prefix(sql, index):
            end = _scan_quoted(sql, index + 1, backslash=True)
            parts.append(_blank(sql[index:end]))
            index = end
            continue

        if sql.startswith("U&'", index) and _is_prefix(sql, index):
            end = _scan_quoted(sql, index + 2, backslash=True)
            parts.append(_blank(sql[index:end]))
            index = end
            continue

        if char == "'":
            end = _scan_quoted(sql, index)
            parts.append(_blank(sql[index:end]))
            index = end
            continue

        if char == '"':
            end = index + 1
            while end < length:
                if sql[end] == '"':
                    if end + 1 < length and sql[end + 1] == '"':
                        end += 2
                        continue
                    end += 1
                    break
                end += 1
            parts.append(_blank(sql[index:end]))
            index = end
            continue

        if char == "$":
            tag_match = _DOLLAR_TAG.match(sql, index)
            if tag_match:
                tag = tag_match.group(0)
                end = sql.find(tag, index + len(tag))
                end = length if end == -1 else end + len(tag)
                parts.append(_blank(sql[index:end]))
                index = end
                continue

        parts.append(char)
        index += 1

    return "".join(parts)


def validate_read_only(sql: str) -> None:
    """Reject anything that is not exactly one SELECT or WITH statement."""
    cleaned = clean_sql(sql)
    if not cleaned:
        raise UnsafeQueryError("The query is empty.")

    masked = _mask_literals_and_comments(cleaned)

    if ";" in masked:
        raise UnsafeQueryError("Only one SQL statement is allowed.")

    first_keyword = re.match(r"\s*([A-Za-z]+)", masked)
    if first_keyword is None or first_keyword.group(1).upper() not in {"SELECT", "WITH"}:
        raise UnsafeQueryError("Only SELECT or WITH queries are allowed.")

    forbidden = _FORBIDDEN_PATTERN.search(masked)
    if forbidden:
        keyword = forbidden.group(0).upper()
        raise UnsafeQueryError(f"Read-only queries cannot use {keyword}.")
