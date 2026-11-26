from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask import current_app

from app.extensions import db
from app.models import (
    BOM,
    Expense,
    MaterialConsumption,
    Product,
    ProductionRun,
    RawMaterial,
    round_money,
    round_qty,
    round_rate,
    to_decimal,
    utcnow,
)
from app.services.audit import record_audit
from app.services.sequences import next_doc_number
from app.services.stock import get_or_create_balance, record_movement
from app.services.units import convert_qty


def _tolerance_pct() -> Decimal:
    try:
        return to_decimal(current_app.config.get("VARIANCE_TOLERANCE_PCT", "3.0"))
    except RuntimeError:
        return Decimal("3.0")


def _calc_variance_pct(actual: Decimal, planned: Decimal) -> Decimal:
    if planned <= Decimal("0"):
        return Decimal("0.00")
    pct = ((actual - planned) / planned) * Decimal("100")
    return pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def start_production_run(
    product_id: int,
    batch_count,
    run_date: date | None = None,
    issued_overrides: dict[int, tuple] | None = None,
    batch_no: str | None = None,
    notes: str = "",
    user=None,
) -> ProductionRun:
    """Create an in-progress ProductionRun with BOM planned quantities and initial issued qty."""
    product = db.session.get(Product, product_id)
    if not product:
        raise ValueError("Product not found.")
    bom = product.active_bom
    if not bom:
        raise ValueError(f"No active Bill of Materials (BOM) found for {product.name}.")

    batches = round_qty(batch_count)
    if batches <= Decimal("0"):
        raise ValueError("Batch count must be positive.")

    r_date = run_date or date.today()
    run_no = next_doc_number(ProductionRun, "run_no", "PR", r_date)
    if not batch_no:
        batch_no = f"{product.sku}-{r_date.strftime('%Y%m%d')}-{run_no.rsplit('/', 1)[-1]}"

    expiry_date = r_date + timedelta(days=product.shelf_life_days or 60)
    expected_yield = round_qty(to_decimal(bom.expected_yield_packets) * batches)

    run = ProductionRun(
        run_no=run_no,
        product_id=product.id,
        bom_id=bom.id,
        batch_count=batches,
        batch_no=batch_no,
        expiry_date=expiry_date,
        run_date=r_date,
        status="in_progress",
        expected_output_qty=expected_yield,
        notes=notes.strip(),
        created_by_id=user.id if user else 1,
    )
    db.session.add(run)
    db.session.flush()

    issued_overrides = issued_overrides or {}
    tol = _tolerance_pct()

    for b_item in bom.items:
        rm = b_item.raw_material
        planned = round_qty(to_decimal(b_item.qty_per_batch) * batches)
        # Convert BOM unit to RM base stock unit if different
        planned_base = convert_qty(planned, b_item.unit, rm.unit)

        if rm.id in issued_overrides:
            raw_qty, raw_unit = issued_overrides[rm.id]
            actual_base = convert_qty(raw_qty, raw_unit or rm.unit, rm.unit)
        else:
            actual_base = planned_base

        var_qty = round_qty(actual_base - planned_base)
        var_pct = _calc_variance_pct(actual_base, planned_base)

        bal = get_or_create_balance("raw_material", rm.id)
        unit_cost = to_decimal(bal.avg_unit_cost)

        mc = MaterialConsumption(
            production_run_id=run.id,
            raw_material_id=rm.id,
            planned_qty=planned_base,
            actual_qty=actual_base,
            wastage_qty=Decimal("0.000"),
            total_consumed_qty=actual_base,
            unit=rm.unit,
            variance_qty=var_qty,
            variance_pct=var_pct,
            is_variance_flagged=abs(var_pct) > tol,
            unit_cost=unit_cost,
            total_cost=round_money(actual_base * unit_cost),
        )
        db.session.add(mc)

    record_audit(
        action="CREATE",
        entity_type="ProductionRun",
        entity_id=run.id,
        entity_ref=run.run_no,
        details=f"Started production run {run.run_no} for {product.name} ({batches} batches)",
        user=user,
    )
    db.session.commit()
    return run


