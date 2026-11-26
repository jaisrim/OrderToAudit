from decimal import Decimal

from app.models import Customer, Invoice, Product, SalesOrder, User
from app.services.billing import (
    cancel_invoice_with_credit_note,
    generate_gst_invoice,
    record_dispatch,
    record_payment,
)
from app.services.sales import approve_sales_order, create_sales_order, reject_sales_order
from app.services.stock import get_current_qty
from tests.conftest import login_as


def test_offline_sync_idempotency_and_order_rejection(client, app):
    login_as(client, "salesman_a")
    with app.app_context():
        cust = Customer.query.filter_by(code="CUST-RET-A").first()
        prod = Product.query.filter_by(sku="MRK-200G").first()
        cid, pid = cust.id, prod.id

    payload = {
        "orders": [
            {
                "client_offline_id": "off-test-123",
                "customer_id": cid,
                "items": [{"product_id": pid, "quantity": 10}],
                "notes": "Offline test",
            }
        ]
    }
    r1 = client.post("/sales/api/sync", json=payload).get_json()
    assert r1["synced"][0]["created"] is True

    # Retry with same client_offline_id must not create duplicate
    r2 = client.post("/sales/api/sync", json=payload).get_json()
    assert r2["synced"][0]["created"] is False
    assert r1["synced"][0]["order_no"] == r2["synced"][0]["order_no"]

    with app.app_context():
        order = SalesOrder.query.filter_by(client_offline_id="off-test-123").first()
        admin = User.query.filter_by(username="admin").first()
        reject_sales_order(order.id, "Customer requested hold", admin)
        assert order.status == "rejected"
        assert order.rejection_reason == "Customer requested hold"


def test_interstate_igst_and_credit_note_cancellation(client, app):
    with app.app_context():
        dist_b = Customer.query.filter_by(code="CUST-DIST-B").first()
        mrk = Product.query.filter_by(sku="MRK-200G").first()
        sman = User.query.filter_by(username="salesman_b").first()
        admin = User.query.filter_by(username="admin").first()

        # Order 20 packets (opening stock is 50 packets)
        order, _ = create_sales_order(
            dist_b.id, sman.id, [{"product_id": mrk.id, "quantity": 20}], user=sman
        )
        approve_sales_order(order.id, admin)
        inv = generate_gst_invoice(order.id, admin)
        assert inv.is_inter_state is True
        assert inv.taxable_value == Decimal("1000.00")
        assert inv.igst_amount == Decimal("50.00")
        assert inv.cgst_amount == Decimal("0.00")
        assert inv.total_amount == Decimal("1050.00")

        record_dispatch(inv.id, admin)
        assert get_current_qty("product", mrk.id) == Decimal("30.000")

        # Cancel via Credit Note restores stock and retains invoice record
        cn = cancel_invoice_with_credit_note(inv.id, "Damaged in transit", admin, restore_stock=True)
        assert cn.total_amount == Decimal("1050.00")
        assert inv.status == "cancelled"
        assert get_current_qty("product", mrk.id) == Decimal("50.000")
        inv_id = inv.id

    # PDF generation and CSV/Excel exports work
    login_as(client, "admin")
    pdf_resp = client.get(f"/billing/invoices/{inv_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.data.startswith(b"%PDF")

    assert client.get("/reports/sales?export=csv").status_code == 200
    assert client.get("/reports/sales?export=xlsx").status_code == 200
    assert client.get("/reports/sales?export=pdf").status_code == 200
    assert client.get("/reports/sales?export=tally").status_code == 200


def test_carton_unit_order_and_offline_sync_rollback_isolation(client, app):
    login_as(client, "salesman_a")
    with app.app_context():
        cust = Customer.query.filter_by(code="CUST-RET-A").first()
        mrk = Product.query.filter_by(sku="MRK-200G").first()
        cid, pid = cust.id, mrk.id

    # Place order via mobile form in cartons (2 cartons * 20 pkts/carton = 40 packets)
    r = client.post(
        "/sales/mobile",
        data={
            "customer_id": cid,
            "product_id[]": [str(pid)],
            "quantity[]": ["2"],
            "unit[]": ["carton"],
        },
        follow_redirects=True,
    )
    assert r.status_code == 200
    with app.app_context():
        order = SalesOrder.query.order_by(SalesOrder.id.desc()).first()
        assert order.items[0].quantity == Decimal("40.000")
        assert order.total_amount == Decimal("2100.00")

    # Offline batch with 1 failing entry must roll back cleanly so next valid entry still succeeds
    sync_resp = client.post(
        "/sales/api/sync",
        json={
            "orders": [
                {
                    "client_offline_id": "bad-off-1",
                    "customer_id": 99999,
                    "items": [{"product_id": pid, "quantity": 5}],
                },
                {
                    "client_offline_id": "good-off-2",
                    "customer_id": cid,
                    "items": [{"product_id": pid, "quantity": 1, "unit": "carton"}],
                },
            ]
        },
    ).get_json()
    assert len(sync_resp["errors"]) == 1
    assert len(sync_resp["synced"]) == 1
    assert sync_resp["synced"][0]["created"] is True
