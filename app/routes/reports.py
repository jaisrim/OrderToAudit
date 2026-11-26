from datetime import date

from flask import Blueprint, Response, current_app, render_template, request
from flask_login import login_required

from app.decorators import roles_required
from app.models import AuditLog, ProductionRun, round_money
from app.services.pdf_service import build_report_pdf
from app.services.reports import (
    default_date_range,
    get_gst_summary,
    get_production_report,
    get_purchase_register,
    get_receivables_ageing,
    get_sales_register,
    get_stock_summary_for_period,
    to_csv_bytes,
    to_excel_bytes,
    to_tally_xml_bytes,
)

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


def _parse_dates() -> tuple[date, date]:
    d_start, d_end = default_date_range()
    s_str = request.args.get("start_date", "")
    e_str = request.args.get("end_date", "")
    try:
        start = date.fromisoformat(s_str) if s_str else d_start
    except ValueError:
        start = d_start
    try:
        end = date.fromisoformat(e_str) if e_str else d_end
    except ValueError:
        end = d_end
    return start, end


def _export_response(export_fmt: str, base_name: str, title: str, subtitle: str, headers: list[str], rows: list[list], summary_pairs=None):
    if export_fmt == "csv":
        return Response(
            to_csv_bytes(headers, rows),
            mimetype="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.csv"'},
        )
    if export_fmt == "xlsx":
        return Response(
            to_excel_bytes(title, headers, rows),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.xlsx"'},
        )
    if export_fmt == "pdf":
        return Response(
            build_report_pdf(title, subtitle, headers, rows, summary_pairs=summary_pairs),
            mimetype="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.pdf"'},
        )
    return None


@reports_bp.route("/")
@login_required
@roles_required("accountant", "owner", "admin")
def index():
    start_date, end_date = _parse_dates()
    sales = get_sales_register(start_date, end_date)
    gst = get_gst_summary(start_date, end_date)
    purchases = get_purchase_register(start_date, end_date)
    prod = get_production_report(start_date, end_date)
    recv = get_receivables_ageing(end_date)
    return render_template(
        "reports/index.html",
        start_date=start_date,
        end_date=end_date,
        sales=sales,
        gst=gst,
        purchases=purchases,
        prod=prod,
        recv=recv,
    )


@reports_bp.route("/sales")
@login_required
@roles_required("accountant", "owner", "admin")
def sales_register():
    start_date, end_date = _parse_dates()
    data = get_sales_register(start_date, end_date)
    export_fmt = request.args.get("export", "")

    if export_fmt == "tally":
        xml = to_tally_xml_bytes(data["invoices"], current_app.config["FACTORY_NAME"])
        return Response(
            xml,
            mimetype="application/xml",
            headers={"Content-Disposition": 'attachment; filename="tally_sales_vouchers.xml"'},
        )

    if export_fmt in ("csv", "xlsx", "pdf"):
        headers = [
            "Invoice No", "Date", "Customer", "State", "Type",
            "Taxable (Rs.)", "CGST", "SGST", "IGST", "Total (Rs.)", "Paid", "Outstanding", "Status",
        ]
        rows = [
            [
                inv.invoice_no, inv.invoice_date, inv.customer.name, inv.customer.state,
                "Inter-State" if inv.is_inter_state else "Intra-State",
                inv.taxable_value, inv.cgst_amount, inv.sgst_amount, inv.igst_amount,
                inv.total_amount, inv.paid_amount, inv.outstanding_amount, inv.status.upper(),
            ]
            for inv in data["invoices"]
        ]
        summary = [
            ("Total Taxable", f"Rs. {data['totals']['taxable']}"),
            ("Total Invoice Value", f"Rs. {data['totals']['total']}"),
            ("Outstanding", f"Rs. {data['totals']['outstanding']}"),
        ]
        return _export_response(
            export_fmt, "sales_register", "Sales Register",
            f"Period: {start_date} to {end_date}", headers, rows, summary
        )

    return render_template(
        "reports/sales_register.html", data=data, start_date=start_date, end_date=end_date
    )


@reports_bp.route("/gst")
@login_required
@roles_required("accountant", "owner", "admin")
def gst_summary():
    start_date, end_date = _parse_dates()
    data = get_gst_summary(start_date, end_date)
    export_fmt = request.args.get("export", "")
    if export_fmt in ("csv", "xlsx", "pdf"):
        headers = ["Section", "Docs", "Taxable (Rs.)", "CGST", "SGST", "IGST", "Total (Rs.)"]
        rows = [
            [s["section"], s["count"], s["taxable"], s["cgst"], s["sgst"], s["igst"], s["total"]]
            for s in (data["gstr1_sections"] + data["gstr3b_sections"])
        ]
        summary = [
            ("Net Taxable", f"Rs. {data['net']['taxable']}"),
            ("Net CGST", f"Rs. {data['net']['cgst']}"),
            ("Net SGST", f"Rs. {data['net']['sgst']}"),
            ("Net IGST", f"Rs. {data['net']['igst']}"),
            ("Net Tax Liability", f"Rs. {data['net']['total_tax']}"),
        ]
        return _export_response(
            export_fmt, "gst_summary", "GST Outward Supplies Summary (GSTR-1 / GSTR-3B)",
            f"Period: {start_date} to {end_date}", headers, rows, summary
        )

    return render_template(
        "reports/gst_summary.html", data=data, start_date=start_date, end_date=end_date
    )


