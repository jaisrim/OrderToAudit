from decimal import Decimal

from app.models import Product, RawMaterial, User
from app.services.production import (
    add_run_expense,
    complete_production_run,
    start_production_run,
)
from app.services.stock import get_current_qty
from tests.conftest import login_as


def test_bom_production_variance_and_costing(app):
    with app.app_context():
        mrk = Product.query.filter_by(sku="MRK-200G").first()
        sup_user = User.query.filter_by(username="supervisor").first()
        oil = RawMaterial.query.filter_by(code="RM-OIL").first()

        run = start_production_run(
            product_id=mrk.id,
            batch_count=1,
            issued_overrides={oil.id: ("10.5", "litre")},
            user=sup_user,
        )
        assert run.expected_output_qty == Decimal("200.000")

        complete_production_run(
            run_id=run.id,
            actual_good_qty=188,
            consumption_updates={
                RawMaterial.query.filter_by(code="PKG-POUCH-200").first().id: {
                    "actual_qty": 188,
                    "wastage_qty": 6,
                    "unit": "piece",
                },
                RawMaterial.query.filter_by(code="PKG-CARTON").first().id: {
                    "actual_qty": 9,
                    "wastage_qty": 0,
                    "unit": "piece",
                },
            },
            user=sup_user,
        )

        assert run.status == "completed"
        assert run.yield_variance_pct == Decimal("-6.00")
        assert run.is_yield_flagged is True
        assert get_current_qty("product", mrk.id) == Decimal("238.000")

        add_run_expense("labour", "Shift labour", "1200", production_run_id=run.id, user=sup_user)
        assert run.overhead_cost == Decimal("1200.00")
        assert run.cost_per_packet > Decimal("0")


def test_bom_clone_pack_size_via_ui(client, app):
    login_as(client, "admin")
    # Create a 500g Murukku product
    resp = client.post(
        "/masters/products",
        data={
            "action": "create",
            "sku": "MRK-500G",
            "name": "Murukku 500g",
            "category": "Murukku",
            "hsn_code": "21069099",
            "pack_weight_grams": "500",
            "packets_per_carton": "10",
            "selling_price": "120",
            "gst_rate": "5",
            "reorder_level": "20",
        },
        follow_redirects=True,
    )
    assert b"Murukku 500g" in resp.data

    with app.app_context():
        mrk200 = Product.query.filter_by(sku="MRK-200G").first()
        mrk500 = Product.query.filter_by(sku="MRK-500G").first()
        bom200_id = mrk200.active_bom.id
        mrk500_id = mrk500.id

    resp = client.post(
        f"/masters/boms/{bom200_id}",
        data={"action": "clone_to_product", "target_product_id": mrk500_id},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        mrk500 = Product.query.filter_by(sku="MRK-500G").first()
        assert mrk500.active_bom is not None
        assert mrk500.active_bom.expected_yield_packets == Decimal("80.000")


def test_all_seed_categories_have_boms_and_run_cancel(client, app):
    with app.app_context():
        for sku in ["MRK-200G", "MIX-200G", "CHP-200G", "SWT-250G"]:
            prod = Product.query.filter_by(sku=sku).first()
            assert prod is not None and prod.active_bom is not None

        mrk = Product.query.filter_by(sku="MRK-200G").first()
        flour = RawMaterial.query.filter_by(code="RM-FLOUR").first()
        initial_flour = get_current_qty("raw_material", flour.id)
        mrk_id, flour_id = mrk.id, flour.id

    login_as(client, "supervisor")
    client.post(
        "/production/new",
        data={"product_id": mrk_id, "batch_count": "1"},
        follow_redirects=True,
    )
    with app.app_context():
        from app.models import ProductionRun

        run_id = ProductionRun.query.order_by(ProductionRun.id.desc()).first().id

    resp = client.post(
        f"/production/{run_id}",
        data={"action": "cancel", "reason": "Machine maintenance"},
        follow_redirects=True,
    )
    assert b"cancelled" in resp.data.lower()
    with app.app_context():
        from app.extensions import db
        from app.models import ProductionRun

        assert db.session.get(ProductionRun, run_id).status == "cancelled"
        assert get_current_qty("raw_material", flour_id) == initial_flour
