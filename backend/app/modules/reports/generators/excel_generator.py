import io
from typing import Any, Dict, List

import openpyxl
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.modules.reports.generators.sanitizer import sanitize_spreadsheet_cell

_HEADER_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="FFFFFF", size=10)
_TITLE_FONT = Font(bold=True, color="0F172A", size=14)
_SUBHEADER_FONT = Font(bold=True, color="1E293B", size=11)


def _style_header_row(ws, row_idx: int, col_count: int) -> None:
    for col_idx in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center")


def _auto_fit_columns(ws, max_width: int = 42) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        longest = 0
        for cell in col[:250]:
            val = "" if cell.value is None else str(cell.value)
            if len(val) > longest:
                longest = len(val)
        ws.column_dimensions[col_letter].width = min(max(longest + 3, 12), max_width)


def _write_table_sheet(ws, headers: List[str], rows: List[Dict[str, Any]], start_row: int = 1) -> None:
    for col_idx, header in enumerate(headers, start=1):
        ws.cell(row=start_row, column=col_idx, value=sanitize_spreadsheet_cell(header))
    _style_header_row(ws, start_row, len(headers))

    for offset, row in enumerate(rows, start=1):
        r_idx = start_row + offset
        for col_idx, header in enumerate(headers, start=1):
            ws.cell(row=r_idx, column=col_idx, value=sanitize_spreadsheet_cell(row.get(header, "")))

    _auto_fit_columns(ws)


