from datetime import datetime, timezone
import io
from typing import Any, Dict, List

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

MAX_PDF_DETAIL_ROWS = 500


def _table_style() -> TableStyle:
    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ]
    )


def generate_pdf(data: List[Dict[str, Any]], title: str) -> bytes:
    pdf_buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        pdf_buffer,
        pagesize=landscape(letter),
        leftMargin=20,
        rightMargin=20,
        topMargin=20,
        bottomMargin=20,
    )
    elements = []

    styles = getSampleStyleSheet()
    title_style = styles["Heading1"]
    normal_style = styles["Normal"]

    cell_style = ParagraphStyle(
        "CellStyle",
        parent=normal_style,
        fontSize=8,
        leading=10,
        wordWrap="CJK",
    )
    header_style = ParagraphStyle(
        "HeaderStyle",
        parent=normal_style,
        fontSize=8,
        leading=10,
        fontName="Helvetica-Bold",
        textColor=colors.whitesmoke,
    )

    elements.append(Paragraph(title, title_style))
    elements.append(
        Paragraph(
            f"Generated at: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
            normal_style,
        )
    )
    elements.append(Spacer(1, 12))

    if not data:
        elements.append(Paragraph("No data available for this report.", normal_style))
    else:
        if len(data) > MAX_PDF_DETAIL_ROWS:
            elements.append(
                Paragraph(
                    f"<b>PDF Detail Limit Notice:</b> Showing first {MAX_PDF_DETAIL_ROWS} of {len(data)} rows. "
                    "Export Excel (.xlsx) or CSV for the complete dataset.",
                    normal_style,
                )
            )
            elements.append(Spacer(1, 8))

        headers = list(data[0].keys())
        table_data = [[Paragraph(str(h), header_style) for h in headers]]
        for row in data[:MAX_PDF_DETAIL_ROWS]:
            table_data.append([Paragraph(str(row.get(h, "")), cell_style) for h in headers])

        table = Table(table_data, repeatRows=1)
        table.setStyle(_table_style())
        elements.append(table)

    doc.build(elements)
    return pdf_buffer.getvalue()