def complete_production_run(
    run_id: int,
    actual_good_qty,
    consumption_updates: dict[int, dict] | None = None,
    notes: str | None = None,
    user=None,
) -> ProductionRun:
    """Complete a production run atomically: deduct raw/packaging stock, add FG stock, compute variances & cost."""
    run = db.session.get(ProductionRun, run_id)
    if not run:
        raise ValueError("Production run not found.")
    if run.status == "completed":
        raise ValueError(f"Production run {run.run_no} is already completed.")
    if run.status == "cancelled":
        raise ValueError(f"Production run {run.run_no} was cancelled.")

    good_qty = round_qty(actual_good_qty)
    if good_qty < Decimal("0"):
        raise ValueError("Actual good output cannot be negative.")

    consumption_updates = consumption_updates or {}
    tol = _tolerance_pct()
    total_mat_cost = Decimal("0.00")

    for mc in run.consumptions:
        rm = mc.raw_material
        upd = consumption_updates.get(rm.id)
        if upd:
            u_unit = upd.get("unit") or rm.unit
            if "actual_qty" in upd and upd["actual_qty"] is not None:
                mc.actual_qty = convert_qty(upd["actual_qty"], u_unit, rm.unit)
            if "wastage_qty" in upd and upd["wastage_qty"] is not None:
                mc.wastage_qty = convert_qty(upd["wastage_qty"], u_unit, rm.unit)

        if mc.actual_qty < Decimal("0") or mc.wastage_qty < Decimal("0"):
            raise ValueError(f"Consumption and wastage for {rm.name} cannot be negative.")

        mc.total_consumed_qty = round_qty(mc.actual_qty + mc.wastage_qty)
        mc.variance_qty = round_qty(mc.total_consumed_qty - mc.planned_qty)
        mc.variance_pct = _calc_variance_pct(mc.total_consumed_qty, mc.planned_qty)
        mc.is_variance_flagged = abs(mc.variance_pct) > tol

        bal = get_or_create_balance("raw_material", rm.id)
        mc.unit_cost = to_decimal(bal.avg_unit_cost)
        mc.total_cost = round_money(mc.total_consumed_qty * mc.unit_cost)
        total_mat_cost = round_money(total_mat_cost + mc.total_cost)

        # Deduct good/used material issue
        if mc.actual_qty > Decimal("0"):
            record_movement(
                item_type="raw_material",
                item_id=rm.id,
                movement_type="PRODUCTION_ISSUE",
                qty_delta=-mc.actual_qty,
                unit=rm.unit,
                unit_cost=mc.unit_cost,
                source_type="ProductionRun",
                source_id=run.id,
                source_ref=run.run_no,
                movement_date=run.run_date,
                batch_no=run.batch_no,
                notes=f"Issued to {run.run_no} ({run.product.name})",
                user=user,
            )

        # Deduct wastage / damaged packaging separately for full auditability
        if mc.wastage_qty > Decimal("0"):
            record_movement(
                item_type="raw_material",
                item_id=rm.id,
                movement_type="PRODUCTION_WASTAGE",
                qty_delta=-mc.wastage_qty,
                unit=rm.unit,
                unit_cost=mc.unit_cost,
                source_type="ProductionRun",
                source_id=run.id,
                source_ref=run.run_no,
                movement_date=run.run_date,
                batch_no=run.batch_no,
                notes=f"Damaged / wastage in {run.run_no}",
                user=user,
            )

    run.actual_good_qty = good_qty
    run.yield_variance_qty = round_qty(good_qty - run.expected_output_qty)
    run.yield_variance_pct = _calc_variance_pct(good_qty, run.expected_output_qty)
    run.is_yield_flagged = abs(run.yield_variance_pct) > tol

    run.material_cost = total_mat_cost
    overhead_sum = sum((to_decimal(e.amount) for e in run.expenses), Decimal("0.00"))
    run.overhead_cost = round_money(overhead_sum)
    run.total_cost = round_money(run.material_cost + run.overhead_cost)
    run.cost_per_packet = (
        round_rate(run.total_cost / good_qty) if good_qty > Decimal("0") else Decimal("0.0000")
    )

    if good_qty > Decimal("0"):
        record_movement(
            item_type="product",
            item_id=run.product_id,
            movement_type="PRODUCTION_OUT",
            qty_delta=good_qty,
            unit=run.product.unit,
            unit_cost=run.cost_per_packet,
            source_type="ProductionRun",
            source_id=run.id,
            source_ref=run.run_no,
            movement_date=run.run_date,
            batch_no=run.batch_no,
            expiry_date=run.expiry_date,
            notes=f"Finished goods from {run.run_no} (Batch {run.batch_no})",
            user=user,
        )

    if notes is not None:
        run.notes = notes.strip()
    run.status = "completed"
    run.completed_by_id = user.id if user else None
    run.completed_at = utcnow()

    record_audit(
        action="COMPLETE",
        entity_type="ProductionRun",
        entity_id=run.id,
        entity_ref=run.run_no,
        details=(
            f"Completed {run.run_no}: actual {run.actual_good_qty} vs expected "
            f"{run.expected_output_qty} ({run.yield_variance_pct}% yield variance)"
        ),
        new_values={
            "actual_good_qty": str(run.actual_good_qty),
            "yield_variance_pct": str(run.yield_variance_pct),
            "cost_per_packet": str(run.cost_per_packet),
        },
        user=user,
    )
    db.session.commit()
    return run


