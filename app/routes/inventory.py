from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.decorators import roles_required
from app.extensions import db
from app.models import Product, RawMaterial, StockMovement
from app.services.audit import record_audit
from app.services.stock import (
    get_low_stock_alerts,
    get_or_create_balance,
    reconcile_all_balances,
    record_movement,
)

inventory_bp = Blueprint("inventory", __name__, url_prefix="/inventory")


@inventory_bp.route("/")
@login_required
@roles_required("admin", "production", "owner", "accountant")
def summary():
    reconciled = reconcile_all_balances()
    raw_items = [r for r in reconciled if r["sub_type"] == "raw_material"]
    pkg_items = [r for r in reconciled if r["sub_type"] == "packaging"]
    fg_items = [r for r in reconciled if r["sub_type"] == "finished_goods"]
    all_reconciled = all(r["is_reconciled"] for r in reconciled)
    alerts = get_low_stock_alerts()

    # Batch/expiry snapshot for finished goods produced
    batch_movements = (
        StockMovement.query.filter(
            StockMovement.item_type == "product",
            StockMovement.batch_no.isnot(None),
            StockMovement.qty_delta > 0,
        )
        .order_by(StockMovement.expiry_date.asc(), StockMovement.id.desc())
        .limit(20)
        .all()
    )

    return render_template(
        "inventory/summary.html",
        raw_items=raw_items,
        pkg_items=pkg_items,
        fg_items=fg_items,
        all_reconciled=all_reconciled,
        alerts=alerts,
        batch_movements=batch_movements,
    )


@inventory_bp.route("/ledger")
@login_required
@roles_required("admin", "production", "owner", "accountant")
def ledger():
    item_filter = request.args.get("item", "")
    mtype = request.args.get("type", "")
    q = StockMovement.query
    if item_filter.startswith("rm_"):
        q = q.filter(
            StockMovement.item_type == "raw_material",
            StockMovement.raw_material_id == int(item_filter.split("_")[1]),
        )
    elif item_filter.startswith("fg_"):
        q = q.filter(
            StockMovement.item_type == "product",
            StockMovement.product_id == int(item_filter.split("_")[1]),
        )
    if mtype:
        q = q.filter(StockMovement.movement_type == mtype)

    movements = q.order_by(StockMovement.movement_date.desc(), StockMovement.id.desc()).limit(250).all()
    raw_materials = RawMaterial.query.order_by(RawMaterial.name).all()
    products = Product.query.order_by(Product.name).all()
    reconciled = reconcile_all_balances()

    return render_template(
        "inventory/ledger.html",
        movements=movements,
        raw_materials=raw_materials,
        products=products,
        item_filter=item_filter,
        mtype=mtype,
        reconciled=reconciled,
    )


@inventory_bp.route("/adjust", methods=["GET", "POST"])
@login_required
@roles_required("admin")
def adjust():
    raw_materials = RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.name).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name).all()

    if request.method == "POST":
        target = request.form.get("target", "")
        qty_delta = request.form.get("qty_delta", "0")
        reason = request.form.get("reason", "").strip()
        if not target or not reason or "_" not in target:
            flash("Valid item and adjustment reason are required.", "danger")
            return redirect(url_for("inventory.adjust"))

        kind, item_id_str = target.split("_", 1)
        if kind not in ("rm", "fg") or not item_id_str.isdigit():
            flash("Invalid stock item selection.", "danger")
            return redirect(url_for("inventory.adjust"))

        item_type = "raw_material" if kind == "rm" else "product"
        try:
            bal = get_or_create_balance(item_type, int(item_id_str))
            mv = record_movement(
                item_type=item_type,
                item_id=int(item_id_str),
                movement_type="ADJUSTMENT",
                qty_delta=qty_delta,
                unit=bal.unit,
                unit_cost=bal.avg_unit_cost,
                source_type="Adjustment",
                source_id=None,
                source_ref=f"ADJ-{date.today().strftime('%Y%m%d')}",
                movement_date=date.today(),
                notes=reason,
                user=current_user,
            )
            record_audit(
                action="ADJUST",
                entity_type="StockBalance",
                entity_id=bal.id,
                entity_ref=mv.source_ref,
                details=f"Stock adjustment ({qty_delta} {bal.unit}): {reason}",
            )
            db.session.commit()
            flash("Stock adjustment recorded in ledger.", "success")
            return redirect(url_for("inventory.ledger"))
        except Exception as exc:
            db.session.rollback()
            flash(str(exc), "danger")

    return render_template("inventory/adjust.html", raw_materials=raw_materials, products=products)
