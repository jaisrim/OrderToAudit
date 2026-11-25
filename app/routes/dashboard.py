from datetime import date
from decimal import Decimal

from flask import Blueprint, jsonify, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.decorators import roles_required
from app.models import (
    Invoice,
    Product,
    ProductionRun,
    RawMaterial,
    SalesOrder,
    round_money,
)
from app.services.sales import get_production_demand_plan
from app.services.stock import get_current_qty, get_low_stock_alerts

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
@login_required
def home():
    role = current_user.role_name
    if role == "salesman":
        return redirect(url_for("sales.mobile_order"))
    if role == "production":
        return redirect(url_for("dashboard.production_home"))
    if role == "accountant":
        return redirect(url_for("reports.index"))
    if role == "admin":
        return redirect(url_for("dashboard.admin_home"))
    return redirect(url_for("dashboard.owner_home"))


@dashboard_bp.route("/dashboard/owner")
@login_required
@roles_required("owner", "admin", "accountant")
def owner_home():
    today = date.today()
    month_start = today.replace(day=1)

    active_invoices = Invoice.query.filter(
        Invoice.invoice_date >= month_start,
        Invoice.status != "cancelled",
    ).all()
    total_sales = round_money(sum((i.total_amount for i in active_invoices), Decimal("0.00")))

    all_open_invoices = Invoice.query.filter(Invoice.status.in_(["unpaid", "partial"])).all()
    total_outstanding = round_money(
        sum((i.outstanding_amount for i in all_open_invoices), Decimal("0.00"))
    )

    today_orders = SalesOrder.query.filter(SalesOrder.order_date == today).count()
    pending_orders = SalesOrder.query.filter(SalesOrder.status == "submitted").count()
    recent_orders = SalesOrder.query.order_by(SalesOrder.id.desc()).limit(8).all()

    completed_runs = (
        ProductionRun.query.filter(ProductionRun.status == "completed")
        .order_by(ProductionRun.id.desc())
        .limit(10)
        .all()
    )
    total_produced_packets = sum((r.actual_good_qty for r in completed_runs), Decimal("0.000"))

    variance_alerts = []
    for r in completed_runs:
        if r.is_yield_flagged:
            variance_alerts.append(
                {
                    "run_no": r.run_no,
                    "product": r.product.name,
                    "type": "Yield Variance",
                    "detail": f"{r.actual_good_qty:.0f} vs {r.expected_output_qty:.0f} expected ({r.yield_variance_pct}%)",
                }
            )
        for mc in r.consumptions:
            if mc.is_variance_flagged:
                variance_alerts.append(
                    {
                        "run_no": r.run_no,
                        "product": r.product.name,
                        "type": f"Material Variance ({mc.raw_material.name})",
                        "detail": f"{mc.total_consumed_qty} vs {mc.planned_qty} {mc.unit} ({mc.variance_pct}%)",
                    }
                )

    low_stock = get_low_stock_alerts()

    raw_stocks = [
        {
            "name": rm.name,
            "type": rm.material_type,
            "qty": get_current_qty("raw_material", rm.id),
            "unit": rm.unit,
            "reorder": rm.reorder_level,
        }
        for rm in RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.id).all()
    ]
    fg_stocks = [
        {
            "name": p.name,
            "sku": p.sku,
            "qty": get_current_qty("product", p.id),
            "unit": p.unit,
            "price": p.selling_price,
        }
        for p in Product.query.filter_by(is_active=True).order_by(Product.id).all()
    ]

    return render_template(
        "dashboard/owner.html",
        total_sales=total_sales,
        total_outstanding=total_outstanding,
        today_orders=today_orders,
        pending_orders=pending_orders,
        total_produced_packets=total_produced_packets,
        recent_orders=recent_orders,
        completed_runs=completed_runs,
        variance_alerts=variance_alerts,
        low_stock=low_stock,
        raw_stocks=raw_stocks,
        fg_stocks=fg_stocks,
    )


@dashboard_bp.route("/api/dashboard/charts")
@login_required
@roles_required("owner", "admin", "accountant")
def owner_charts_data():
    products = Product.query.filter_by(is_active=True).order_by(Product.id).all()
    fg_labels = [p.name for p in products]
    fg_values = [float(get_current_qty("product", p.id)) for p in products]

    rms = RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.id).limit(6).all()
    rm_labels = [f"{r.name} ({r.unit})" for r in rms]
    rm_values = [float(get_current_qty("raw_material", r.id)) for r in rms]

    runs = (
        ProductionRun.query.filter_by(status="completed")
        .order_by(ProductionRun.id.asc())
        .limit(8)
        .all()
    )
    run_labels = [r.run_no for r in runs]
    run_expected = [float(r.expected_output_qty) for r in runs]
    run_actual = [float(r.actual_good_qty) for r in runs]

    invoices = Invoice.query.filter(Invoice.status != "cancelled").all()
    collected = float(sum((i.paid_amount for i in invoices), Decimal("0.00")))
    outstanding = float(sum((i.outstanding_amount for i in invoices), Decimal("0.00")))

    return jsonify(
        {
            "fg_stock": {"labels": fg_labels, "values": fg_values},
            "rm_stock": {"labels": rm_labels, "values": rm_values},
            "production_yield": {
                "labels": run_labels,
                "expected": run_expected,
                "actual": run_actual,
            },
            "receivables": {
                "labels": ["Collected (Rs.)", "Outstanding (Rs.)"],
                "values": [collected, outstanding],
            },
        }
    )


@dashboard_bp.route("/dashboard/admin")
@login_required
@roles_required("admin", "owner")
def admin_home():
    submitted_orders = (
        SalesOrder.query.filter_by(status="submitted")
        .order_by(SalesOrder.id.desc())
        .all()
    )
    approved_orders = (
        SalesOrder.query.filter_by(status="approved")
        .order_by(SalesOrder.id.desc())
        .all()
    )
    pending_dispatch = (
        SalesOrder.query.filter_by(status="invoiced")
        .order_by(SalesOrder.id.desc())
        .all()
    )
    open_invoices = Invoice.query.filter(Invoice.status.in_(["unpaid", "partial"])).all()
    low_stock = get_low_stock_alerts()

    return render_template(
        "dashboard/admin.html",
        submitted_orders=submitted_orders,
        approved_orders=approved_orders,
        pending_dispatch=pending_dispatch,
        open_invoices=open_invoices,
        low_stock=low_stock,
    )


@dashboard_bp.route("/dashboard/production")
@login_required
@roles_required("production", "admin", "owner")
def production_home():
    in_progress_runs = (
        ProductionRun.query.filter_by(status="in_progress")
        .order_by(ProductionRun.id.desc())
        .all()
    )
    recent_completed = (
        ProductionRun.query.filter_by(status="completed")
        .order_by(ProductionRun.id.desc())
        .limit(8)
        .all()
    )
    demand_plan = get_production_demand_plan()
    low_stock = get_low_stock_alerts()
    raw_stocks = [
        {"rm": rm, "qty": get_current_qty("raw_material", rm.id)}
        for rm in RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.material_type, RawMaterial.name).all()
    ]
    return render_template(
        "dashboard/production.html",
        in_progress_runs=in_progress_runs,
        recent_completed=recent_completed,
        demand_plan=demand_plan,
        low_stock=low_stock,
        raw_stocks=raw_stocks,
    )