def add_run_expense(
    category: str,
    description: str,
    amount,
    expense_date: date | None = None,
    production_run_id: int | None = None,
    user=None,
) -> Expense:
    """Record a factory overhead expense and recalculate linked ProductionRun cost per packet."""
    amt = round_money(amount)
    if amt <= Decimal("0"):
        raise ValueError("Expense amount must be positive.")

    exp = Expense(
        expense_date=expense_date or date.today(),
        category=category,
        description=description.strip(),
        amount=amt,
        production_run_id=production_run_id,
        created_by_id=user.id if user else 1,
    )
    db.session.add(exp)
    db.session.flush()

    if production_run_id:
        run = db.session.get(ProductionRun, production_run_id)
        if run:
            recalculate_run_costing(run)

    record_audit(
        action="CREATE",
        entity_type="Expense",
        entity_id=exp.id,
        entity_ref=f"EXP-{exp.id}",
        details=f"Added {category} expense ₹{amt}: {description}",
        new_values={"amount": str(amt), "production_run_id": production_run_id},
        user=user,
    )
    db.session.commit()
    return exp


def recalculate_run_costing(run: ProductionRun) -> None:
    """Recompute overhead_cost, total_cost, and cost_per_packet for a ProductionRun."""
    overhead_sum = sum((to_decimal(e.amount) for e in run.expenses), Decimal("0.00"))
    run.overhead_cost = round_money(overhead_sum)
    run.total_cost = round_money(to_decimal(run.material_cost) + run.overhead_cost)
    if to_decimal(run.actual_good_qty) > Decimal("0"):
        run.cost_per_packet = round_rate(run.total_cost / to_decimal(run.actual_good_qty))
        # Update StockBalance avg_unit_cost for the finished product as latest run cost
        fg_bal = get_or_create_balance("product", run.product_id)
        fg_bal.avg_unit_cost = run.cost_per_packet


def cancel_production_run(run_id: int, reason: str = "", user=None) -> ProductionRun:
    """Cancel an uncompleted (in_progress) production run safely."""
    run = db.session.get(ProductionRun, run_id)
    if not run:
        raise ValueError("Production run not found.")
    if run.status != "in_progress":
        raise ValueError(f"Only in-progress runs can be cancelled (current: {run.status}).")

    run.status = "cancelled"
    if reason and reason.strip():
        run.notes = f"{run.notes} [Cancelled: {reason.strip()}]".strip()

    record_audit(
        action="CANCEL",
        entity_type="ProductionRun",
        entity_id=run.id,
        entity_ref=run.run_no,
        details=f"Cancelled production run {run.run_no}: {reason or 'Cancelled on floor'}",
        user=user,
    )
    db.session.commit()
    return run
