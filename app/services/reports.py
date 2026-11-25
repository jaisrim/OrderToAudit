import csv
import io
from datetime import date, timedelta
from decimal import Decimal
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from app.models import (
    CreditNote,
    Customer,
    Invoice,
    Payment,
    Product,
    ProductionRun,
    Purchase,
    RawMaterial,
    StockMovement,
    round_money,
    round_qty,
    to_decimal,
)


def default_date_range() -> tuple[date, date]:
    today = date.today()
    start = today.replace(day=1)
    return start, today


def get_sales_register(start_date: date, end_date: date, customer_id: int | None = None) -> dict:
    q = Invoice.query.filter(
        Invoice.invoice_date >= start_date,
        Invoice.invoice_date <= end_date,
    )
    if customer_id:
        q = q.filter(Invoice.customer_id == customer_id)
    invoices = q.order_by(Invoice.invoice_date.desc(), Invoice.id.desc()).all()

    active_invoices = [inv for inv in invoices if inv.status != "cancelled"]

    by_customer: dict[str, dict] = {}
    by_product: dict[str, dict] = {}

    for inv in active_invoices:
        c_key = inv.customer.name
        if c_key not in by_customer:
            by_customer[c_key] = {
                "customer_name": c_key,
                "state": inv.customer.state,
                "invoice_count": 0,
                "taxable": Decimal("0.00"),
                "tax": Decimal("0.00"),
                "total": Decimal("0.00"),
                "paid": Decimal("0.00"),
                "outstanding": Decimal("0.00"),
            }
        entry = by_customer[c_key]
        entry["invoice_count"] += 1
        entry["taxable"] += inv.taxable_value
        entry["tax"] += inv.cgst_amount + inv.sgst_amount + inv.igst_amount
        entry["total"] += inv.total_amount
        entry["paid"] += inv.paid_amount
        entry["outstanding"] += inv.outstanding_amount

        for item in inv.items:
            p_key = item.product.name
            if p_key not in by_product:
                by_product[p_key] = {
                    "sku": item.product.sku,
                    "product_name": p_key,
                    "qty": Decimal("0.000"),
                    "taxable": Decimal("0.00"),
                    "gst": Decimal("0.00"),
                    "total": Decimal("0.00"),
                }
            pe = by_product[p_key]
            pe["qty"] += item.quantity
            pe["taxable"] += item.taxable_value
            pe["gst"] += item.cgst_amount + item.sgst_amount + item.igst_amount
            pe["total"] += item.line_total

    totals = {
        "taxable": round_money(sum((i.taxable_value for i in active_invoices), Decimal("0.00"))),
        "cgst": round_money(sum((i.cgst_amount for i in active_invoices), Decimal("0.00"))),
        "sgst": round_money(sum((i.sgst_amount for i in active_invoices), Decimal("0.00"))),
        "igst": round_money(sum((i.igst_amount for i in active_invoices), Decimal("0.00"))),
        "total": round_money(sum((i.total_amount for i in active_invoices), Decimal("0.00"))),
        "paid": round_money(sum((i.paid_amount for i in active_invoices), Decimal("0.00"))),
        "outstanding": round_money(
            sum((i.outstanding_amount for i in active_invoices), Decimal("0.00"))
        ),
    }

    return {
        "invoices": invoices,
        "by_customer": list(by_customer.values()),
        "by_product": list(by_product.values()),
        "totals": totals,
    }


