from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.decorators import roles_required
from app.extensions import db
from app.models import Product, ProductionRun
from app.services.production import (
    add_run_expense,
    cancel_production_run,
    complete_production_run,
    start_production_run,
)
from app.services.sales import get_production_demand_plan
from app.services.stock import get_current_qty
from app.services.units import compatible_units

production_bp = Blueprint("production", __name__, url_prefix="/production")


@production_bp.route("/")
@login_required
@roles_required("production", "admin", "owner", "accountant")
def index():
    runs = ProductionRun.query.order_by(ProductionRun.run_date.desc(), ProductionRun.id.desc()).all()
    return render_template("production/index.html", runs=runs)


@production_bp.route("/new", methods=["GET", "POST"])
@login_required
@roles_required("production", "admin")
def new_run():
    products = Product.query.filter_by(is_active=True).order_by(Product.name).all()
    selected_product_id = request.args.get("product_id", type=int) or (products[0].id if products else None)
    selected_batches = request.args.get("batches", "1")
    selected_product = db.session.get(Product, selected_product_id) if selected_product_id else None

    bom_preview = []
    if selected_product and selected_product.active_bom:
        for item in selected_product.active_bom.items:
            bom_preview.append(
                {
                    "rm": item.raw_material,
                    "qty_per_batch": item.qty_per_batch,
                    "unit": item.unit,
                    "avail": get_current_qty("raw_material", item.raw_material_id),
                    "units": compatible_units(item.raw_material.unit),
                }
            )

    if request.method == "POST":
        product_id = request.form.get("product_id", type=int)
        batch_count = request.form.get("batch_count", "1")
        r_date_str = request.form.get("run_date", "")
        batch_no = request.form.get("batch_no", "").strip() or None
        notes = request.form.get("notes", "")

        try:
            r_date = date.fromisoformat(r_date_str) if r_date_str else date.today()
            prod = db.session.get(Product, product_id) if product_id else None
            issued_overrides = {}
            if prod and prod.active_bom:
                for item in prod.active_bom.items:
                    q_str = request.form.get(f"issue_qty_{item.raw_material_id}")
                    u_str = request.form.get(f"issue_unit_{item.raw_material_id}")
                    if q_str is not None and q_str != "":
                        issued_overrides[item.raw_material_id] = (q_str, u_str)

            run = start_production_run(
                product_id=product_id,
                batch_count=batch_count,
                run_date=r_date,
                issued_overrides=issued_overrides,
                batch_no=batch_no,
                notes=notes,
                user=current_user,
            )
            flash(
                f"Production run {run.run_no} started (Expected: {run.expected_output_qty:.0f} pkts). Enter actual output when finished.",
                "success",
            )
            return redirect(url_for("production.detail", run_id=run.id))
        except Exception as exc:
            db.session.rollback()
            flash(str(exc), "danger")

    return render_template(
        "production/new.html",
        products=products,
        selected_product=selected_product,
        selected_batches=selected_batches,
        bom_preview=bom_preview,
        today=date.today().isoformat(),
    )


@production_bp.route("/<int:run_id>", methods=["GET", "POST"])
@login_required
@roles_required("production", "admin", "owner", "accountant")
def detail(run_id: int):
    run = db.get_or_404(ProductionRun, run_id)
    unit_choices = {mc.raw_material_id: compatible_units(mc.unit) for mc in run.consumptions}

    if request.method == "POST":
        action = request.form.get("action", "complete")
        if action == "add_expense":
            if not current_user.has_role("admin", "production", "owner"):
                abort(403)
            try:
                e_str = request.form.get("expense_date", "") or date.today().isoformat()
                add_run_expense(
                    category=request.form.get("category", "labour"),
                    description=request.form.get("description", "Production overhead"),
                    amount=request.form.get("amount", "0"),
                    expense_date=date.fromisoformat(e_str),
                    production_run_id=run.id,
                    user=current_user,
                )
                flash("Overhead expense added and cost per packet updated.", "success")
            except Exception as exc:
                db.session.rollback()
                flash(str(exc), "danger")
            return redirect(url_for("production.detail", run_id=run.id))

        if action == "cancel":
            if not current_user.has_role("production", "admin"):
                abort(403)
            try:
                cancel_production_run(run.id, request.form.get("reason", ""), user=current_user)
                flash(f"Production run {run.run_no} cancelled.", "warning")
            except Exception as exc:
                db.session.rollback()
                flash(str(exc), "danger")
            return redirect(url_for("production.detail", run_id=run.id))

        if action == "complete":
            if not current_user.has_role("production", "admin"):
                abort(403)

            actual_good_qty = request.form.get("actual_good_qty", "0")
            notes = request.form.get("notes", run.notes)
            updates = {}
            for mc in run.consumptions:
                rm_id = mc.raw_material_id
                updates[rm_id] = {
                    "actual_qty": request.form.get(f"actual_qty_{rm_id}", mc.actual_qty),
                    "wastage_qty": request.form.get(f"wastage_qty_{rm_id}", mc.wastage_qty),
                    "unit": request.form.get(f"unit_{rm_id}", mc.unit),
                }
            try:
                complete_production_run(
                    run_id=run.id,
                    actual_good_qty=actual_good_qty,
                    consumption_updates=updates,
                    notes=notes,
                    user=current_user,
                )
                flash(
                    f"Run {run.run_no} completed! Raw materials deducted and {run.actual_good_qty:.0f} packets added to finished stock.",
                    "success",
                )
            except Exception as exc:
                db.session.rollback()
                flash(str(exc), "danger")
            return redirect(url_for("production.detail", run_id=run.id))

    return render_template("production/detail.html", run=run, unit_choices=unit_choices)


@production_bp.route("/planner")
@login_required
@roles_required("production", "admin", "owner")
def planner():
    plan = get_production_demand_plan()
    return render_template("production/planner.html", plan=plan)
