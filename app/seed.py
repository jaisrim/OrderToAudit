from datetime import date
from decimal import Decimal

from app.extensions import db
from app.models import (
    BOM,
    BOMItem,
    Customer,
    Product,
    RawMaterial,
    Role,
    Supplier,
    User,
)
from app.services.stock import set_opening_balance


def seed_benchmark_data(reset: bool = False) -> None:
    """Idempotently load roles, users, South Indian snacks catalog, and Section 5 benchmark opening data."""
    if reset:
        db.drop_all()
        db.create_all()

    # 1. Roles
    role_defs = [
        ("salesman", "Salesman", "Field order entry on mobile, own orders & customer sales"),
        ("admin", "Factory Admin", "Order verification, GST billing, dispatch, payments & masters"),
        ("production", "Production Supervisor", "Raw material issues, production runs, output & wastage"),
        ("accountant", "Accountant / Auditor", "Read-only financial, GST, stock & audit reports"),
        ("owner", "Owner", "Executive business overview, KPIs, alerts & charts"),
    ]
    roles = {}
    for name, display, desc in role_defs:
        r = Role.query.filter_by(name=name).first()
        if not r:
            r = Role(name=name, display_name=display, description=desc)
            db.session.add(r)
            db.session.flush()
        roles[name] = r

    # 2. Users
    user_defs = [
        ("salesman_a", "Salesman A (Aravind)", "salesman_a@srikaverisnacks.example", "salesman", "Demo@123", "en"),
        ("salesman_b", "Salesman B (Balaji)", "salesman_b@srikaverisnacks.example", "salesman", "Demo@123", "en"),
        ("admin", "Priya (Factory Admin)", "admin@srikaverisnacks.example", "admin", "Demo@123", "en"),
        ("supervisor", "Karthik (Production Supervisor)", "production@srikaverisnacks.example", "production", "Demo@123", "en"),
        ("auditor", "Meenakshi (Accountant / Auditor)", "auditor@srikaverisnacks.example", "accountant", "Demo@123", "en"),
        ("owner", "Sundaram (Owner)", "owner@srikaverisnacks.example", "owner", "Demo@123", "en"),
    ]
    users = {}
    for uname, full_name, email, role_name, pwd, lang in user_defs:
        u = User.query.filter_by(username=uname).first()
        if not u:
            u = User(
                username=uname,
                full_name=full_name,
                email=email,
                role_id=roles[role_name].id,
                preferred_lang=lang,
            )
            u.set_password(pwd)
            db.session.add(u)
            db.session.flush()
        users[uname] = u

    # 3. Raw Materials & Packaging (Section 5 exact benchmark + additional snacks materials)
    rm_defs = [
        ("RM-FLOUR", "Flour", "raw_material", "kg", Decimal("42.0000"), Decimal("30.000"), Decimal("100.000")),
        ("RM-OIL", "Cooking Oil", "raw_material", "litre", Decimal("140.0000"), Decimal("10.000"), Decimal("30.000")),
        ("RM-SPICE", "Salt and Spice Mix", "raw_material", "kg", Decimal("200.0000"), Decimal("2.000"), Decimal("5.000")),
        ("PKG-POUCH-200", "200g Pouch", "packaging", "piece", Decimal("2.5000"), Decimal("100.000"), Decimal("500.000")),
        ("PKG-CARTON", "Carton (20 packets)", "packaging", "piece", Decimal("15.0000"), Decimal("10.000"), Decimal("30.000")),
        # Additional materials for Mixture / Chips / Sweets catalog
        ("RM-BESAN", "Besan (Gram Flour)", "raw_material", "kg", Decimal("78.0000"), Decimal("25.000"), Decimal("0.000")),
        ("RM-BANANA", "Raw Nendran Banana", "raw_material", "kg", Decimal("55.0000"), Decimal("20.000"), Decimal("0.000")),
        ("RM-SUGAR", "Cane Sugar", "raw_material", "kg", Decimal("44.0000"), Decimal("20.000"), Decimal("0.000")),
        ("PKG-POUCH-250", "250g Sweet Box", "packaging", "piece", Decimal("6.0000"), Decimal("50.000"), Decimal("0.000")),
    ]
    rms = {}
    opening_date = date.today().replace(day=1)
    for code, name, mtype, unit, rate, reorder, open_qty in rm_defs:
        rm = RawMaterial.query.filter_by(code=code).first()
        if not rm:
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
            set_opening_balance(
                "raw_material",
                rm.id,
                opening_qty=open_qty,
                unit_cost=rate,
                movement_date=opening_date,
                user=users["admin"],
            )
        rms[code] = rm

    # 4. Products across all 4 categories
    prod_defs = [
        ("MRK-200G", "Murukku 200g", "Murukku", "21069099", Decimal("200.00"), 20, Decimal("50.00"), Decimal("5.00"), Decimal("50.000"), Decimal("50.000")),
        ("MIX-200G", "Kara Mixture 200g", "Mixture", "21069099", Decimal("200.00"), 20, Decimal("55.00"), Decimal("5.00"), Decimal("40.000"), Decimal("0.000")),
        ("CHP-200G", "Nendran Banana Chips 200g", "Chips", "20081940", Decimal("200.00"), 20, Decimal("70.00"), Decimal("12.00"), Decimal("40.000"), Decimal("0.000")),
        ("SWT-250G", "Mysore Pak 250g", "Sweets", "21069099", Decimal("250.00"), 16, Decimal("110.00"), Decimal("5.00"), Decimal("30.000"), Decimal("0.000")),
    ]
    prods = {}
    for sku, name, cat, hsn, weight_g, ppc, price, gst, reorder, open_qty in prod_defs:
        p = Product.query.filter_by(sku=sku).first()
        if not p:
            p = Product(
                sku=sku,
                name=name,
                category=cat,
                hsn_code=hsn,
                pack_weight_grams=weight_g,
                packets_per_carton=ppc,
                unit="packet",
                selling_price=price,
                gst_rate=gst,
                reorder_level=reorder,
                shelf_life_days=60,
            )
            db.session.add(p)
            db.session.flush()
            set_opening_balance(
                "product",
                p.id,
                opening_qty=open_qty,
                unit_cost=Decimal("0.0000"),
                movement_date=opening_date,
                batch_no=f"OPEN-{sku}" if open_qty > 0 else None,
                user=users["admin"],
            )
        prods[sku] = p

    # 5. BOMs
    if not BOM.query.filter_by(product_id=prods["MRK-200G"].id).first():
        bom_mrk = BOM(
            product_id=prods["MRK-200G"].id,
            version="v1.0",
            name="Murukku 200g Standard Batch (200 pkts)",
            expected_yield_packets=Decimal("200.000"),
            notes="Official benchmark BOM: 40kg Flour, 10L Oil, 1.2kg Spice, 200 Pouches, 10 Cartons.",
        )
        db.session.add(bom_mrk)
        db.session.flush()
        for code, qty, unit in [
            ("RM-FLOUR", Decimal("40.000"), "kg"),
            ("RM-OIL", Decimal("10.000"), "litre"),
            ("RM-SPICE", Decimal("1.200"), "kg"),
            ("PKG-POUCH-200", Decimal("200.000"), "piece"),
            ("PKG-CARTON", Decimal("10.000"), "piece"),
        ]:
            db.session.add(
                BOMItem(
                    bom_id=bom_mrk.id,
                    raw_material_id=rms[code].id,
                    qty_per_batch=qty,
                    unit=unit,
                )
            )

    if not BOM.query.filter_by(product_id=prods["MIX-200G"].id).first():
        bom_mix = BOM(
            product_id=prods["MIX-200G"].id,
            version="v1.0",
            name="Kara Mixture 200g Standard Batch (200 pkts)",
            expected_yield_packets=Decimal("200.000"),
        )
        db.session.add(bom_mix)
        db.session.flush()
        for code, qty, unit in [
            ("RM-BESAN", Decimal("35.000"), "kg"),
            ("RM-OIL", Decimal("12.000"), "litre"),
            ("RM-SPICE", Decimal("2.000"), "kg"),
            ("PKG-POUCH-200", Decimal("200.000"), "piece"),
            ("PKG-CARTON", Decimal("10.000"), "piece"),
        ]:
            db.session.add(
                BOMItem(bom_id=bom_mix.id, raw_material_id=rms[code].id, qty_per_batch=qty, unit=unit)
            )

    if not BOM.query.filter_by(product_id=prods["CHP-200G"].id).first():
        bom_chp = BOM(
            product_id=prods["CHP-200G"].id,
            version="v1.0",
            name="Nendran Banana Chips 200g Standard Batch (150 pkts)",
            expected_yield_packets=Decimal("150.000"),
        )
        db.session.add(bom_chp)
        db.session.flush()
        for code, qty, unit in [
            ("RM-BANANA", Decimal("55.000"), "kg"),
            ("RM-OIL", Decimal("14.000"), "litre"),
            ("RM-SPICE", Decimal("1.000"), "kg"),
            ("PKG-POUCH-200", Decimal("150.000"), "piece"),
            ("PKG-CARTON", Decimal("8.000"), "piece"),
        ]:
            db.session.add(
                BOMItem(bom_id=bom_chp.id, raw_material_id=rms[code].id, qty_per_batch=qty, unit=unit)
            )

    if not BOM.query.filter_by(product_id=prods["SWT-250G"].id).first():
        bom_swt = BOM(
            product_id=prods["SWT-250G"].id,
            version="v1.0",
            name="Mysore Pak 250g Standard Batch (160 boxes)",
            expected_yield_packets=Decimal("160.000"),
        )
        db.session.add(bom_swt)
        db.session.flush()
        for code, qty, unit in [
            ("RM-BESAN", Decimal("12.000"), "kg"),
            ("RM-SUGAR", Decimal("20.000"), "kg"),
            ("RM-OIL", Decimal("14.000"), "litre"),
            ("PKG-POUCH-250", Decimal("160.000"), "piece"),
            ("PKG-CARTON", Decimal("10.000"), "piece"),
        ]:
            db.session.add(
                BOMItem(bom_id=bom_swt.id, raw_material_id=rms[code].id, qty_per_batch=qty, unit=unit)
            )

    # 6. Customers
    cust_defs = [
        ("CUST-RET-A", "Retailer A", "retailer", "33AABCR1111A1Z1", "9842201001", "18 Gandhi Road", "Tiruchirappalli", "Tamil Nadu", "33", "salesman_a"),
        ("CUST-DIST-B", "Distributor B", "distributor", "29AABCD2222B1Z2", "9845002002", "74 Market Cross", "Bengaluru", "Karnataka", "29", "salesman_b"),
        ("CUST-RET-C", "Kaveri Supermart", "retailer", "33AABCK3333C1Z3", "9842103003", "112 Anna Nagar", "Madurai", "Tamil Nadu", "33", "salesman_a"),
    ]
    for code, name, ctype, gstin, phone, addr, city, state, scode, sman in cust_defs:
        if not Customer.query.filter_by(code=code).first():
            db.session.add(
                Customer(
                    code=code,
                    name=name,
                    customer_type=ctype,
                    gstin=gstin,
                    phone=phone,
                    address=addr,
                    city=city,
                    state=state,
                    state_code=scode,
                    assigned_salesman_id=users[sman].id,
                )
            )

    # 7. Suppliers
    sup_defs = [
        ("SUP-01", "Cauvery Agro Mills", "33AABCC9001K1Z8", "9443104001", "Rice Mill Road, Thanjavur", "Tamil Nadu", "33"),
        ("SUP-02", "Trichy Edible Oils & Spices", "33AABCT9002L1Z4", "9443104002", "Ariyamangalam, Trichy", "Tamil Nadu", "33"),
        ("SUP-03", "Madurai Flexi Packagings", "33AABCM9003M1Z9", "9443104003", "Kappalur SIDCO, Madurai", "Tamil Nadu", "33"),
    ]
    for code, name, gstin, phone, addr, state, scode in sup_defs:
        if not Supplier.query.filter_by(code=code).first():
            db.session.add(
                Supplier(
                    code=code,
                    name=name,
                    gstin=gstin,
                    phone=phone,
                    address=addr,
                    state=state,
                    state_code=scode,
                )
            )

    db.session.commit()