def get_gst_summary(start_date: date, end_date: date) -> dict:
    """Summarize outward GST supplies in GSTR-1 / GSTR-3B structure."""
    invoices = (
        Invoice.query.filter(
            Invoice.invoice_date >= start_date,
            Invoice.invoice_date <= end_date,
            Invoice.status != "cancelled",
        )
        .order_by(Invoice.invoice_date, Invoice.id)
        .all()
    )
    credit_notes = (
        CreditNote.query.filter(
            CreditNote.issue_date >= start_date,
            CreditNote.issue_date <= end_date,
        )
        .order_by(CreditNote.issue_date, CreditNote.id)
        .all()
    )

    def _empty_bucket(label: str):
        return {
            "section": label,
            "count": 0,
            "taxable": Decimal("0.00"),
            "cgst": Decimal("0.00"),
            "sgst": Decimal("0.00"),
            "igst": Decimal("0.00"),
            "total": Decimal("0.00"),
        }

    b2b = _empty_bucket("B2B Supplies (Registered GSTIN)")
    b2c = _empty_bucket("B2C Supplies (Unregistered)")
    intra = _empty_bucket("Intra-State (CGST + SGST)")
    inter = _empty_bucket("Inter-State (IGST)")

    for inv in invoices:
        target = b2b if (inv.customer.gstin and inv.customer.gstin.strip()) else b2c
        supply = inter if inv.is_inter_state else intra
        for b in (target, supply):
            b["count"] += 1
            b["taxable"] += inv.taxable_value
            b["cgst"] += inv.cgst_amount
            b["sgst"] += inv.sgst_amount
            b["igst"] += inv.igst_amount
            b["total"] += inv.total_amount

    cn_bucket = _empty_bucket("Less: Credit Notes Issued")
    for cn in credit_notes:
        cn_bucket["count"] += 1
        cn_bucket["taxable"] += cn.taxable_value
        cn_bucket["cgst"] += cn.cgst_amount
        cn_bucket["sgst"] += cn.sgst_amount
        cn_bucket["igst"] += cn.igst_amount
        cn_bucket["total"] += cn.total_amount

    net_taxable = round_money(intra["taxable"] + inter["taxable"] - cn_bucket["taxable"])
    net_cgst = round_money(intra["cgst"] + inter["cgst"] - cn_bucket["cgst"])
    net_sgst = round_money(intra["sgst"] + inter["sgst"] - cn_bucket["sgst"])
    net_igst = round_money(intra["igst"] + inter["igst"] - cn_bucket["igst"])
    net_total_tax = round_money(net_cgst + net_sgst + net_igst)

    # HSN-wise summary (GSTR-1 Table 12)
    hsn_map: dict[str, dict] = {}
    for inv in invoices:
        for item in inv.items:
            key = f"{item.hsn_code}|{item.gst_rate}"
            if key not in hsn_map:
                hsn_map[key] = {
                    "hsn_code": item.hsn_code,
                    "gst_rate": item.gst_rate,
                    "qty": Decimal("0.000"),
                    "taxable": Decimal("0.00"),
                    "cgst": Decimal("0.00"),
                    "sgst": Decimal("0.00"),
                    "igst": Decimal("0.00"),
                    "total": Decimal("0.00"),
                }
            h = hsn_map[key]
            h["qty"] += item.quantity
            h["taxable"] += item.taxable_value
            h["cgst"] += item.cgst_amount
            h["sgst"] += item.sgst_amount
            h["igst"] += item.igst_amount
            h["total"] += item.line_total

    return {
        "gstr1_sections": [b2b, b2c, cn_bucket],
        "gstr3b_sections": [intra, inter],
        "hsn_summary": list(hsn_map.values()),
        "net": {
            "taxable": net_taxable,
            "cgst": net_cgst,
            "sgst": net_sgst,
            "igst": net_igst,
            "total_tax": net_total_tax,
        },
        "invoices": invoices,
        "credit_notes": credit_notes,
    }


def get_purchase_register(start_date: date, end_date: date) -> dict:
    purchases = (
        Purchase.query.filter(
            Purchase.purchase_date >= start_date,
            Purchase.purchase_date <= end_date,
        )
        .order_by(Purchase.purchase_date.desc(), Purchase.id.desc())
        .all()
    )
    totals = {
        "subtotal": round_money(sum((p.subtotal for p in purchases), Decimal("0.00"))),
        "gst": round_money(sum((p.gst_amount for p in purchases), Decimal("0.00"))),
        "total": round_money(sum((p.total_amount for p in purchases), Decimal("0.00"))),
    }
    return {"purchases": purchases, "totals": totals}


def get_stock_summary_for_period(start_date: date, end_date: date) -> list[dict]:
    """Compute Opening + Receipts - Issues/Sales = Closing for every item."""
    rows = []

    def _summarize(item_type: str, item_id: int, code: str, name: str, category: str, unit: str, rate: Decimal):
        all_moves = StockMovement.query.filter_by(
            item_type=item_type,
            raw_material_id=item_id if item_type == "raw_material" else None,
            product_id=item_id if item_type == "product" else None,
        ).all()

        opening = Decimal("0.000")
        receipts = Decimal("0.000")
        issues = Decimal("0.000")

        for m in all_moves:
            if m.movement_date < start_date:
                opening += m.qty_delta
            elif start_date <= m.movement_date <= end_date:
                if m.movement_type == "OPENING":
                    opening += m.qty_delta
                elif m.qty_delta >= Decimal("0"):
                    receipts += m.qty_delta
                else:
                    issues += abs(m.qty_delta)

        closing = round_qty(opening + receipts - issues)
        rows.append(
            {
                "item_type": item_type,
                "category": category,
                "code": code,
                "name": name,
                "unit": unit,
                "opening": round_qty(opening),
                "receipts": round_qty(receipts),
                "issues": round_qty(issues),
                "closing": closing,
                "rate": rate,
                "closing_value": round_money(closing * rate),
            }
        )

    for rm in RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.material_type, RawMaterial.name):
        _summarize("raw_material", rm.id, rm.code, rm.name, rm.material_type, rm.unit, rm.current_avg_rate)

    for prod in Product.query.filter_by(is_active=True).order_by(Product.name):
        from app.services.stock import get_or_create_balance

        bal = get_or_create_balance("product", prod.id)
        _summarize("product", prod.id, prod.sku, prod.name, "finished_goods", prod.unit, bal.avg_unit_cost)

    return rows


