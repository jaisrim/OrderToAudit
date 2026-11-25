import io
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import Invoice


def build_invoice_pdf(invoice: Invoice, factory_cfg: dict) -> bytes:
    """Render a GST-compliant Tax Invoice PDF using ReportLab."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "InvTitle", parent=styles["Heading1"], fontSize=16, textColor=colors.HexColor("#1E3A5F"), spaceAfter=4
    )
    sub_style = ParagraphStyle("InvSub", parent=styles["Normal"], fontSize=9, leading=12)
    bold_style = ParagraphStyle("InvBold", parent=styles["Normal"], fontSize=9, leading=12)

    elements = []
    status_note = " (CANCELLED - CREDIT NOTE ISSUED)" if invoice.status == "cancelled" else ""
    elements.append(Paragraph(f"TAX INVOICE{status_note}", title_style))

    header_data = [
        [
            Paragraph(
                f"<b>{factory_cfg['FACTORY_NAME']}</b><br/>"
                f"{factory_cfg['FACTORY_ADDRESS']}<br/>"
                f"GSTIN: <b>{factory_cfg['FACTORY_GSTIN']}</b> | "
                f"State: {factory_cfg['FACTORY_STATE']} ({factory_cfg['FACTORY_STATE_CODE']})<br/>"
                f"Phone: {factory_cfg['FACTORY_PHONE']}",
                sub_style,
            ),
            Paragraph(
                f"<b>Invoice No:</b> {invoice.invoice_no}<br/>"
                f"<b>Financial Year:</b> {invoice.financial_year}<br/>"
                f"<b>Invoice Date:</b> {invoice.invoice_date.strftime('%d-%b-%Y')}<br/>"
                f"<b>Due Date:</b> {invoice.due_date.strftime('%d-%b-%Y')}<br/>"
                f"<b>Order Ref:</b> {invoice.sales_order.order_no}",
                sub_style,
            ),
        ]
    ]
    header_tbl = Table(header_data, colWidths=[105 * mm, 75 * mm])
    header_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("PADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    elements.append(header_tbl)
    elements.append(Spacer(1, 5 * mm))

    cust = invoice.customer
    supply_type = "Inter-State (IGST)" if invoice.is_inter_state else "Intra-State (CGST + SGST)"
    buyer_data = [
        [
            Paragraph(
                f"<b>Billed To:</b><br/>"
                f"<b>{cust.name}</b> ({cust.customer_type.title()})<br/>"
                f"{cust.address}, {cust.city}<br/>"
                f"State: {cust.state} (Code: {cust.state_code})<br/>"
                f"GSTIN: {cust.gstin or 'Unregistered'} | Phone: {cust.phone or '-'}",
                sub_style,
            ),
            Paragraph(
                f"<b>Place of Supply:</b> {invoice.place_of_supply_state} ({invoice.place_of_supply_code})<br/>"
                f"<b>Tax Regime:</b> {supply_type}<br/>"
                f"<b>Payment Status:</b> {invoice.status.upper()}<br/>"
                f"<b>Salesman:</b> {invoice.sales_order.salesman.full_name}",
                sub_style,
            ),
        ]
    ]
    buyer_tbl = Table(buyer_data, colWidths=[105 * mm, 75 * mm])
    buyer_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    elements.append(buyer_tbl)
    elements.append(Spacer(1, 5 * mm))

    # Items Table
    item_rows = [
        ["#", "Item / Description", "HSN", "Qty", "Rate (Rs.)", "Taxable", "CGST", "SGST", "IGST", "Total (Rs.)"]
    ]
    for idx, item in enumerate(invoice.items, start=1):
        item_rows.append(
            [
                str(idx),
                f"{item.product.name} ({item.product.sku})",
                item.hsn_code,
                f"{item.quantity:.0f} {item.product.unit}",
                f"{item.unit_price:.2f}",
                f"{item.taxable_value:.2f}",
                f"{item.cgst_amount:.2f}\n({item.cgst_rate}%)",
                f"{item.sgst_amount:.2f}\n({item.sgst_rate}%)",
                f"{item.igst_amount:.2f}\n({item.igst_rate}%)",
                f"{item.line_total:.2f}",
            ]
        )

    col_widths = [8 * mm, 42 * mm, 18 * mm, 16 * mm, 18 * mm, 18 * mm, 15 * mm, 15 * mm, 15 * mm, 20 * mm]
    items_tbl = Table(item_rows, colWidths=col_widths, repeatRows=1)
    items_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(items_tbl)
    elements.append(Spacer(1, 5 * mm))

    totals_rows = [
        ["Taxable Value", f"Rs. {invoice.taxable_value:.2f}"],
        ["CGST Total", f"Rs. {invoice.cgst_amount:.2f}"],
        ["SGST Total", f"Rs. {invoice.sgst_amount:.2f}"],
        ["IGST Total", f"Rs. {invoice.igst_amount:.2f}"],
        ["Invoice Grand Total", f"Rs. {invoice.total_amount:.2f}"],
        ["Amount Paid", f"Rs. {invoice.paid_amount:.2f}"],
        ["Balance Outstanding", f"Rs. {invoice.outstanding_amount:.2f}"],
    ]
    totals_tbl = Table(totals_rows, colWidths=[50 * mm, 35 * mm], hAlign="RIGHT")
    totals_tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("FONTNAME", (0, 4), (-1, 4), "Helvetica-Bold"),
                ("FONTNAME", (0, 6), (-1, 6), "Helvetica-Bold"),
                ("BACKGROUND", (0, 4), (-1, 4), colors.HexColor("#EFF6FF")),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(totals_tbl)
    elements.append(Spacer(1, 8 * mm))

    if invoice.credit_notes:
        cn = invoice.credit_notes[0]
        elements.append(
            Paragraph(
                f"<b>Credit Note Reference:</b> {cn.credit_note_no} dated {cn.issue_date.strftime('%d-%b-%Y')} "
                f"— Reason: {cn.reason} (Reversed Amount: Rs. {cn.total_amount:.2f})",
                bold_style,
            )
        )
        elements.append(Spacer(1, 4 * mm))

    elements.append(
        Paragraph(
            f"<i>Computer-generated GST Tax Invoice from Order-to-Audit ERP. "
            f"For {factory_cfg['FACTORY_NAME']}.</i>",
            sub_style,
        )
    )

    doc.build(elements)
    return buf.getvalue()


def build_report_pdf(
    title: str,
    subtitle: str,
    headers: list[str],
    rows: list[list],
    summary_pairs: list[tuple[str, str]] | None = None,
) -> bytes:
    """Render an auditor-ready tabular monthly report as a landscape PDF."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(title, styles["Heading2"]),
        Paragraph(subtitle, styles["Normal"]),
        Spacer(1, 4 * mm),
    ]

    if summary_pairs:
        sum_rows = [[k, v] for k, v in summary_pairs]
        stbl = Table(sum_rows, colWidths=[65 * mm, 55 * mm], hAlign="LEFT")
        stbl.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(stbl)
        elements.append(Spacer(1, 4 * mm))

    table_data = [headers] + [[str(c) if c is not None else "" for c in r] for r in rows]
    avail_width = 273 * mm
    col_w = avail_width / max(len(headers), 1)
    tbl = Table(table_data, colWidths=[col_w] * len(headers), repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)
    return buf.getvalue()
