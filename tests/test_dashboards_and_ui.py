from tests.conftest import login_as


def test_role_dashboards_and_charts_api(client):
    login_as(client, "owner")
    assert client.get("/dashboard/owner").status_code == 200
    charts = client.get("/api/dashboard/charts").get_json()
    assert "fg_stock" in charts
    assert "rm_stock" in charts
    assert "production_yield" in charts
    assert "receivables" in charts

    client.post("/logout")
    login_as(client, "admin")
    assert client.get("/dashboard/admin").status_code == 200
    assert client.get("/users").status_code == 200
    assert client.get("/inventory/").status_code == 200
    assert client.get("/inventory/ledger").status_code == 200
    assert client.get("/masters/products").status_code == 200
    assert client.get("/masters/customers").status_code == 200
    assert client.get("/masters/suppliers").status_code == 200
    assert client.get("/masters/materials").status_code == 200
    assert client.get("/masters/boms").status_code == 200

    # Inventory adjustment adds audit trail & ledger movement
    adj_resp = client.post(
        "/inventory/adjust",
        data={"target": "rm_1", "qty_delta": "5", "reason": "Audit physical excess"},
        follow_redirects=True,
    )
    assert b"Audit physical excess" in adj_resp.data

    client.post("/logout")
    login_as(client, "supervisor")
    assert client.get("/dashboard/production").status_code == 200
    assert client.get("/production/planner").status_code == 200
    # Bilingual Tamil floor toggle
    lang_resp = client.post("/set-lang/ta", follow_redirects=True)
    assert lang_resp.status_code == 200