def generate_excel(data: List[Dict[str, Any]], sheet_name: str = "Report") -> bytes:
    """Generate a formula-safe single-sheet XLSX report."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    if not data:
        ws.cell(row=1, column=1, value="No data available for this report.")
    else:
        headers = list(data[0].keys())
        _write_table_sheet(ws, headers, data, start_row=1)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_telemetry_excel(bundle: Dict[str, Any]) -> bytes:
    """
    Generate a multi-worksheet XLSX telemetry report with:
      1. Report Summary
      2. Telemetry Readings
      3. Sensor Statistics
      4. Charts
      (and optional Assets Summary when device/gateway/project assets are included)
    """
    wb = openpyxl.Workbook()
    summary = bundle.get("summary", {})
    readings: List[Dict[str, Any]] = bundle.get("readings", [])
    statistics: List[Dict[str, Any]] = bundle.get("statistics", [])
    assets: List[Dict[str, Any]] = bundle.get("assets", [])

    # 1. Report Summary
    ws_summary = wb.active
    ws_summary.title = "Report Summary"
    ws_summary.cell(row=1, column=1, value=sanitize_spreadsheet_cell(summary.get("Title", "Telemetry Report"))).font = _TITLE_FONT

    summary_rows = [
        ("Report Type", summary.get("Report Type", "telemetry")),
        ("Generated At", summary.get("Generated At", "")),
        ("Time Window", summary.get("Time Window", "")),
        ("All Available History", "Yes" if summary.get("All Available History") else "No"),
        ("Organization Filter", summary.get("Organization", "All")),
        ("Tenant Filter", summary.get("Tenant", "All")),
        ("Project Filter", summary.get("Project", "All")),
        ("Gateway Filter", summary.get("Gateway", "All")),
        ("Device Filter", summary.get("Device", "All")),
        ("Sensor Filter", summary.get("Sensor Filter", "All")),
        ("Total Telemetry Readings", len(readings)),
        ("Total Sensors Covered", len(statistics)),
        ("Total Assets in Scope", len(assets)),
        ("Truncation Status", summary.get("Truncation Status", "None (Complete Dataset)")),
    ]
    ws_summary.cell(row=3, column=1, value="Metric")
    ws_summary.cell(row=3, column=2, value="Value")
    _style_header_row(ws_summary, 3, 2)
    for idx, (label, val) in enumerate(summary_rows, start=4):
        ws_summary.cell(row=idx, column=1, value=sanitize_spreadsheet_cell(label))
        ws_summary.cell(row=idx, column=2, value=sanitize_spreadsheet_cell(val))
    _auto_fit_columns(ws_summary, max_width=56)

    # 2. Telemetry Readings
    ws_readings = wb.create_sheet(title="Telemetry Readings")
    reading_headers = [
        "Timestamp",
        "Organization",
        "Tenant",
        "Project",
        "Gateway",
        "Device ID",
        "Device Code",
        "Device Name",
        "Sensor Code",
        "Sensor Name",
        "Unit",
        "Raw Value",
        "Calibrated Value",
        "Sensor Type",
    ]
    if readings:
        _write_table_sheet(ws_readings, reading_headers, readings, start_row=1)
    else:
        _write_table_sheet(ws_readings, reading_headers, [], start_row=1)
        ws_readings.cell(row=2, column=1, value="No telemetry readings found for the selected filters.")

    # 3. Sensor Statistics
    ws_stats = wb.create_sheet(title="Sensor Statistics")
    stat_headers = [
        "Device Code",
        "Device Name",
        "Sensor Code",
        "Sensor Name",
        "Unit",
        "Count",
        "Min",
        "Max",
        "Average",
        "Latest Value",
        "First Reading",
        "Last Reading",
    ]
    if statistics:
        _write_table_sheet(ws_stats, stat_headers, statistics, start_row=1)
    else:
        _write_table_sheet(ws_stats, stat_headers, [], start_row=1)
        ws_stats.cell(row=2, column=1, value="No sensor statistics available.")

    # 4. Charts
    ws_charts = wb.create_sheet(title="Charts")
    ws_charts.cell(row=1, column=1, value="Telemetry Time-Series Charts").font = _SUBHEADER_FONT

    # Group numeric series by (device_code, sensor_code) for native openpyxl LineCharts
    series_map: Dict[tuple[str, str], List[tuple[str, float, str]]] = {}
    for row in readings:
        val = row.get("Calibrated Value")
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        key = (str(row.get("Device Code", "")), str(row.get("Sensor Code", "")))
        unit = str(row.get("Unit") or "")
        series_map.setdefault(key, []).append((str(row.get("Timestamp", "")), float(val), unit))

    if not series_map:
        ws_charts.cell(row=3, column=1, value="No numeric telemetry series available to chart.")
    else:
        # Place chart series data starting at column K (col 11) so charts sit cleanly on the left (cols A-I)
        data_col_cursor = 11
        chart_row_cursor = 3
        for idx, ((dev_code, sensor_code), pts) in enumerate(list(series_map.items())[:10]):
            # Downsample chart plot points only if huge (Excel charts cap nicely around 500 pts, readings sheet keeps 100%)
            plot_pts = pts if len(pts) <= 500 else pts[:: max(1, len(pts) // 500)]
            unit = plot_pts[0][2] if plot_pts else ""
            ts_col = data_col_cursor
            val_col = data_col_cursor + 1
            ws_charts.cell(row=1, column=ts_col, value=sanitize_spreadsheet_cell(f"{dev_code} {sensor_code} Timestamp"))
            ws_charts.cell(row=1, column=val_col, value=sanitize_spreadsheet_cell(f"{sensor_code}{f' ({unit})' if unit else ''}"))

            for r_offset, (ts_str, num_val, _) in enumerate(plot_pts, start=2):
                ws_charts.cell(row=r_offset, column=ts_col, value=sanitize_spreadsheet_cell(ts_str))
                ws_charts.cell(row=r_offset, column=val_col, value=num_val)

            chart = LineChart()
            chart.title = f"{dev_code} — {sensor_code}"
            chart.style = 10
            chart.y_axis.title = unit or "Value"
            chart.x_axis.title = "Timestamp"
            chart.height = 10
            chart.width = 18

            data_ref = Reference(ws_charts, min_col=val_col, min_row=1, max_row=1 + len(plot_pts))
            cats_ref = Reference(ws_charts, min_col=ts_col, min_row=2, max_row=1 + len(plot_pts))
            chart.add_data(data_ref, titles_from_data=True)
            chart.set_categories(cats_ref)

            anchor_cell = f"A{chart_row_cursor}" if idx % 2 == 0 else f"J{chart_row_cursor}"
            if idx % 2 == 1:
                chart_row_cursor += 20
            ws_charts.add_chart(chart, anchor_cell)
            data_col_cursor += 3

    # Optional Assets Summary sheet for device/gateway/project reports
    if assets:
        ws_assets = wb.create_sheet(title="Assets Summary")
        asset_headers = list(assets[0].keys())
        _write_table_sheet(ws_assets, asset_headers, assets, start_row=1)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