def get_production_report(start_date: date, end_date: date) -> dict:
    runs = (
        ProductionRun.query.filter(
            ProductionRun.run_date >= start_date,
            ProductionRun.run_date <= end_date,
        )
        .order_by(ProductionRun.run_date.desc(), ProductionRun.id.desc())
        .all()
    )
    completed = [r for r in runs if r.status == "completed"]
    totals = {
        "runs": len(runs),
        "completed": len(completed),
        "expected_qty": round_qty(sum((r.expected_output_qty for r in completed), Decimal("0.000"))),
        "actual_qty": round_qty(sum((r.actual_good_qty for r in completed), Decimal("0.000"))),
        "material_cost": round_money(sum((r.material_cost for r in completed), Decimal("0.00"))),
        "overhead_cost": round_money(sum((r.overhead_cost for r in completed), Decimal("0.00"))),
        "total_cost": round_money(sum((r.total_cost for r in completed), Decimal("0.00"))),
        "flagged_runs": sum(
            1
            for r in completed
            if r.is_yield_flagged or any(mc.is_variance_flagged for mc in r.consumptions)
        ),
    }
    return {"runs": runs, "totals": totals}


def get_receivables_ageing(as_of_date: date | None = None) -> dict:
    ref_date = as_of_date or date.today()
    open_invoices = (
        Invoice.query.filter(Invoice.status.in_(["unpaid", "partial"]))
        .order_by(Invoice.invoice_date)
        .all()
    )

    by_customer: dict[int, dict] = {}
    totals = {
        "b0_30": Decimal("0.00"),
        "b31_60": Decimal("0.00"),
        "b61_90": Decimal("0.00"),
        "b90_plus": Decimal("0.00"),
        "total": Decimal("0.00"),
    }

    for inv in open_invoices:
        outstanding = inv.outstanding_amount
        if outstanding <= Decimal("0.00"):
            continue
        age_days = (ref_date - inv.invoice_date).days
        if inv.customer_id not in by_customer:
            by_customer[inv.customer_id] = {
                "customer": inv.customer,
                "b0_30": Decimal("0.00"),
                "b31_60": Decimal("0.00"),
                "b61_90": Decimal("0.00"),
                "b90_plus": Decimal("0.00"),
                "total": Decimal("0.00"),
                "invoices": [],
            }
        entry = by_customer[inv.customer_id]
        entry["invoices"].append({"invoice": inv, "age_days": age_days, "outstanding": outstanding})
        if age_days <= 30:
            bucket = "b0_30"
        elif age_days <= 60:
            bucket = "b31_60"
        elif age_days <= 90:
            bucket = "b61_90"
        else:
            bucket = "b90_plus"
        entry[bucket] = round_money(entry[bucket] + outstanding)
        entry["total"] = round_money(entry["total"] + outstanding)
        totals[bucket] = round_money(totals[bucket] + outstanding)
        totals["total"] = round_money(totals["total"] + outstanding)

    payments = Payment.query.order_by(Payment.payment_date.desc(), Payment.id.desc()).limit(50).all()
    return {
        "as_of_date": ref_date,
        "customers": list(by_customer.values()),
        "totals": totals,
        "recent_payments": payments,
    }


def to_csv_bytes(headers: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([str(v) if v is not None else "" for v in r])
    return buf.getvalue().encode("utf-8-sig")


def to_excel_bytes(sheet_name: str, headers: list[str], rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]
    ws.append(headers)
    header_fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font

    for r in rows:
        clean = [float(v) if isinstance(v, Decimal) else (str(v) if isinstance(v, date) else v) for v in r]
        ws.append(clean)

    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 12), 40)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_tally_xml_bytes(invoices: list[Invoice], company_name: str) -> bytes:
    """Export sales invoices in a TallyPrime-compatible Voucher XML envelope."""
    vouchers = []
    for inv in invoices:
        if inv.status == "cancelled":
            continue
        dt_str = inv.invoice_date.strftime("%Y%m%d")
        party = escape(inv.customer.name)
        inv_no = escape(inv.invoice_no)
        lines = [
            f"""      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <VOUCHER VCHTYPE="Sales" ACTION="Create">
          <DATE>{dt_str}</DATE>
          <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
          <VOUCHERNUMBER>{inv_no}</VOUCHERNUMBER>
          <PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>
          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>{party}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
            <AMOUNT>-{inv.total_amount}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>
          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>Sales - GST</LEDGERNAME>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <AMOUNT>{inv.taxable_value}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>"""
        ]
        if inv.cgst_amount > Decimal("0.00"):
            lines.append(
                f"""          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>Output CGST</LEDGERNAME>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <AMOUNT>{inv.cgst_amount}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>
          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>Output SGST</LEDGERNAME>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <AMOUNT>{inv.sgst_amount}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>"""
            )
        if inv.igst_amount > Decimal("0.00"):
            lines.append(
                f"""          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>Output IGST</LEDGERNAME>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <AMOUNT>{inv.igst_amount}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>"""
            )
        lines.append("        </VOUCHER>\n      </TALLYMESSAGE>")
        vouchers.append("\n".join(lines))

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>Import Data</TALLYREQUEST>
  </HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>Vouchers</REPORTNAME>
        <STATICVARIABLES>
          <SVCURRENTCOMPANY>{escape(company_name)}</SVCURRENTCOMPANY>
        </STATICVARIABLES>
      </REQUESTDESC>
      <REQUESTDATA>
{chr(10).join(vouchers)}
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>
"""
    return xml.encode("utf-8")
