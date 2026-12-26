"""Shared spreadsheet safety and formatting helpers for report generators."""

from typing import Any

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_spreadsheet_cell(value: Any) -> Any:
    """
    Prevent spreadsheet formula injection (CSV/XLSX) by prefixing potentially
    executable string values with a single quote while preserving numeric types.
    """
    if value is None:
        return ""
    if isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    stripped = text.lstrip()
    if text.startswith(_FORMULA_PREFIXES) or stripped.startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def sanitize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: sanitize_spreadsheet_cell(v) for k, v in row.items()}