@reports_bp.route("/purchases")
@login_required
@roles_required("accountant", "owner", "admin")
def purchase_register():
    start_date, end_date = _parse_dates()
    data = get_purchase_register(start_date, end_date)
    export_fmt = request.args.get("export", "")
    if export_fmt in ("csv", "xlsx", "pdf"):
        headers = ["Purchase No", "Date", "Supplier", "Supplier Inv", "Subtotal (Rs.)", "GST", "Total (Rs.)"]
        rows = [
            [p.purchase_no, p.purchase_date, p.supplier.name, p.supplier_invoice_no, p.subtotal, p.gst_amount, p.total_amount]
            for p in data["purchases"]
        ]
        return _export_response(
            export_fmt, "purchase_register", "Purchase Register",
            f"Period: {start_date} to {end_date}", headers, rows
        )
    return render_template(
        "reports/purchase_register.html", data=data, start_date=start_date, end_date=end_date
    )


@reports_bp.route("/stock")
@login_required
@roles_required("accountant", "owner", "admin", "production")
def stock_report():
    start_date, end_date = _parse_dates()
    rows_data = get_stock_summary_for_period(start_date, end_date)
    export_fmt = request.args.get("export", "")
    if export_fmt in ("csv", "xlsx", "pdf"):
        headers = ["Category", "Code", "Item Name", "Unit", "Opening", "Receipts", "Issues/Sales", "Closing", "Rate", "Closing Value (Rs.)"]
        rows = [
            [r["category"], r["code"], r["name"], r["unit"], r["opening"], r["receipts"], r["issues"], r["closing"], r["rate"], r["closing_value"]]
            for r in rows_data
        ]
        return _export_response(
            export_fmt, "stock_summary", "Stock Summary Report",
            f"Period: {start_date} to {end_date}", headers, rows
        )
    return render_template(
        "reports/stock_report.html", rows=rows_data, start_date=start_date, end_date=end_date
    )


@reports_bp.route("/production")
@login_required
@roles_required("accountant", "owner", "admin", "production")
def production_report():
    start_date, end_date = _parse_dates()
    data = get_production_report(start_date, end_date)
    export_fmt = request.args.get("export", "")
    if export_fmt in ("csv", "xlsx", "pdf"):
        headers = ["Run No", "Date", "Product", "Batch", "Expected", "Actual Good", "Yield Var %", "Material Cost", "Overhead", "Total Cost", "Cost/Pkt", "Status"]
        rows = [
            [r.run_no, r.run_date, r.product.name, r.batch_no, r.expected_output_qty, r.actual_good_qty, r.yield_variance_pct, r.material_cost, r.overhead_cost, r.total_cost, r.cost_per_packet, r.status]
            for r in data["runs"]
        ]
        return _export_response(
            export_fmt, "production_report", "Production & Variance Report",
            f"Period: {start_date} to {end_date}", headers, rows
        )
    return render_template(
        "reports/production_report.html", data=data, start_date=start_date, end_date=end_date
    )


@reports_bp.route("/costing")
@login_required
@roles_required("accountant", "owner", "admin", "production")
def costing_report():
    runs = (
        ProductionRun.query.filter_by(status="completed")
        .order_by(ProductionRun.run_date.desc(), ProductionRun.id.desc())
        .all()
    )
    export_fmt = request.args.get("export", "")
    if export_fmt in ("csv", "xlsx", "pdf"):
        headers = ["Run No", "Product", "Good Output", "Material Cost", "Overhead Cost", "Total Cost", "Cost/Pkt", "Selling Price", "Margin/Pkt"]
        rows = []
        for r in runs:
            margin = r.product.selling_price - r.cost_per_packet
            rows.append([r.run_no, r.product.name, r.actual_good_qty, r.material_cost, r.overhead_cost, r.total_cost, round_money(r.cost_per_packet), r.product.selling_price, round_money(margin)])
        return _export_response(
            export_fmt, "cost_per_packet", "Cost Per Packet & Margin Analysis",
            "Valuation: Weighted Average Cost (WAC); Overheads: Direct Run Attribution", headers, rows
        )
    return render_template("reports/costing.html", runs=runs)


@reports_bp.route("/receivables")
@login_required
@roles_required("accountant", "owner", "admin")
def receivables_report():
    as_of_str = request.args.get("as_of_date", "")
    try:
        as_of = date.fromisoformat(as_of_str) if as_of_str else date.today()
    except ValueError:
        as_of = date.today()
    data = get_receivables_ageing(as_of)
    export_fmt = request.args.get("export", "")
    if export_fmt in ("csv", "xlsx", "pdf"):
        headers = ["Customer", "State", "0-30 Days", "31-60 Days", "61-90 Days", "90+ Days", "Total Outstanding (Rs.)"]
        rows = [
            [c["customer"].name, c["customer"].state, c["b0_30"], c["b31_60"], c["b61_90"], c["b90_plus"], c["total"]]
            for c in data["customers"]
        ]
        return _export_response(
            export_fmt, "receivables_ageing", "Receivables & Ageing Report",
            f"As of: {as_of}", headers, rows
        )
    return render_template("reports/receivables.html", data=data, as_of_date=as_of)


@reports_bp.route("/audit-log")
@login_required
@roles_required("accountant", "owner", "admin")
def audit_log():
    logs = AuditLog.query.order_by(AuditLog.id.desc()).limit(200).all()
    return render_template("reports/audit_log.html", logs=logs)
