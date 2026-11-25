from decimal import Decimal

from app.extensions import db
from app.models import (
    AuditLog,
    Customer,
    Invoice,
    Product,
    ProductionRun,
    RawMaterial,
    SalesOrder,
    Supplier,
)
from app.services.sales import get_order_stock_summary
from app.services.stock import get_current_qty, reconcile_all_balances
from tests.conftest import login_as


def test_mandatory_section_5_benchmark_end_to_end(client, app):
    """Execute all 10 steps of the NIT Trichy PDF Section 5 Benchmark Scenario via HTTP routes."""
    with app.app_context():
        sup1 = Supplier.query.filter_by(code="SUP-01").first()
        flour = RawMaterial.query.filter_by(code="RM-FLOUR").first()
        oil = RawMaterial.query.filter_by(code="RM-OIL").first()
        spice = RawMaterial.query.filter_by(code="RM-SPICE").first()
        pouch = RawMaterial.query.filter_by(code="PKG-POUCH-200").first()
        carton = RawMaterial.query.filter_by(code="PKG-CARTON").first()
        mrk = Product.query.filter_by(sku="MRK-200G").first()
        ret_a = Customer.query.filter_by(code="CUST-RET-A").first()
        dist_b = Customer.query.filter_by(code="CUST-DIST-B").first()

        sup1_id = sup1.id
        flour_id, oil_id, spice_id = flour.id, oil.id, spice.id
        pouch_id, carton_id, mrk_id = pouch.id, carton.id, mrk.id
        ret_a_id, dist_b_id = ret_a.id, dist_b.id

    # Step 1: Admin records purchase of 60 kg flour at Rs. 45/kg
    login_as(client, "admin")
    r = client.post(
        "/purchases/new",
        data={
            "supplier_id": sup1_id,
            "supplier_invoice_no": "CAM/BENCH/01",
            "raw_material_id[]": [str(flour_id)],
            "quantity[]": ["60"],
            "unit[]": ["kg"],
            "unit_price[]": ["45"],
            "gst_rate[]": ["0"],
        },
        follow_redirects=True,
    )
    assert r.status_code == 200
    with app.app_context():
        assert get_current_qty("raw_material", flour_id) == Decimal("160.000")

    # Step 2: Production supervisor starts Murukku 200g run (40kg flour, 10.5L oil, 1.2kg spice)
    client.post("/logout")
    login_as(client, "supervisor")
    r = client.post(
        "/production/new",
        data={
            "product_id": mrk_id,
            "batch_count": "1",
            f"issue_qty_{flour_id}": "40",
            f"issue_unit_{flour_id}": "kg",
            f"issue_qty_{oil_id}": "10.5",
            f"issue_unit_{oil_id}": "litre",
            f"issue_qty_{spice_id}": "1.2",
            f"issue_unit_{spice_id}": "kg",
            f"issue_qty_{pouch_id}": "200",
            f"issue_unit_{pouch_id}": "piece",
            f"issue_qty_{carton_id}": "10",
            f"issue_unit_{carton_id}": "piece",
        },
        follow_redirects=True,
    )
    assert r.status_code == 200
    with app.app_context():
        run = ProductionRun.query.order_by(ProductionRun.id.desc()).first()
        run_id = run.id

    # Step 3: Complete run with 188 good packets, 6 damaged pouches, 9 cartons used
    r = client.post(
        f"/production/{run_id}",
        data={
            "action": "complete",
            "actual_good_qty": "188",
            f"actual_qty_{flour_id}": "40",
            f"wastage_qty_{flour_id}": "0",
            f"actual_qty_{oil_id}": "10.5",
            f"wastage_qty_{oil_id}": "0",
            f"actual_qty_{spice_id}": "1.2",
            f"wastage_qty_{spice_id}": "0",
            f"actual_qty_{pouch_id}": "188",
            f"wastage_qty_{pouch_id}": "6",
            f"actual_qty_{carton_id}": "9",
            f"wastage_qty_{carton_id}": "0",
        },
        follow_redirects=True,
    )
    assert r.status_code == 200

    with app.app_context():
        assert get_current_qty("raw_material", flour_id) == Decimal("120.000")
        assert get_current_qty("raw_material", oil_id) == Decimal("19.500")
        assert get_current_qty("raw_material", pouch_id) == Decimal("306.000")
        assert get_current_qty("product", mrk_id) == Decimal("238.000")

    # Step 4: Salesman A places mobile order for Retailer A (Tamil Nadu): 150 packets
    client.post("/logout")
    login_as(client, "salesman_a")
    r = client.post(
        "/sales/mobile",
        data={
            "customer_id": ret_a_id,
            "product_id[]": [str(mrk_id)],
            "quantity[]": ["150"],
        },
        follow_redirects=True,
    )
    assert r.status_code == 200
    with app.app_context():
        order_a = SalesOrder.query.filter_by(customer_id=ret_a_id).first()
        order_a_id = order_a.id

    # Step 5: Admin approves, raises GST invoice (CGST + SGST), and dispatches
    client.post("/logout")
    login_as(client, "admin")
    client.post(f"/sales/orders/{order_a_id}", data={"action": "approve"}, follow_redirects=True)
    client.post(f"/sales/orders/{order_a_id}", data={"action": "invoice"}, follow_redirects=True)
    with app.app_context():
        inv_a = Invoice.query.filter_by(sales_order_id=order_a_id).first()
        assert inv_a.taxable_value == Decimal("7500.00")
        assert inv_a.cgst_amount == Decimal("187.50")
        assert inv_a.sgst_amount == Decimal("187.50")
        assert inv_a.igst_amount == Decimal("0.00")
        assert inv_a.total_amount == Decimal("7875.00")
        inv_a_id = inv_a.id

    client.post(
        f"/billing/invoices/{inv_a_id}",
        data={"action": "dispatch", "vehicle_no": "TN-45-XY-1001"},
        follow_redirects=True,
    )
    with app.app_context():
        assert get_current_qty("product", mrk_id) == Decimal("88.000")

    # Step 6: Salesman B places order for Distributor B (Karnataka): 120 packets -> Insufficient stock (32 short)
    client.post("/logout")
    login_as(client, "salesman_b")
    client.post(
        "/sales/mobile",
        data={
            "customer_id": dist_b_id,
            "product_id[]": [str(mrk_id)],
            "quantity[]": ["120"],
        },
        follow_redirects=True,
    )
    with app.app_context():
        order_b = SalesOrder.query.filter_by(customer_id=dist_b_id).first()
        order_b_id = order_b.id
        summary_b = get_order_stock_summary(order_b)
        assert summary_b["all_sufficient"] is False
        assert summary_b["lines"][0]["shortage_qty"] == Decimal("32.000")
        assert summary_b["is_inter_state"] is True
        assert summary_b["tax_type"] == "IGST"
        assert summary_b["igst_amount"] == Decimal("300.00")

    # Admin attempts approval -> blocked with shortage alert!
    client.post("/logout")
    login_as(client, "admin")
    r_block = client.post(
        f"/sales/orders/{order_b_id}",
        data={"action": "approve"},
        follow_redirects=True,
    )
    assert b"short by 32" in r_block.data or b"Insufficient stock" in r_block.data
    with app.app_context():
        assert db.session.get(SalesOrder, order_b_id).status == "submitted"

    # Step 7: Record Rs. 4,000 payment from Retailer A
    client.post(
        f"/billing/invoices/{inv_a_id}",
        data={"action": "payment", "amount": "4000", "payment_mode": "upi", "reference_no": "UPI-9911"},
        follow_redirects=True,
    )
    with app.app_context():
        inv_a = db.session.get(Invoice, inv_a_id)
        assert inv_a.outstanding_amount == Decimal("3875.00")
        assert inv_a.status == "partial"

    # Step 8: Add labour Rs. 1,200 and gas/power Rs. 600 for the run -> verify cost per packet
    client.post(
        f"/production/{run_id}",
        data={"action": "add_expense", "category": "labour", "description": "Batch labour", "amount": "1200"},
        follow_redirects=True,
    )
    client.post(
        f"/production/{run_id}",
        data={"action": "add_expense", "category": "gas_power", "description": "LPG & power", "amount": "600"},
        follow_redirects=True,
    )

    with app.app_context():
        run = db.session.get(ProductionRun, run_id)
        assert run.yield_variance_pct == Decimal("-6.00")
        assert run.is_yield_flagged is True
        oil_mc = next(mc for mc in run.consumptions if mc.raw_material_id == oil_id)
        assert oil_mc.variance_pct == Decimal("5.00")
        assert oil_mc.is_variance_flagged is True

        # WAC material cost:
        # Flour: 40 * 43.125 = 1725.00
        # Oil: 10.5 * 140 = 1470.00
        # Spice: 1.2 * 200 = 240.00
        # Pouches: (188 + 6) * 2.50 = 485.00
        # Cartons: 9 * 15 = 135.00
        # Material total = 4055.00 + Overheads 1800.00 = 5855.00 / 188 = 31.1436
        assert run.material_cost == Decimal("4055.00")
        assert run.overhead_cost == Decimal("1800.00")
        assert run.total_cost == Decimal("5855.00")
        assert run.cost_per_packet == Decimal("31.1436")

        # Stock reconciliation 100% intact
        assert all(row["is_reconciled"] for row in reconcile_all_balances())
        assert AuditLog.query.count() >= 5

    # Step 9: Accountant accesses monthly reports & exports
    client.post("/logout")
    login_as(client, "auditor")
    for path in [
        "/reports/",
        "/reports/sales",
        "/reports/gst",
        "/reports/purchases",
        "/reports/stock",
        "/reports/production",
        "/reports/costing",
        "/reports/receivables",
        "/reports/sales?export=csv",
        "/reports/gst?export=xlsx",
        "/reports/stock?export=pdf",
    ]:
        assert client.get(path).status_code == 200
