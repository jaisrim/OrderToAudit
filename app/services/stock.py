from datetime import date
from decimal import Decimal

from sqlalchemy import func

from app.extensions import db
from app.models import (
    Product,
    RawMaterial,
    StockBalance,
    StockMovement,
    round_qty,
    round_rate,
    to_decimal,
)
from app.services.units import convert_qty


class InsufficientStockError(ValueError):
    """Raised when an operation would drive stock negative."""

    def __init__(self, item_name: str, available: Decimal, required: Decimal, unit: str):
        self.item_name = item_name
        self.available = round_qty(available)
        self.required = round_qty(required)
        self.shortage = round_qty(required - available)
        self.unit = unit
        super().__init__(
            f"Insufficient stock for {item_name}: available {self.available} {unit}, "
            f"required {self.required} {unit} (short by {self.shortage} {unit})."
        )


def _get_item_meta(item_type: str, item_id: int):
    if item_type == "raw_material":
        item = db.session.get(RawMaterial, item_id)
        if not item:
            raise ValueError(f"Raw material #{item_id} not found.")
        return item.name, item.unit, item.current_avg_rate
    if item_type == "product":
        item = db.session.get(Product, item_id)
        if not item:
            raise ValueError(f"Product #{item_id} not found.")
        return item.name, item.unit, Decimal("0.0000")
    raise ValueError(f"Unknown stock item_type: {item_type}")


def get_or_create_balance(item_type: str, item_id: int) -> StockBalance:
    if item_type == "raw_material":
        bal = StockBalance.query.filter_by(item_type="raw_material", raw_material_id=item_id).first()
    elif item_type == "product":
        bal = StockBalance.query.filter_by(item_type="product", product_id=item_id).first()
    else:
        raise ValueError(f"Unknown item_type: {item_type}")

    if bal is None:
        _, unit, avg_rate = _get_item_meta(item_type, item_id)
        bal = StockBalance(
            item_type=item_type,
            raw_material_id=item_id if item_type == "raw_material" else None,
            product_id=item_id if item_type == "product" else None,
            opening_qty=Decimal("0.000"),
            current_qty=Decimal("0.000"),
            unit=unit,
            avg_unit_cost=round_rate(avg_rate),
        )
        db.session.add(bal)
        db.session.flush()
    return bal


def get_current_qty(item_type: str, item_id: int) -> Decimal:
    bal = get_or_create_balance(item_type, item_id)
    return round_qty(bal.current_qty)


def set_opening_balance(
    item_type: str,
    item_id: int,
    opening_qty,
    unit_cost=Decimal("0.0000"),
    movement_date: date | None = None,
    batch_no: str | None = None,
    expiry_date: date | None = None,
    user=None,
) -> StockBalance:
    qty = round_qty(opening_qty)
    cost = round_rate(unit_cost)
    bal = get_or_create_balance(item_type, item_id)
    existing_open = StockMovement.query.filter_by(
        item_type=item_type,
        raw_material_id=item_id if item_type == "raw_material" else None,
        product_id=item_id if item_type == "product" else None,
        movement_type="OPENING",
    ).first()
    if existing_open:
        return bal

    bal.opening_qty = qty
    bal.avg_unit_cost = cost
    if item_type == "raw_material":
        rm = db.session.get(RawMaterial, item_id)
        rm.current_avg_rate = cost

    if qty > Decimal("0"):
        record_movement(
            item_type=item_type,
            item_id=item_id,
            movement_type="OPENING",
            qty_delta=qty,
            unit=bal.unit,
            unit_cost=cost,
            source_type="Seed",
            source_id=item_id,
            source_ref="OPENING",
            movement_date=movement_date or date.today(),
            batch_no=batch_no,
            expiry_date=expiry_date,
            notes="Opening stock balance",
            user=user,
        )
    return bal


