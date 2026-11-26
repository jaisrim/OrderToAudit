import math
from datetime import date
from decimal import Decimal

from app.extensions import db
from app.models import (
    Customer,
    Product,
    SalesOrder,
    SalesOrderItem,
    round_money,
    round_qty,
    to_decimal,
    utcnow,
)
from app.services.audit import record_audit
from app.services.billing import is_customer_inter_state
from app.services.sequences import next_doc_number
from app.services.stock import InsufficientStockError, get_current_qty
from app.services.units import convert_qty


def create_sales_order(
    customer_id: int,
    salesman_id: int,
    items_data: list[dict],
    order_date: date | None = None,
    client_offline_id: str | None = None,
    notes: str = "",
    user=None,
) -> tuple[SalesOrder, bool]:
    """Create a sales order from mobile or desktop entry.

    Returns (order, created_new) for idempotent offline sync support.
    """
    if client_offline_id:
        existing = SalesOrder.query.filter_by(client_offline_id=client_offline_id).first()
        if existing:
            return existing, False

    if not items_data:
        raise ValueError("At least one product line item is required.")

    customer = db.session.get(Customer, customer_id)
    if not customer:
        raise ValueError("Customer not found.")

    o_date = order_date or date.today()
    order = SalesOrder(
        order_no=next_doc_number(SalesOrder, "order_no", "SO", o_date),
        customer_id=customer.id,
        salesman_id=salesman_id,
        order_date=o_date,
        status="submitted",
        client_offline_id=client_offline_id or None,
        notes=notes.strip(),
    )
    db.session.add(order)
    db.session.flush()

    subtotal = Decimal("0.00")
    gst_total = Decimal("0.00")

    for row in items_data:
        product = db.session.get(Product, int(row["product_id"]))
        if not product:
            raise ValueError(f"Product #{row['product_id']} not found.")
        qty_raw = to_decimal(row["quantity"])
        if qty_raw <= Decimal("0"):
            raise ValueError(f"Quantity for {product.name} must be positive.")

        order_unit = row.get("unit") or product.unit
        qty = convert_qty(
            qty_raw,
            order_unit,
            product.unit,
            packets_per_carton=product.packets_per_carton,
            pack_weight_grams=product.pack_weight_grams,
        )
        if qty <= Decimal("0"):
            raise ValueError(f"Quantity for {product.name} must be positive.")

        unit_price = round_money(row.get("unit_price") or product.selling_price)
        gst_rate = round_money(product.gst_rate)
        line_taxable = round_money(qty * unit_price)
        line_gst = round_money(line_taxable * gst_rate / Decimal("100"))
        line_tot = round_money(line_taxable + line_gst)

        item = SalesOrderItem(
            sales_order_id=order.id,
            product_id=product.id,
            quantity=qty,
            unit_price=unit_price,
            gst_rate=gst_rate,
            line_taxable=line_taxable,
            line_gst=line_gst,
            line_total=line_tot,
        )
        db.session.add(item)
        subtotal = round_money(subtotal + line_taxable)
        gst_total = round_money(gst_total + line_gst)

    order.subtotal = subtotal
    order.gst_amount = gst_total
    order.total_amount = round_money(subtotal + gst_total)

    record_audit(
        action="CREATE",
        entity_type="SalesOrder",
        entity_id=order.id,
        entity_ref=order.order_no,
        details=f"Order {order.order_no} for {customer.name} total ₹{order.total_amount}",
        new_values={"total_amount": str(order.total_amount), "customer": customer.name},
        user=user,
    )
    db.session.commit()
    return order, True


def get_order_stock_summary(order: SalesOrder) -> dict:
    """Compute stock availability, shortages, and GST tax split preview for an order."""
    is_inter_state = is_customer_inter_state(order.customer)
    lines = []
    all_sufficient = True
    cgst_total = Decimal("0.00")
    sgst_total = Decimal("0.00")
    igst_total = Decimal("0.00")

    for item in order.items:
        avail = get_current_qty("product", item.product_id)
        req = round_qty(item.quantity)
        shortage = max(Decimal("0.000"), round_qty(req - avail))
        sufficient = avail >= req
        if not sufficient:
            all_sufficient = False

        taxable = to_decimal(item.line_taxable)
        rate = to_decimal(item.gst_rate)
        if is_inter_state:
            igst = round_money(taxable * rate / Decimal("100"))
            cgst = Decimal("0.00")
            sgst = Decimal("0.00")
        else:
            half = (rate / Decimal("2")).quantize(Decimal("0.01"))
            cgst = round_money(taxable * half / Decimal("100"))
            sgst = round_money(taxable * half / Decimal("100"))
            igst = Decimal("0.00")

        cgst_total = round_money(cgst_total + cgst)
        sgst_total = round_money(sgst_total + sgst)
        igst_total = round_money(igst_total + igst)

        lines.append(
            {
                "item": item,
                "product": item.product,
                "ordered_qty": req,
                "available_qty": avail,
                "shortage_qty": shortage,
                "is_sufficient": sufficient,
            }
        )

    return {
        "lines": lines,
        "all_sufficient": all_sufficient,
        "is_inter_state": is_inter_state,
        "tax_type": "IGST" if is_inter_state else "CGST + SGST",
        "taxable_value": to_decimal(order.subtotal),
        "cgst_amount": cgst_total,
        "sgst_amount": sgst_total,
        "igst_amount": igst_total,
        "grand_total": round_money(to_decimal(order.subtotal) + cgst_total + sgst_total + igst_total),
    }


