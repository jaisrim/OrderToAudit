from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.decorators import roles_required
from app.extensions import db
from app.models import (
    BOM,
    BOMItem,
    Customer,
    Product,
    RawMaterial,
    Supplier,
    User,
    round_money,
    round_qty,
    round_rate,
    to_decimal,
)
from app.services.audit import record_audit
from app.services.stock import get_current_qty, get_or_create_balance

masters_bp = Blueprint("masters", __name__, url_prefix="/masters")


@masters_bp.route("/products", methods=["GET", "POST"])
@login_required
@roles_required("admin", "owner", "production", "accountant", "salesman")
def products():
    if request.method == "POST":
        if not current_user.has_role("admin"):
            flash("Only Factory Admin can add or update products.", "danger")
            return redirect(url_for("masters.products"))

        action = request.form.get("action", "create")
        if action == "update_price":
            prod = db.session.get(Product, request.form.get("product_id", type=int))
            if prod:
                old_price = prod.selling_price
                prod.selling_price = round_money(request.form.get("selling_price", prod.selling_price))
                prod.gst_rate = round_money(request.form.get("gst_rate", prod.gst_rate))
                record_audit(
                    "UPDATE",
                    "Product",
                    prod.id,
                    prod.sku,
                    f"Updated {prod.name} price ₹{old_price} -> ₹{prod.selling_price}, GST {prod.gst_rate}%",
                )
                db.session.commit()
                flash(f"Updated pricing for {prod.name}.", "success")
            return redirect(url_for("masters.products"))

        sku = request.form.get("sku", "").strip().upper()
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "Murukku").strip()
        hsn_code = request.form.get("hsn_code", "21069099").strip()
        pack_weight_grams = round_money(request.form.get("pack_weight_grams", "200"))
        packets_per_carton = request.form.get("packets_per_carton", 20, type=int)
        selling_price = round_money(request.form.get("selling_price", "0"))
        gst_rate = round_money(request.form.get("gst_rate", "5"))
        reorder_level = round_qty(request.form.get("reorder_level", "50"))

        if not sku or not name or selling_price <= Decimal("0"):
            flash("SKU, product name, and positive selling price are required.", "danger")
        elif Product.query.filter_by(sku=sku).first():
            flash(f"Product SKU '{sku}' already exists.", "danger")
        else:
            p = Product(
                sku=sku,
                name=name,
                category=category,
                hsn_code=hsn_code,
                pack_weight_grams=pack_weight_grams,
                packets_per_carton=packets_per_carton,
                selling_price=selling_price,
                gst_rate=gst_rate,
                reorder_level=reorder_level,
            )
            db.session.add(p)
            db.session.flush()
            get_or_create_balance("product", p.id)
            record_audit("CREATE", "Product", p.id, p.sku, f"Created product {p.name}")
            db.session.commit()
            flash(f"Product '{name}' added.", "success")
            return redirect(url_for("masters.products"))

    all_products = Product.query.order_by(Product.category, Product.name).all()
    stock_map = {p.id: get_current_qty("product", p.id) for p in all_products}
    return render_template("masters/products.html", products=all_products, stock_map=stock_map)


@masters_bp.route("/customers", methods=["GET", "POST"])
@login_required
@roles_required("admin", "owner", "accountant", "salesman")
def customers():
    if request.method == "POST":
        if not current_user.has_role("admin"):
            flash("Only Factory Admin can add customers.", "danger")
            return redirect(url_for("masters.customers"))

        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        ctype = request.form.get("customer_type", "retailer")
        gstin = request.form.get("gstin", "").strip().upper()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        city = request.form.get("city", "").strip()
        state = request.form.get("state", "Tamil Nadu").strip()
        state_code = request.form.get("state_code", "33").strip()
        salesman_id = request.form.get("assigned_salesman_id", type=int)

        if not code or not name or not state or not state_code:
            flash("Customer code, name, state, and state code are required.", "danger")
        elif Customer.query.filter_by(code=code).first():
            flash(f"Customer code '{code}' already exists.", "danger")
        else:
            c = Customer(
                code=code,
                name=name,
                customer_type=ctype,
                gstin=gstin or None,
                phone=phone,
                address=address,
                city=city,
                state=state,
                state_code=state_code,
                assigned_salesman_id=salesman_id or None,
            )
            db.session.add(c)
            db.session.flush()
            record_audit("CREATE", "Customer", c.id, c.code, f"Added customer {c.name} ({c.state})")
            db.session.commit()
            flash(f"Customer '{name}' created.", "success")
            return redirect(url_for("masters.customers"))

    all_customers = Customer.query.order_by(Customer.name).all()
    salesmen = User.query.join(User.role).filter_by(name="salesman").all()
    return render_template("masters/customers.html", customers=all_customers, salesmen=salesmen)


