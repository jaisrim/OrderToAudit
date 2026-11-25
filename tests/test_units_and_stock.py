from decimal import Decimal
import pytest

from app.models import Product, RawMaterial
from app.services.stock import (
    InsufficientStockError,
    get_current_qty,
    reconcile_all_balances,
    record_movement,
)
from app.services.units import UnitConversionError, convert_qty


def test_unit_conversions():
    assert convert_qty(500, "g", "kg") == Decimal("0.500")
    assert convert_qty(1.2, "kg", "g") == Decimal("1200.000")
    assert convert_qty(500, "ml", "litre") == Decimal("0.500")
    assert convert_qty(9, "carton", "packet", packets_per_carton=20) == Decimal("180.000")
    assert convert_qty(200, "packet", "kg", pack_weight_grams=200) == Decimal("40.000")

    with pytest.raises(UnitConversionError):
        convert_qty(5, "kg", "litre")


def test_stock_ledger_and_negative_prevention(app):
    with app.app_context():
        flour = RawMaterial.query.filter_by(code="RM-FLOUR").first()
        assert get_current_qty("raw_material", flour.id) == Decimal("100.000")

        # Attempting to issue more than available raises InsufficientStockError
        with pytest.raises(InsufficientStockError) as exc:
            record_movement(
                item_type="raw_material",
                item_id=flour.id,
                movement_type="PRODUCTION_ISSUE",
                qty_delta=Decimal("-150.000"),
                unit="kg",
                unit_cost=flour.current_avg_rate,
                source_type="Test",
                source_id=1,
                source_ref="TEST-NEG",
            )
        assert exc.value.shortage == Decimal("50.000")

        # Sub-unit conversion on movement (e.g. 500 g = 0.500 kg)
        record_movement(
            item_type="raw_material",
            item_id=flour.id,
            movement_type="ADJUSTMENT",
            qty_delta=Decimal("-500"),
            unit="g",
            unit_cost=flour.current_avg_rate,
            source_type="Adjustment",
            source_id=1,
            source_ref="ADJ-1",
        )
        assert get_current_qty("raw_material", flour.id) == Decimal("99.500")

        # Reconciliation confirms balance == sum(movements)
        rec = reconcile_all_balances()
        assert all(r["is_reconciled"] for r in rec)