def approve_sales_order(
    order_id: int,
    admin_user,
    item_updates: dict[int, dict] | None = None,
) -> SalesOrder:
    """Verify stock, optionally adjust quantities/prices, and approve an order."""
    order = db.session.get(SalesOrder, order_id)
    if not order:
        raise ValueError("Sales order not found.")
    if order.status != "submitted":
        raise ValueError(f"Only submitted orders can be approved (current: {order.status}).")

    if item_updates:
        subtotal = Decimal("0.00")
        gst_total = Decimal("0.00")
        for item in order.items:
            upd = item_updates.get(item.id)
            if upd:
                if "quantity" in upd:
                    new_qty = round_qty(upd["quantity"])
                    if new_qty <= Decimal("0"):
                        raise ValueError(f"Quantity for {item.product.name} must be positive.")
                    item.quantity = new_qty
                if "unit_price" in upd:
                    new_price = round_money(upd["unit_price"])
                    if new_price < Decimal("0"):
                        raise ValueError(f"Price for {item.product.name} cannot be negative.")
                    item.unit_price = new_price

            item.line_taxable = round_money(item.quantity * item.unit_price)
            item.line_gst = round_money(item.line_taxable * item.gst_rate / Decimal("100"))
            item.line_total = round_money(item.line_taxable + item.line_gst)
            subtotal = round_money(subtotal + item.line_taxable)
            gst_total = round_money(gst_total + item.line_gst)

        order.subtotal = subtotal
        order.gst_amount = gst_total
        order.total_amount = round_money(subtotal + gst_total)

    # Enforce finished-goods stock availability before approval
    for item in order.items:
        avail = get_current_qty("product", item.product_id)
        if avail < item.quantity:
            raise InsufficientStockError(
                item_name=item.product.name,
                available=avail,
                required=item.quantity,
                unit=item.product.unit,
            )

    order.status = "approved"
    order.approved_by_id = admin_user.id
    order.approved_at = utcnow()

    record_audit(
        action="APPROVE",
        entity_type="SalesOrder",
        entity_id=order.id,
        entity_ref=order.order_no,
        details=f"Approved {order.order_no} (₹{order.total_amount})",
        user=admin_user,
    )
    db.session.commit()
    return order


def reject_sales_order(order_id: int, reason: str, admin_user) -> SalesOrder:
    order = db.session.get(SalesOrder, order_id)
    if not order:
        raise ValueError("Sales order not found.")
    if order.status != "submitted":
        raise ValueError(f"Only submitted orders can be rejected (current: {order.status}).")
    if not reason or not reason.strip():
        raise ValueError("A rejection reason is required.")

    order.status = "rejected"
    order.rejection_reason = reason.strip()
    order.approved_by_id = admin_user.id
    order.approved_at = utcnow()

    record_audit(
        action="REJECT",
        entity_type="SalesOrder",
        entity_id=order.id,
        entity_ref=order.order_no,
        details=f"Rejected {order.order_no}: {order.rejection_reason}",
        user=admin_user,
    )
    db.session.commit()
    return order


def get_production_demand_plan() -> list[dict]:
    """Compute recommended production batches from pending submitted/approved orders."""
    pending_orders = SalesOrder.query.filter(
        SalesOrder.status.in_(["submitted", "approved"])
    ).all()
    demand_by_product: dict[int, Decimal] = {}
    for order in pending_orders:
        for item in order.items:
            demand_by_product[item.product_id] = (
                demand_by_product.get(item.product_id, Decimal("0.000")) + item.quantity
            )

    plan = []
    for product in Product.query.filter_by(is_active=True).order_by(Product.name).all():
        pending_qty = round_qty(demand_by_product.get(product.id, Decimal("0.000")))
        avail_qty = get_current_qty("product", product.id)
        shortfall = max(Decimal("0.000"), round_qty(pending_qty - avail_qty))
        bom = product.active_bom
        batch_yield = to_decimal(bom.expected_yield_packets) if bom else Decimal("0")
        suggested_batches = 0
        if shortfall > Decimal("0") and batch_yield > Decimal("0"):
            suggested_batches = int(math.ceil(shortfall / batch_yield))
        if pending_qty > Decimal("0") or shortfall > Decimal("0"):
            plan.append(
                {
                    "product": product,
                    "bom": bom,
                    "pending_demand": pending_qty,
                    "available_stock": avail_qty,
                    "shortfall": shortfall,
                    "batch_yield": batch_yield,
                    "suggested_batches": suggested_batches,
                }
            )
    return plan
