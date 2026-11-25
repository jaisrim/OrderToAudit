from datetime import date
from decimal import Decimal

from app.extensions import db
from app.models import (
    Purchase,
    PurchaseItem,
    RawMaterial,
    round_money,
    round_qty,
    round_rate,
    to_decimal,
)
from app.services.audit import record_audit
from app.services.sequences import next_doc_number
from app.services.stock import get_or_create_balance, record_movement
from app.services.units import convert_qty


def create_purchase(
    supplier_id: int,
    items_data: list[dict],
    purchase_date: date | None = None,
    supplier_invoice_no: str = "",
    notes: str = "",
    user=None,
) -> Purchase:
    """Record a raw-material purchase, update WAC rates, and append StockMovement ledger."""
    if not items_data:
        raise ValueError("At least one purchase item is required.")

    p_date = purchase_date or date.today()
    purchase = Purchase(
        purchase_no=next_doc_number(Purchase, "purchase_no", "PUR", p_date),
        supplier_id=supplier_id,
        purchase_date=p_date,
        supplier_invoice_no=supplier_invoice_no.strip(),
        notes=notes.strip(),
        created_by_id=user.id if user else 1,
    )
    db.session.add(purchase)
    db.session.flush()

    subtotal = Decimal("0.00")
    total_gst = Decimal("0.00")

    for row in items_data:
        rm = db.session.get(RawMaterial, int(row["raw_material_id"]))
        if not rm:
            raise ValueError(f"Raw material #{row['raw_material_id']} not found.")

        qty_input = round_qty(row["quantity"])
        if qty_input <= Decimal("0"):
            raise ValueError(f"Purchase quantity for {rm.name} must be positive.")

        unit_input = row.get("unit") or rm.unit
        unit_price = round_rate(row["unit_price"])
        if unit_price < Decimal("0"):
            raise ValueError(f"Unit price for {rm.name} cannot be negative.")

        gst_rate = round_money(row.get("gst_rate", "0.00"))

        # Convert quantity to raw material's canonical stock unit
        base_qty = convert_qty(qty_input, unit_input, rm.unit)
        # Compute effective price per canonical unit when entered in sub-unit
        factor = base_qty / qty_input if qty_input > 0 else Decimal("1")
        base_unit_price = round_rate(unit_price / factor) if factor > 0 else unit_price

        line_sub = round_money(base_qty * base_unit_price)
        line_gst = round_money(line_sub * gst_rate / Decimal("100"))
        line_tot = round_money(line_sub + line_gst)

        p_item = PurchaseItem(
            purchase_id=purchase.id,
            raw_material_id=rm.id,
            quantity=base_qty,
            unit=rm.unit,
            unit_price=base_unit_price,
            gst_rate=gst_rate,
            line_subtotal=line_sub,
            line_gst=line_gst,
            line_total=line_tot,
        )
        db.session.add(p_item)

        # Weighted Average Cost (WAC) valuation update
        bal = get_or_create_balance("raw_material", rm.id)
        old_qty = to_decimal(bal.current_qty)
        old_cost = to_decimal(bal.avg_unit_cost)
        new_total_qty = old_qty + base_qty
        if new_total_qty > Decimal("0"):
            new_wac = round_rate(
                (old_qty * old_cost + base_qty * base_unit_price) / new_total_qty
            )
        else:
            new_wac = base_unit_price

        bal.avg_unit_cost = new_wac
        rm.current_avg_rate = new_wac

        record_movement(
            item_type="raw_material",
            item_id=rm.id,
            movement_type="PURCHASE_IN",
            qty_delta=base_qty,
            unit=rm.unit,
            unit_cost=base_unit_price,
            source_type="Purchase",
            source_id=purchase.id,
            source_ref=purchase.purchase_no,
            movement_date=p_date,
            notes=f"Purchase from supplier #{supplier_id}",
            user=user,
        )

        subtotal = round_money(subtotal + line_sub)
        total_gst = round_money(total_gst + line_gst)

    purchase.subtotal = subtotal
    purchase.gst_amount = total_gst
    purchase.total_amount = round_money(subtotal + total_gst)

    record_audit(
        action="CREATE",
        entity_type="Purchase",
        entity_id=purchase.id,
        entity_ref=purchase.purchase_no,
        details=f"Recorded purchase {purchase.purchase_no} total ₹{purchase.total_amount}",
        new_values={"total_amount": str(purchase.total_amount)},
        user=user,
    )
    db.session.commit()
    return purchase