def record_movement(
    item_type: str,
    item_id: int,
    movement_type: str,
    qty_delta,
    unit: str,
    unit_cost,
    source_type: str,
    source_id: int | None,
    source_ref: str,
    movement_date: date | None = None,
    batch_no: str | None = None,
    expiry_date: date | None = None,
    notes: str = "",
    user=None,
    allow_negative: bool = False,
) -> StockMovement:
    """Atomically update StockBalance and append an immutable StockMovement ledger row."""
    item_name, base_unit, _ = _get_item_meta(item_type, item_id)
    bal = get_or_create_balance(item_type, item_id)

    packets_per_carton = 20
    pack_weight = None
    if item_type == "product":
        prod = db.session.get(Product, item_id)
        packets_per_carton = prod.packets_per_carton
        pack_weight = prod.pack_weight_grams

    converted_delta = convert_qty(
        qty_delta,
        unit,
        base_unit,
        packets_per_carton=packets_per_carton,
        pack_weight_grams=pack_weight,
    )
    new_qty = round_qty(to_decimal(bal.current_qty) + converted_delta)
    if not allow_negative and new_qty < Decimal("0.000"):
        raise InsufficientStockError(
            item_name=item_name,
            available=to_decimal(bal.current_qty),
            required=abs(converted_delta),
            unit=base_unit,
        )

    bal.current_qty = new_qty
    movement = StockMovement(
        movement_date=movement_date or date.today(),
        item_type=item_type,
        raw_material_id=item_id if item_type == "raw_material" else None,
        product_id=item_id if item_type == "product" else None,
        movement_type=movement_type,
        qty_delta=converted_delta,
        unit=base_unit,
        unit_cost=round_rate(unit_cost),
        balance_after=new_qty,
        batch_no=batch_no,
        expiry_date=expiry_date,
        source_type=source_type,
        source_id=source_id,
        source_ref=source_ref,
        notes=notes,
        created_by_id=user.id if user else None,
    )
    db.session.add(movement)
    return movement


def reconcile_all_balances() -> list[dict]:
    """Compare every StockBalance.current_qty against sum(StockMovement.qty_delta)."""
    results = []
    balances = StockBalance.query.order_by(StockBalance.item_type, StockBalance.id).all()
    for bal in balances:
        q = db.session.query(func.coalesce(func.sum(StockMovement.qty_delta), 0))
        if bal.item_type == "raw_material":
            q = q.filter(
                StockMovement.item_type == "raw_material",
                StockMovement.raw_material_id == bal.raw_material_id,
            )
            name = bal.raw_material.name
            code = bal.raw_material.code
            sub_type = bal.raw_material.material_type
        else:
            q = q.filter(
                StockMovement.item_type == "product",
                StockMovement.product_id == bal.product_id,
            )
            name = bal.product.name
            code = bal.product.sku
            sub_type = "finished_goods"

        # ExactDecimal returns Decimal values when queried directly, or int scaled when summed in SQL.
        # Summing in Python from movements avoids SQL-level BigInteger scaling ambiguity.
        movements = (
            StockMovement.query.filter_by(
                item_type=bal.item_type,
                raw_material_id=bal.raw_material_id,
                product_id=bal.product_id,
            ).all()
        )
        ledger_qty = round_qty(sum((m.qty_delta for m in movements), Decimal("0.000")))
        balance_qty = round_qty(bal.current_qty)
        diff = round_qty(balance_qty - ledger_qty)
        results.append(
            {
                "balance_id": bal.id,
                "item_type": bal.item_type,
                "sub_type": sub_type,
                "code": code,
                "name": name,
                "unit": bal.unit,
                "balance_qty": balance_qty,
                "ledger_qty": ledger_qty,
                "diff": diff,
                "is_reconciled": diff == Decimal("0.000"),
                "avg_unit_cost": bal.avg_unit_cost,
            }
        )
    return results


def get_low_stock_alerts() -> dict:
    """Return raw materials, packaging, and finished goods at or below reorder level."""
    rm_alerts = []
    for rm in RawMaterial.query.filter_by(is_active=True).order_by(RawMaterial.name).all():
        qty = get_current_qty("raw_material", rm.id)
        if qty <= rm.reorder_level:
            rm_alerts.append(
                {
                    "id": rm.id,
                    "code": rm.code,
                    "name": rm.name,
                    "material_type": rm.material_type,
                    "current_qty": qty,
                    "reorder_level": rm.reorder_level,
                    "unit": rm.unit,
                }
            )

    fg_alerts = []
    for prod in Product.query.filter_by(is_active=True).order_by(Product.name).all():
        qty = get_current_qty("product", prod.id)
        if qty <= prod.reorder_level:
            fg_alerts.append(
                {
                    "id": prod.id,
                    "sku": prod.sku,
                    "name": prod.name,
                    "current_qty": qty,
                    "reorder_level": prod.reorder_level,
                    "unit": prod.unit,
                }
            )

    return {"raw_materials": rm_alerts, "finished_goods": fg_alerts}
