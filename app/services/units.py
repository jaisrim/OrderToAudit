from decimal import Decimal, ROUND_HALF_UP


UNIT_ALIASES = {
    "kg": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "g": "g",
    "gm": "g",
    "gms": "g",
    "gram": "g",
    "grams": "g",
    "l": "litre",
    "lt": "litre",
    "ltr": "litre",
    "litre": "litre",
    "litres": "litre",
    "liter": "litre",
    "liters": "litre",
    "ml": "ml",
    "millilitre": "ml",
    "milliliter": "ml",
    "pc": "piece",
    "pcs": "piece",
    "piece": "piece",
    "pieces": "piece",
    "pkt": "packet",
    "pkts": "packet",
    "packet": "packet",
    "packets": "packet",
    "carton": "carton",
    "cartons": "carton",
    "ctn": "carton",
    "box": "carton",
}

MASS_UNITS = {"kg": Decimal("1000"), "g": Decimal("1")}
VOLUME_UNITS = {"litre": Decimal("1000"), "ml": Decimal("1")}


class UnitConversionError(ValueError):
    """Raised when converting between incompatible units."""


def normalize_unit(unit: str) -> str:
    if not unit:
        raise UnitConversionError("Unit cannot be empty.")
    key = unit.strip().lower()
    if key not in UNIT_ALIASES:
        raise UnitConversionError(f"Unsupported unit: {unit}")
    return UNIT_ALIASES[key]


def compatible_units(base_unit: str) -> list[str]:
    norm = normalize_unit(base_unit)
    if norm in MASS_UNITS:
        return ["kg", "g"]
    if norm in VOLUME_UNITS:
        return ["litre", "ml"]
    if norm in ("packet", "carton"):
        return ["packet", "carton"]
    return [norm]


def convert_qty(
    qty,
    from_unit: str,
    to_unit: str,
    packets_per_carton: int = 20,
    pack_weight_grams=None,
) -> Decimal:
    """Convert quantities accurately using Decimal arithmetic.

    Supports kg <-> g, litre <-> ml, carton <-> packet/piece,
    and packet <-> g/kg when pack_weight_grams is provided.
    """
    dec_qty = Decimal(str(qty))
    src = normalize_unit(from_unit)
    dst = normalize_unit(to_unit)

    if src == dst:
        return dec_qty.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    if src in MASS_UNITS and dst in MASS_UNITS:
        grams = dec_qty * MASS_UNITS[src]
        return (grams / MASS_UNITS[dst]).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    if src in VOLUME_UNITS and dst in VOLUME_UNITS:
        ml = dec_qty * VOLUME_UNITS[src]
        return (ml / VOLUME_UNITS[dst]).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    ppc = Decimal(str(packets_per_carton or 20))
    if src == "carton" and dst in ("packet", "piece"):
        return (dec_qty * ppc).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    if src in ("packet", "piece") and dst == "carton":
        return (dec_qty / ppc).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    if {src, dst} == {"packet", "piece"}:
        return dec_qty.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    if pack_weight_grams is not None:
        pwg = Decimal(str(pack_weight_grams))
        if src == "packet" and dst in MASS_UNITS:
            grams = dec_qty * pwg
            return (grams / MASS_UNITS[dst]).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        if src in MASS_UNITS and dst == "packet":
            grams = dec_qty * MASS_UNITS[src]
            return (grams / pwg).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

    raise UnitConversionError(f"Cannot convert from '{from_unit}' to '{to_unit}'.")
