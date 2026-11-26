from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.decorators import roles_required
from app.extensions import db
from app.models import Purchase, RawMaterial, Supplier
from app.services.purchasing import create_purchase
from app.services.units import compatible_units

purchases_bp = Blueprint("purchases", __name__, url_prefix="/purchases")


@purchases_bp.route("/")
@login_required
@roles_required("admin", "production", "owner", "accountant")
def index():
    purchases = Purchase.query.order_by(Purchase.purchase_date.desc(), Purchase.id.desc()).all()
    return render_template("purchases/index.html", purchases=purchases)


@purchases_bp.route("/new", methods=["GET", "POST"])
@login_required
@roles_required("admin", "production")
def new_purchase():
    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name).all()
    materials = RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.name).all()
    unit_choices = {rm.id: compatible_units(rm.unit) for rm in materials}

    if request.method == "POST":
        supplier_id = request.form.get("supplier_id", type=int)
        p_date_str = request.form.get("purchase_date", "")
        invoice_ref = request.form.get("supplier_invoice_no", "")
        notes = request.form.get("notes", "")

        rm_ids = request.form.getlist("raw_material_id[]")
        qtys = request.form.getlist("quantity[]")
        units = request.form.getlist("unit[]")
        prices = request.form.getlist("unit_price[]")
        gsts = request.form.getlist("gst_rate[]")

        try:
            p_date = date.fromisoformat(p_date_str) if p_date_str else date.today()
            items_data = []
            for idx, rm_id in enumerate(rm_ids):
                if not rm_id:
                    continue
                items_data.append(
                    {
                        "raw_material_id": int(rm_id),
                        "quantity": qtys[idx],
                        "unit": units[idx] if idx < len(units) else None,
                        "unit_price": prices[idx],
                        "gst_rate": gsts[idx] if idx < len(gsts) and gsts[idx] else "0",
                    }
                )

            purchase = create_purchase(
                supplier_id=supplier_id,
                items_data=items_data,
                purchase_date=p_date,
                supplier_invoice_no=invoice_ref,
                notes=notes,
                user=current_user,
            )
            flash(
                f"Purchase {purchase.purchase_no} recorded (Total ₹{purchase.total_amount}). Raw material stock updated!",
                "success",
            )
            return redirect(url_for("purchases.index"))
        except Exception as exc:
            db.session.rollback()
            flash(str(exc), "danger")

    return render_template(
        "purchases/new.html",
        suppliers=suppliers,
        materials=materials,
        unit_choices=unit_choices,
        today=date.today().isoformat(),
    )
