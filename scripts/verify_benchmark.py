"""Standalone reproducible runner for the Section 5 Mandatory Benchmark Scenario."""
import os
import sys
from decimal import Decimal

# Ensure project root is importable when invoked as `python scripts/verify_benchmark.py`
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import Customer, Product, RawMaterial, Supplier, User
from app.seed import seed_benchmark_data
from app.services.billing import generate_gst_invoice, record_dispatch, record_payment
from app.services.production import add_run_expense, complete_production_run, start_production_run
from app.services.purchasing import create_purchase
from app.services.sales import (
    approve_sales_order,
    create_sales_order,
    get_order_stock_summary,
)
from app.services.stock import InsufficientStockError, get_current_qty, reconcile_all_balances


def run_verification():
    app = create_app(TestingConfig)
    with app.app_context():
        db.create_all()
        seed_benchmark_data(reset=False)

        admin = User.query.filter_by(username="admin").first()
        sup_user = User.query.filter_by(username="supervisor").first()
        sman_a = User.query.filter_by(username="salesman_a").first()
        sman_b = User.query.filter_by(username="salesman_b").first()

        sup1 = Supplier.query.filter_by(code="SUP-01").first()
        flour = RawMaterial.query.filter_by(code="RM-FLOUR").first()
        oil = RawMaterial.query.filter_by(code="RM-OIL").first()
        pouch = RawMaterial.query.filter_by(code="PKG-POUCH-200").first()
        carton = RawMaterial.query.filter_by(code="PKG-CARTON").first()
        mrk = Product.query.filter_by(sku="MRK-200G").first()
        ret_a = Customer.query.filter_by(code="CUST-RET-A").first()
        dist_b = Customer.query.filter_by(code="CUST-DIST-B").first()

        # 1. Purchase 60 kg flour at Rs. 45/kg
        create_purchase(
            sup1.id,
            [{"raw_material_id": flour.id, "quantity": 60, "unit": "kg", "unit_price": 45}],
            user=admin,
        )

        # 2-3. Start & complete production run
        run = start_production_run(
            mrk.id,
            batch_count=1,
            issued_overrides={oil.id: ("10.5", "litre")},
            user=sup_user,
        )
        complete_production_run(
            run.id,
            actual_good_qty=188,
            consumption_updates={
                pouch.id: {"actual_qty": 188, "wastage_qty": 6, "unit": "piece"},
                carton.id: {"actual_qty": 9, "wastage_qty": 0, "unit": "piece"},
            },
            user=sup_user,
        )
        fg_after_run = get_current_qty("product", mrk.id)

        # 4-5. Salesman A order -> Approve -> Invoice -> Dispatch
        order_a, _ = create_sales_order(
            ret_a.id, sman_a.id, [{"product_id": mrk.id, "quantity": 150}], user=sman_a
        )
        approve_sales_order(order_a.id, admin)
        inv_a = generate_gst_invoice(order_a.id, admin)
        record_dispatch(inv_a.id, admin, vehicle_no="TN-45-AB-1001")

        # 6. Salesman B order (120 pkts) -> Shortage check
        order_b, _ = create_sales_order(
            dist_b.id, sman_b.id, [{"product_id": mrk.id, "quantity": 120}], user=sman_b
        )
        summary_b = get_order_stock_summary(order_b)
        shortage_msg = ""
        try:
            approve_sales_order(order_b.id, admin)
        except InsufficientStockError as exc:
            shortage_msg = str(exc)

        # 7. Payment Rs. 4,000 from Retailer A
        record_payment(inv_a.id, "4000", "upi", admin, reference_no="UPI-BENCH-01")

        # 8. Labour Rs. 1,200 + Gas/Power Rs. 600
        add_run_expense("labour", "Production labour", "1200", production_run_id=run.id, user=admin)
        add_run_expense("gas_power", "Gas & electricity", "600", production_run_id=run.id, user=admin)

        flour_bal = get_current_qty("raw_material", flour.id)
        oil_bal = get_current_qty("raw_material", oil.id)
        pouch_bal = get_current_qty("raw_material", pouch.id)
        fg_after_dispatch = get_current_qty("product", mrk.id)
        oil_mc = next(m for m in run.consumptions if m.raw_material_id == oil.id)
        reconciled = all(r["is_reconciled"] for r in reconcile_all_balances())

        # Strict assertions against Section 5 Mandatory Benchmark targets
        assert flour_bal == Decimal("120.000"), f"Flour mismatch: {flour_bal}"
        assert oil_bal == Decimal("19.500"), f"Oil mismatch: {oil_bal}"
        assert pouch_bal == Decimal("306.000"), f"Pouch mismatch: {pouch_bal}"
        assert fg_after_run == Decimal("238.000"), f"FG after run mismatch: {fg_after_run}"
        assert fg_after_dispatch == Decimal("88.000"), f"FG after dispatch mismatch: {fg_after_dispatch}"
        assert run.yield_variance_pct == Decimal("-6.00") and run.is_yield_flagged
        assert oil_mc.variance_pct == Decimal("5.00") and oil_mc.is_variance_flagged
        assert inv_a.taxable_value == Decimal("7500.00")
        assert inv_a.cgst_amount == Decimal("187.50")
        assert inv_a.sgst_amount == Decimal("187.50")
        assert inv_a.total_amount == Decimal("7875.00")
        assert inv_a.outstanding_amount == Decimal("3875.00")
        assert summary_b["lines"][0]["shortage_qty"] == Decimal("32.000")
        assert summary_b["tax_type"] == "IGST" and summary_b["igst_amount"] == Decimal("300.00")
        assert run.cost_per_packet == Decimal("31.1436")
        assert reconciled is True

        print("=" * 68)
        print("NIT TRICHY ORDER-TO-AUDIT — SECTION 5 BENCHMARK VERIFICATION")
        print("=" * 68)
        print(f"Flour closing balance         : {flour_bal} kg (Expected: 120.000 kg)")
        print(f"Oil closing balance           : {oil_bal} L (Expected: 19.500 L)")
        print(f"Pouches closing balance       : {pouch_bal} pcs (Expected: 306.000 pcs)")
        print(f"Finished goods after run      : {fg_after_run} pkts (Expected: 238.000 pkts)")
        print(f"Finished goods after dispatch : {fg_after_dispatch} pkts (Expected: 88.000 pkts)")
        print(f"Yield variance                : {run.yield_variance_pct}% | Flagged={run.is_yield_flagged} (Expected: -6.00%, Flagged)")
        print(f"Oil consumption variance      : {oil_mc.variance_pct}% | Flagged={oil_mc.is_variance_flagged} (Expected: +5.00%, Flagged)")
        print(f"Retailer A invoice            : Taxable Rs.{inv_a.taxable_value} + CGST Rs.{inv_a.cgst_amount} + SGST Rs.{inv_a.sgst_amount} = Rs.{inv_a.total_amount}")
        print(f"Retailer A outstanding        : Rs.{inv_a.outstanding_amount} (Expected: Rs.3875.00)")
        print(f"Distributor B shortage check  : {shortage_msg}")
        print(f"Distributor B IGST preview    : {summary_b['tax_type']} Rs.{summary_b['igst_amount']} on Taxable Rs.{summary_b['taxable_value']}")
        print(f"Cost per packet (WAC + Direct): Rs.{run.cost_per_packet:.4f} (Rs.{run.cost_per_packet:.2f}) [Material Rs.{run.material_cost} + Overhead Rs.{run.overhead_cost} / {run.actual_good_qty:.0f} pkts]")
        print(f"Stock Ledger Reconciled       : {reconciled}")
        print("ALL BENCHMARK ASSERTIONS PASSED!")
        print("=" * 68)


if __name__ == "__main__":
    run_verification()