@masters_bp.route("/suppliers", methods=["GET", "POST"])
@login_required
@roles_required("admin", "owner", "accountant", "production")
def suppliers():
    if request.method == "POST":
        if not current_user.has_role("admin"):
            flash("Only Factory Admin can add suppliers.", "danger")
            return redirect(url_for("masters.suppliers"))

        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        gstin = request.form.get("gstin", "").strip().upper()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        state = request.form.get("state", "Tamil Nadu").strip()
        state_code = request.form.get("state_code", "33").strip()

        if not code or not name:
            flash("Supplier code and name are required.", "danger")
        elif Supplier.query.filter_by(code=code).first():
            flash(f"Supplier code '{code}' already exists.", "danger")
        else:
            s = Supplier(
                code=code,
                name=name,
                gstin=gstin or None,
                phone=phone,
                address=address,
                state=state,
                state_code=state_code,
            )
            db.session.add(s)
            db.session.flush()
            record_audit("CREATE", "Supplier", s.id, s.code, f"Added supplier {s.name}")
            db.session.commit()
            flash(f"Supplier '{name}' created.", "success")
            return redirect(url_for("masters.suppliers"))

    all_suppliers = Supplier.query.order_by(Supplier.name).all()
    return render_template("masters/suppliers.html", suppliers=all_suppliers)


@masters_bp.route("/materials", methods=["GET", "POST"])
@login_required
@roles_required("admin", "owner", "production", "accountant")
def materials():
    if request.method == "POST":
        if not current_user.has_role("admin"):
            flash("Only Factory Admin can add raw/packaging materials.", "danger")
            return redirect(url_for("masters.materials"))

        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        mtype = request.form.get("material_type", "raw_material")
        unit = request.form.get("unit", "kg")
        rate = round_rate(request.form.get("current_avg_rate", "0"))
        reorder = round_qty(request.form.get("reorder_level", "10"))

        if not code or not name:
            flash("Code and name are required.", "danger")
        elif RawMaterial.query.filter_by(code=code).first():
            flash(f"Material code '{code}' already exists.", "danger")
        else:
            rm = RawMaterial(
                code=code,
                name=name,
                material_type=mtype,
                unit=unit,
                current_avg_rate=rate,
                reorder_level=reorder,
            )
            db.session.add(rm)
            db.session.flush()
            bal = get_or_create_balance("raw_material", rm.id)
            bal.avg_unit_cost = rate
            record_audit("CREATE", "RawMaterial", rm.id, rm.code, f"Added material {rm.name}")
            db.session.commit()
            flash(f"Material '{name}' added.", "success")
            return redirect(url_for("masters.materials"))

    all_materials = RawMaterial.query.order_by(RawMaterial.material_type, RawMaterial.name).all()
    stock_map = {rm.id: get_current_qty("raw_material", rm.id) for rm in all_materials}
    return render_template("masters/materials.html", materials=all_materials, stock_map=stock_map)


@masters_bp.route("/boms", methods=["GET", "POST"])
@login_required
@roles_required("admin", "production", "owner", "accountant")
def boms():
    if request.method == "POST":
        if not current_user.has_role("admin"):
            flash("Only Factory Admin can create BOMs.", "danger")
            return redirect(url_for("masters.boms"))

        product_id = request.form.get("product_id", type=int)
        name = request.form.get("name", "").strip()
        expected_yield = round_qty(request.form.get("expected_yield_packets", "200"))
        notes = request.form.get("notes", "").strip()

        rm_ids = request.form.getlist("raw_material_id[]")
        qtys = request.form.getlist("qty_per_batch[]")

        if not product_id or not name or expected_yield <= Decimal("0") or not rm_ids:
            flash("Product, BOM name, expected yield, and at least one material are required.", "danger")
        else:
            # Deactivate previous BOMs for this product so one active BOM is clear
            BOM.query.filter_by(product_id=product_id, is_active=True).update({"is_active": False})
            bom = BOM(
                product_id=product_id,
                version="v1.0",
                name=name,
                expected_yield_packets=expected_yield,
                notes=notes,
                is_active=True,
            )
            db.session.add(bom)
            db.session.flush()
            seen = set()
            for r_id, q in zip(rm_ids, qtys):
                if not r_id or not q:
                    continue
                rid = int(r_id)
                if rid in seen:
                    continue
                seen.add(rid)
                rm = db.session.get(RawMaterial, rid)
                qty_val = round_qty(q)
                if rm and qty_val > Decimal("0"):
                    db.session.add(
                        BOMItem(
                            bom_id=bom.id,
                            raw_material_id=rm.id,
                            qty_per_batch=qty_val,
                            unit=rm.unit,
                        )
                    )
            record_audit("CREATE", "BOM", bom.id, f"BOM-{bom.id}", f"Created BOM '{bom.name}'")
            db.session.commit()
            flash(f"BOM '{name}' saved.", "success")
            return redirect(url_for("masters.bom_detail", bom_id=bom.id))

    all_boms = BOM.query.order_by(BOM.is_active.desc(), BOM.id.desc()).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name).all()
    materials_list = RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.name).all()
    return render_template(
        "masters/boms.html", boms=all_boms, products=products, materials=materials_list
    )