def _build_sensor_chart(title: str, values: List[float], unit: str) -> Drawing:
    drawing = Drawing(340, 145)
    drawing.add(String(10, 130, f"{title}{f' ({unit})' if unit else ''}", fontSize=9, fontName="Helvetica-Bold"))

    if len(values) < 2:
        val_txt = f"Latest value: {values[0]}" if values else "No numeric points"
        drawing.add(String(10, 70, val_txt, fontSize=8, fillColor=colors.HexColor("#475569")))
        return drawing

    plot_vals = values if len(values) <= 200 else values[:: max(1, len(values) // 200)]
    lp = LinePlot()
    lp.x = 35
    lp.y = 20
    lp.height = 95
    lp.width = 290
    lp.data = [[(i, v) for i, v in enumerate(plot_vals)]]
    lp.lines[0].strokeColor = colors.HexColor("#2563EB")
    lp.lines[0].strokeWidth = 1.5
    lp.xValueAxis.visible = False
    lp.yValueAxis.valueMin = min(plot_vals)
    lp.yValueAxis.valueMax = max(plot_vals) if max(plot_vals) > min(plot_vals) else min(plot_vals) + 1.0
    lp.yValueAxis.labels.fontSize = 7
    drawing.add(lp)
    return drawing


def generate_telemetry_pdf(bundle: Dict[str, Any]) -> bytes:
    """
    Generate a PDF telemetry report containing:
      - Report Summary
      - Sensor Statistics
      - Numeric Sensor Charts
      - Telemetry Readings (explicitly capped at MAX_PDF_DETAIL_ROWS with notice)
    """
    pdf_buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        pdf_buffer,
        pagesize=landscape(letter),
        leftMargin=20,
        rightMargin=20,
        topMargin=20,
        bottomMargin=20,
    )
    elements = []
    styles = getSampleStyleSheet()
    title_style = styles["Heading1"]
    h2_style = styles["Heading2"]
    normal_style = styles["Normal"]
    cell_style = ParagraphStyle("CellStyle", parent=normal_style, fontSize=7.5, leading=9.5, wordWrap="CJK")
    header_style = ParagraphStyle(
        "HeaderStyle",
        parent=normal_style,
        fontSize=8,
        leading=10,
        fontName="Helvetica-Bold",
        textColor=colors.whitesmoke,
    )

    summary = bundle.get("summary", {})
    readings: List[Dict[str, Any]] = bundle.get("readings", [])
    statistics: List[Dict[str, Any]] = bundle.get("statistics", [])

    elements.append(Paragraph(str(summary.get("Title", "Telemetry Report")), title_style))
    elements.append(
        Paragraph(
            f"Generated at: {summary.get('Generated At', datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC'))} "
            f"| Time Window: {summary.get('Time Window', 'All Available History')} "
            f"| Total Readings: {len(readings)}",
            normal_style,
        )
    )
    elements.append(Spacer(1, 10))

    # Sensor Statistics
    elements.append(Paragraph("Sensor Statistics", h2_style))
    if not statistics:
        elements.append(Paragraph("No sensor statistics available for the selected scope.", normal_style))
    else:
        stat_headers = ["Device Code", "Sensor Code", "Sensor Name", "Unit", "Count", "Min", "Max", "Average", "Latest Value"]
        stat_rows = [[Paragraph(h, header_style) for h in stat_headers]]
        for s in statistics:
            stat_rows.append([Paragraph(str(s.get(h, "")), cell_style) for h in stat_headers])
        stat_table = Table(stat_rows, repeatRows=1)
        stat_table.setStyle(_table_style())
        elements.append(stat_table)

    elements.append(Spacer(1, 12))

    # Numeric Charts (2 per row)
    series_map: Dict[tuple[str, str], tuple[List[float], str]] = {}
    for row in readings:
        val = row.get("Calibrated Value")
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        key = (str(row.get("Device Code", "")), str(row.get("Sensor Code", "")))
        unit = str(row.get("Unit") or "")
        vals, existing_unit = series_map.get(key, ([], unit))
        vals.append(float(val))
        series_map[key] = (vals, existing_unit or unit)

    if series_map:
        elements.append(Paragraph("Telemetry Trend Charts", h2_style))
        drawings = [
            _build_sensor_chart(f"{dev} — {sensor}", vals, unit)
            for (dev, sensor), (vals, unit) in list(series_map.items())[:8]
        ]
        chart_grid = [drawings[i : i + 2] for i in range(0, len(drawings), 2)]
        chart_table = Table(chart_grid)
        elements.append(chart_table)
        elements.append(Spacer(1, 12))

    # Readings Detail Table with explicit limit notice
    elements.append(Paragraph("Telemetry Readings", h2_style))
    if len(readings) > MAX_PDF_DETAIL_ROWS:
        elements.append(
            Paragraph(
                f"<b>PDF Detail Limit Notice:</b> Displaying first {MAX_PDF_DETAIL_ROWS} of {len(readings)} "
                "telemetry readings. Export Excel (.xlsx) or CSV for the complete un-truncated history.",
                normal_style,
            )
        )
        elements.append(Spacer(1, 6))

    if not readings:
        elements.append(Paragraph("No telemetry readings available for the selected filters.", normal_style))
    else:
        detail_headers = [
            "Timestamp",
            "Device Code",
            "Sensor Code",
            "Sensor Name",
            "Unit",
            "Raw Value",
            "Calibrated Value",
        ]
        detail_rows = [[Paragraph(h, header_style) for h in detail_headers]]
        for row in readings[:MAX_PDF_DETAIL_ROWS]:
            detail_rows.append([Paragraph(str(row.get(h, "")), cell_style) for h in detail_headers])
        detail_table = Table(detail_rows, repeatRows=1)
        detail_table.setStyle(_table_style())
        elements.append(detail_table)

    doc.build(elements)
    return pdf_buffer.getvalue()
