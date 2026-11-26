from app.models import Customer, Product, Role, SalesOrder, User
from app.services.billing import generate_gst_invoice
from app.services.sales import approve_sales_order, create_sales_order
from tests.conftest import login_as


def test_login_and_role_redirects(client):
    resp = client.post(
        "/login",
        data={"username": "salesman_a", "password": "wrong"},
        follow_redirects=True,
    )
    assert b"Invalid username or password" in resp.data

    resp = login_as(client, "salesman_a")
    assert resp.status_code == 302
    home_resp = client.get(resp.headers["Location"], follow_redirects=False)
    assert home_resp.status_code == 302
    assert "/sales/mobile" in home_resp.headers["Location"]

    # Login by email address (case-insensitive)
    client.post("/logout")
    resp = login_as(client, "OWNER@srikaverisnacks.example")
    assert resp.status_code == 302
    home_resp = client.get(resp.headers["Location"], follow_redirects=False)
    assert home_resp.status_code == 302
    assert "/dashboard/owner" in home_resp.headers["Location"]


def test_rbac_enforcement_on_backend_routes(client, app):
    # Salesman cannot access purchases, user management, queues, dashboards, inventory, or monthly reports
    login_as(client, "salesman_a")
    assert client.get("/purchases/new").status_code == 403
    assert client.get("/users").status_code == 403
    assert client.get("/reports/").status_code == 403
    assert client.get("/production/new").status_code == 403
    assert client.get("/sales/orders").status_code == 403
    assert client.get("/dashboard/admin").status_code == 403
    assert client.get("/dashboard/owner").status_code == 403
    assert client.get("/dashboard/production").status_code == 403
    assert client.get("/inventory/").status_code == 403
    assert client.get("/sales/mobile").status_code == 200

    # Cross-salesman isolation: salesman_b cannot view salesman_a's order or invoice
    with app.app_context():
        ret_a = Customer.query.filter_by(code="CUST-RET-A").first()
        mrk = Product.query.filter_by(sku="MRK-200G").first()
        sman_a = User.query.filter_by(username="salesman_a").first()
        admin = User.query.filter_by(username="admin").first()
        order_a, _ = create_sales_order(ret_a.id, sman_a.id, [{"product_id": mrk.id, "quantity": 10}], user=sman_a)
        approve_sales_order(order_a.id, admin)
        inv_a = generate_gst_invoice(order_a.id, admin)
        order_a_id = order_a.id
        inv_a_id = inv_a.id

    client.post("/logout")
    login_as(client, "salesman_b")
    assert client.get(f"/sales/orders/{order_a_id}").status_code == 403
    assert client.get(f"/billing/invoices/{inv_a_id}").status_code == 403
    assert client.get(f"/billing/invoices/{inv_a_id}/pdf").status_code == 403

    # Accountant has read-only access to reports, blocked from all mutations
    client.post("/logout")
    login_as(client, "auditor")
    assert client.get("/reports/").status_code == 200
    assert client.get("/reports/audit-log").status_code == 200
    assert client.get("/purchases/new").status_code == 403
    assert client.post("/billing/payments", data={"invoice_id": inv_a_id, "amount": 100}).status_code == 403
    assert client.post("/masters/products", data={"sku": "X", "name": "X"}).status_code == 403
    assert client.get("/inventory/adjust").status_code == 403

    # Production supervisor cannot approve orders, access reports/audit, or manage users
    client.post("/logout")
    login_as(client, "supervisor")
    assert client.get("/dashboard/production").status_code == 200
    assert client.get("/production/new").status_code == 200
    assert client.get("/reports/").status_code == 403
    assert client.get("/users").status_code == 403

    # Owner cannot perform admin-only mutations
    client.post("/logout")
    login_as(client, "owner")
    assert client.get("/dashboard/owner").status_code == 200
    assert client.get("/users").status_code == 403
    assert client.get("/inventory/adjust").status_code == 403
    assert client.post("/billing/payments", data={"invoice_id": inv_a_id, "amount": 100}).status_code == 403


def test_admin_user_management_duplicate_email_and_reset(client, app):
    login_as(client, "admin")
    with app.app_context():
        sales_role_id = Role.query.filter_by(name="salesman").first().id
        owner_id = User.query.filter_by(username="owner").first().id

    # Duplicate email must flash safely instead of raising IntegrityError
    resp = client.post(
        "/users",
        data={
            "action": "create",
            "username": "new_sman",
            "full_name": "Duplicate Email User",
            "email": "OWNER@srikaverisnacks.example",
            "role_id": sales_role_id,
            "password": "Password@123",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"already registered" in resp.data

    # Password reset works cleanly
    resp = client.post(
        "/users",
        data={"action": "reset_password", "user_id": owner_id, "new_password": "NewPass@123"},
        follow_redirects=True,
    )
    assert b"Password updated" in resp.data
    client.post("/logout")
    assert login_as(client, "owner", "NewPass@123").status_code == 302
