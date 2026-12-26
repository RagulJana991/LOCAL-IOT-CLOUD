import csv
import io
from typing import Any, Dict, List

from app.modules.reports.generators.sanitizer import sanitize_spreadsheet_cell


def generate_csv(data: List[Dict[str, Any]]) -> bytes:
    """Generate a formula-safe long-form CSV export without arbitrary row limits."""
    if not data:
        return b""

    headers = list(data[0].keys())
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([sanitize_spreadsheet_cell(h) for h in headers])

    for row in data:
        writer.writerow([sanitize_spreadsheet_cell(row.get(h, "")) for h in headers])

    return buf.getvalue().encode("utf-8")
