from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.decorators import roles_required
from app.extensions import db
from app.models import Customer, Product, SalesOrder
from app.services.billing import generate_gst_invoice, record_dispatch
from app.services.sales import (
    approve_sales_order,
    create_sales_order,
    get_order_stock_summary,
    reject_sales_order,
)
from app.services.stock import get_current_qty

sales_bp = Blueprint("sales", __name__, url_prefix="/sales")


@sales_bp.route("/mobile", methods=["GET", "POST"])
@login_required
@roles_required("salesman", "admin")
def mobile_order():
    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.category, Product.name).all()
    stock_map = {p.id: get_current_qty("product", p.id) for p in products}

    if request.method == "POST":
        customer_id = request.form.get("customer_id", type=int)
        notes = request.form.get("notes", "")
        offline_id = request.form.get("client_offline_id", "").strip() or None
        prod_ids = request.form.getlist("product_id[]")
        qtys = request.form.getlist("quantity[]")
        units = request.form.getlist("unit[]")

        try:
            items_data = []
            for idx, (pid, qty) in enumerate(zip(prod_ids, qtys)):
                if pid and qty:
                    try:
                        qty_dec = Decimal(str(qty))
                    except InvalidOperation:
                        raise ValueError("Invalid quantity entered.")
                    if qty_dec > Decimal("0"):
                        items_data.append(
                            {
                                "product_id": int(pid),
                                "quantity": qty_dec,
                                "unit": units[idx] if idx < len(units) and units[idx] else "packet",
                            }
                        )

            order, _ = create_sales_order(
                customer_id=customer_id,
                salesman_id=current_user.id,
                items_data=items_data,
                order_date=date.today(),
                client_offline_id=offline_id,
                notes=notes,
                user=current_user,
            )
            flash(
                f"Order {order.order_no} submitted directly to Factory Admin (₹{order.total_amount})!",
                "success",
            )
            if current_user.has_role("salesman"):
                return redirect(url_for("sales.my_orders"))
            return redirect(url_for("sales.order_detail", order_id=order.id))
        except Exception as exc:
            db.session.rollback()
            flash(str(exc), "danger")

    return render_template(
        "sales/mobile_order.html",
        customers=customers,
        products=products,
        stock_map=stock_map,
    )


@sales_bp.route("/api/sync", methods=["POST"])
@login_required
@roles_required("salesman", "admin")
def sync_offline_orders():
    """Sync offline-queued mobile salesman orders idempotently."""
    payload = request.get_json(silent=True) or {}
    orders_in = payload.get("orders", [])
    synced = []
    errors = []

    for entry in orders_in:
        try:
            order, created = create_sales_order(
                customer_id=int(entry["customer_id"]),
                salesman_id=current_user.id,
                items_data=entry["items"],
                order_date=date.fromisoformat(entry["order_date"]) if entry.get("order_date") else date.today(),
                client_offline_id=entry.get("client_offline_id"),
                notes=entry.get("notes", ""),
                user=current_user,
            )
            synced.append(
                {
                    "client_offline_id": entry.get("client_offline_id"),
                    "order_no": order.order_no,
                    "created": created,
                }
            )
        except Exception as exc:
            db.session.rollback()
            errors.append({"client_offline_id": entry.get("client_offline_id"), "error": str(exc)})

    return jsonify({"synced": synced, "errors": errors})


@sales_bp.route("/my-orders")
@login_required
@roles_required("salesman", "admin")
def my_orders():
    orders = (
        SalesOrder.query.filter_by(salesman_id=current_user.id)
        .order_by(SalesOrder.order_date.desc(), SalesOrder.id.desc())
        .all()
    )
    customer_totals: dict[str, Decimal] = {}
    for o in orders:
        if o.status != "rejected" and o.status != "cancelled":
            cname = o.customer.name
            customer_totals[cname] = customer_totals.get(cname, Decimal("0.00")) + o.total_amount
    return render_template("sales/my_orders.html", orders=orders, customer_totals=customer_totals)


@sales_bp.route("/orders")
@login_required
@roles_required("admin", "owner", "accountant")
def order_queue():
    status = request.args.get("status", "")
    q = SalesOrder.query
    if status:
        q = q.filter(SalesOrder.status == status)
    orders = q.order_by(SalesOrder.order_date.desc(), SalesOrder.id.desc()).all()
    stock_flags = {o.id: get_order_stock_summary(o)["all_sufficient"] for o in orders}
    return render_template(
        "sales/queue.html", orders=orders, status=status, stock_flags=stock_flags
    )


@sales_bp.route("/orders/<int:order_id>", methods=["GET", "POST"])
@login_required
@roles_required("admin", "owner", "accountant", "salesman")
def order_detail(order_id: int):
    order = db.get_or_404(SalesOrder, order_id)
    if current_user.has_role("salesman") and order.salesman_id != current_user.id:
        abort(403)

    if request.method == "POST":
        if not current_user.has_role("admin"):
            abort(403)

        action = request.form.get("action", "")
        try:
            if action == "approve":
                updates = {}
                for item in order.items:
                    q_val = request.form.get(f"qty_{item.id}")
                    p_val = request.form.get(f"price_{item.id}")
                    if q_val is not None or p_val is not None:
                        updates[item.id] = {
                            "quantity": q_val if q_val is not None else item.quantity,
                            "unit_price": p_val if p_val is not None else item.unit_price,
                        }
                approve_sales_order(order.id, current_user, item_updates=updates)
                flash(f"Order {order.order_no} verified and approved!", "success")
            elif action == "reject":
                reason = request.form.get("rejection_reason", "")
                reject_sales_order(order.id, reason, current_user)
                flash(f"Order {order.order_no} rejected.", "warning")
            elif action == "invoice":
                inv = generate_gst_invoice(order.id, current_user)
                flash(f"GST Invoice {inv.invoice_no} generated!", "success")
                return redirect(url_for("billing.invoice_detail", invoice_id=inv.id))
            elif action == "dispatch":
                if not order.invoice:
                    flash("Generate GST invoice before dispatch.", "danger")
                else:
                    dsp = record_dispatch(
                        order.invoice.id,
                        current_user,
                        vehicle_no=request.form.get("vehicle_no", ""),
                        driver_name=request.form.get("driver_name", ""),
                    )
                    flash(
                        f"Dispatched via {dsp.dispatch_no}. Finished goods stock reduced.",
                        "success",
                    )
        except Exception as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("sales.order_detail", order_id=order.id))

    summary = get_order_stock_summary(order)
    return render_template("sales/detail.html", order=order, summary=summary)
