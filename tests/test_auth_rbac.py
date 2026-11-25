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

    client.post("/logout")
    resp = login_as(client, "owner")
    assert resp.status_code == 302
    home_resp = client.get(resp.headers["Location"], follow_redirects=False)
    assert home_resp.status_code == 302
    assert "/dashboard/owner" in home_resp.headers["Location"]


def test_rbac_enforcement_on_backend_routes(client):
    # Salesman cannot access purchases, user management, or monthly reports
    login_as(client, "salesman_a")
    assert client.get("/purchases/new").status_code == 403
    assert client.get("/users").status_code == 403
    assert client.get("/reports/").status_code == 403
    assert client.get("/production/new").status_code == 403
    assert client.get("/sales/mobile").status_code == 200

    # Accountant has read-only access to reports, blocked from mutations
    client.post("/logout")
    login_as(client, "auditor")
    assert client.get("/reports/").status_code == 200
    assert client.get("/reports/audit-log").status_code == 200
    assert client.get("/purchases/new").status_code == 403
    assert client.post("/billing/payments", data={"invoice_id": 1, "amount": 100}).status_code == 403
    assert client.post("/masters/products", data={"sku": "X", "name": "X"}).status_code == 403

    # Production supervisor cannot approve orders or access reports/audit
    client.post("/logout")
    login_as(client, "supervisor")
    assert client.get("/dashboard/production").status_code == 200
    assert client.get("/production/new").status_code == 200
    assert client.get("/reports/").status_code == 403
    assert client.get("/users").status_code == 403