@masters_bp.route("/boms/<int:bom_id>", methods=["GET", "POST"])
@login_required
@roles_required("admin", "production", "owner", "accountant")
def bom_detail(bom_id: int):
    bom = db.get_or_404(BOM, bom_id)
    if request.method == "POST":
        if not current_user.has_role("admin"):
            flash("Only Factory Admin can edit BOMs.", "danger")
            return redirect(url_for("masters.bom_detail", bom_id=bom_id))

        action = request.form.get("action", "update")
        if action == "clone_to_product":
            target_product_id = request.form.get("target_product_id", type=int)
            target_prod = db.session.get(Product, target_product_id)
            if not target_prod:
                flash("Select a valid target product.", "danger")
                return redirect(url_for("masters.bom_detail", bom_id=bom_id))

            # Scale expected packets proportionally by pack weight! (e.g. 200g -> 500g yields 80 pkts)
            src_weight = to_decimal(bom.product.pack_weight_grams)
            dst_weight = to_decimal(target_prod.pack_weight_grams)
            if dst_weight > Decimal("0") and src_weight > Decimal("0"):
                scaled_yield = round_qty(
                    to_decimal(bom.expected_yield_packets) * (src_weight / dst_weight)
                )
            else:
                scaled_yield = bom.expected_yield_packets

            BOM.query.filter_by(product_id=target_prod.id, is_active=True).update({"is_active": False})
            cloned = BOM(
                product_id=target_prod.id,
                version="v1.0",
                name=f"{target_prod.name} (Scaled from {bom.product.sku})",
                expected_yield_packets=scaled_yield,
                notes=f"Cloned from BOM #{bom.id}; yield scaled by pack weight {src_weight}g -> {dst_weight}g.",
                is_active=True,
            )
            db.session.add(cloned)
            db.session.flush()
            for item in bom.items:
                qty = item.qty_per_batch
                # Scale pouch/packaging count to match scaled packet yield if it's a pouch
                if item.raw_material.material_type == "packaging" and "pouch" in item.raw_material.name.lower():
                    qty = scaled_yield
                db.session.add(
                    BOMItem(
                        bom_id=cloned.id,
                        raw_material_id=item.raw_material_id,
                        qty_per_batch=qty,
                        unit=item.unit,
                    )
                )
            record_audit("CREATE", "BOM", cloned.id, f"BOM-{cloned.id}", f"Cloned BOM to {target_prod.name}")
            db.session.commit()
            flash(f"Cloned BOM to {target_prod.name} (expected yield: {scaled_yield} pkts).", "success")
            return redirect(url_for("masters.bom_detail", bom_id=cloned.id))

        bom.name = request.form.get("name", bom.name).strip()
        bom.expected_yield_packets = round_qty(
            request.form.get("expected_yield_packets", bom.expected_yield_packets)
        )
        bom.notes = request.form.get("notes", "").strip()
        for item in bom.items:
            val = request.form.get(f"qty_{item.id}")
            if val is not None:
                item.qty_per_batch = round_qty(val)

        add_rm_id = request.form.get("add_raw_material_id", type=int)
        add_qty = request.form.get("add_qty")
        if add_rm_id and add_qty:
            rm = db.session.get(RawMaterial, add_rm_id)
            if rm and not any(i.raw_material_id == add_rm_id for i in bom.items):
                db.session.add(
                    BOMItem(
                        bom_id=bom.id,
                        raw_material_id=rm.id,
                        qty_per_batch=round_qty(add_qty),
                        unit=rm.unit,
                    )
                )

        record_audit("UPDATE", "BOM", bom.id, f"BOM-{bom.id}", f"Updated BOM '{bom.name}'")
        db.session.commit()
        flash("BOM updated.", "success")
        return redirect(url_for("masters.bom_detail", bom_id=bom.id))

    materials_list = RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.name).all()
    other_products = Product.query.filter(Product.id != bom.product_id, Product.is_active.is_(True)).all()
    return render_template(
        "masters/bom_detail.html",
        bom=bom,
        materials=materials_list,
        other_products=other_products,
    )
