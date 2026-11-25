from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from flask_login import UserMixin
from sqlalchemy import BigInteger, Index, UniqueConstraint
from sqlalchemy.types import TypeDecorator
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_decimal(value, default="0") -> Decimal:
    if value is None or value == "":
        return Decimal(default)
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def round_money(value) -> Decimal:
    return to_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def round_qty(value) -> Decimal:
    return to_decimal(value).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def round_rate(value) -> Decimal:
    return to_decimal(value).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


class ExactDecimal(TypeDecorator):
    """Store exact fixed-point decimals as scaled BigInteger (paisa/milli-units).

    Prevents floating-point rounding drift across both SQLite and PostgreSQL.
    """

    impl = BigInteger
    cache_ok = True

    def __init__(self, scale: int = 2):
        super().__init__()
        self.scale = scale
        self._factor = Decimal(10) ** scale
        self._quant = Decimal("1") / self._factor

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        dec = to_decimal(value)
        scaled = (dec * self._factor).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return int(scaled)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return (Decimal(value) / self._factor).quantize(self._quant)


class Role(db.Model):
    __tablename__ = "roles"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(32), unique=True, nullable=False, index=True)
    display_name = db.Column(db.String(64), nullable=False)
    description = db.Column(db.String(255), default="")

    users = db.relationship("User", back_populates="role", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Role {self.name}>"


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False, index=True)
    is_active_account = db.Column(db.Boolean, default=True, nullable=False)
    preferred_lang = db.Column(db.String(8), default="en", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    role = db.relationship("Role", back_populates="users")

    @property
    def is_active(self) -> bool:
        return self.is_active_account

    @property
    def role_name(self) -> str:
        return self.role.name if self.role else ""

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def has_role(self, *roles: str) -> bool:
        return self.role_name in roles

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role_name})>"


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(40), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(40), nullable=False, index=True)  # Murukku, Mixture, Chips, Sweets
    hsn_code = db.Column(db.String(20), nullable=False, default="21069099")
    pack_weight_grams = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("200.00"))
    packets_per_carton = db.Column(db.Integer, nullable=False, default=20)
    unit = db.Column(db.String(20), nullable=False, default="packet")
    selling_price = db.Column(ExactDecimal(scale=2), nullable=False)
    gst_rate = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("5.00"))
    reorder_level = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("50.000"))
    shelf_life_days = db.Column(db.Integer, nullable=False, default=60)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    boms = db.relationship("BOM", back_populates="product", lazy="dynamic")

    @property
    def active_bom(self):
        return self.boms.filter_by(is_active=True).order_by(BOM.id.desc()).first()

    def __repr__(self) -> str:
        return f"<Product {self.sku}: {self.name}>"


class Customer(db.Model):
    __tablename__ = "customers"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    name = db.Column(db.String(140), nullable=False)
    customer_type = db.Column(db.String(24), nullable=False, default="retailer")  # retailer, distributor
    gstin = db.Column(db.String(20), nullable=True)
    phone = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    address = db.Column(db.String(255), nullable=False, default="")
    city = db.Column(db.String(80), nullable=False, default="")
    state = db.Column(db.String(64), nullable=False)
    state_code = db.Column(db.String(8), nullable=False)
    assigned_salesman_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    assigned_salesman = db.relationship("User", foreign_keys=[assigned_salesman_id])

    def __repr__(self) -> str:
        return f"<Customer {self.name} ({self.state})>"


class Supplier(db.Model):
    __tablename__ = "suppliers"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    name = db.Column(db.String(140), nullable=False)
    gstin = db.Column(db.String(20), nullable=True)
    phone = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    address = db.Column(db.String(255), nullable=False, default="")
    state = db.Column(db.String(64), nullable=False, default="Tamil Nadu")
    state_code = db.Column(db.String(8), nullable=False, default="33")
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def __repr__(self) -> str:
        return f"<Supplier {self.name}>"


class RawMaterial(db.Model):
    __tablename__ = "raw_materials"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    material_type = db.Column(
        db.String(24), nullable=False, default="raw_material", index=True
    )  # raw_material, packaging
    unit = db.Column(db.String(20), nullable=False)  # kg, litre, piece
    current_avg_rate = db.Column(ExactDecimal(scale=4), nullable=False, default=Decimal("0.0000"))
    reorder_level = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("10.000"))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def __repr__(self) -> str:
        return f"<RawMaterial {self.code}: {self.name} ({self.unit})>"


class BOM(db.Model):
    __tablename__ = "boms"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    version = db.Column(db.String(20), nullable=False, default="v1.0")
    name = db.Column(db.String(140), nullable=False)
    expected_yield_packets = db.Column(ExactDecimal(scale=3), nullable=False)
    notes = db.Column(db.Text, default="")
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    product = db.relationship("Product", back_populates="boms")
    items = db.relationship(
        "BOMItem", back_populates="bom", cascade="all, delete-orphan", order_by="BOMItem.id"
    )

    def __repr__(self) -> str:
        return f"<BOM {self.name} (Yield: {self.expected_yield_packets})>"


class BOMItem(db.Model):
    __tablename__ = "bom_items"

    id = db.Column(db.Integer, primary_key=True)
    bom_id = db.Column(db.Integer, db.ForeignKey("boms.id"), nullable=False, index=True)
    raw_material_id = db.Column(
        db.Integer, db.ForeignKey("raw_materials.id"), nullable=False, index=True
    )
    qty_per_batch = db.Column(ExactDecimal(scale=3), nullable=False)
    unit = db.Column(db.String(20), nullable=False)

    bom = db.relationship("BOM", back_populates="items")
    raw_material = db.relationship("RawMaterial")

    __table_args__ = (
        UniqueConstraint("bom_id", "raw_material_id", name="uq_bom_material"),
    )


class Purchase(db.Model):
    __tablename__ = "purchases"

    id = db.Column(db.Integer, primary_key=True)
    purchase_no = db.Column(db.String(40), unique=True, nullable=False, index=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False, index=True)
    purchase_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    supplier_invoice_no = db.Column(db.String(64), default="")
    subtotal = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    gst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    total_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    notes = db.Column(db.Text, default="")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    supplier = db.relationship("Supplier")
    created_by = db.relationship("User")
    items = db.relationship(
        "PurchaseItem", back_populates="purchase", cascade="all, delete-orphan"
    )


class PurchaseItem(db.Model):
    __tablename__ = "purchase_items"

    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id"), nullable=False, index=True)
    raw_material_id = db.Column(
        db.Integer, db.ForeignKey("raw_materials.id"), nullable=False, index=True
    )
    quantity = db.Column(ExactDecimal(scale=3), nullable=False)
    unit = db.Column(db.String(20), nullable=False)
    unit_price = db.Column(ExactDecimal(scale=4), nullable=False)
    gst_rate = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    line_subtotal = db.Column(ExactDecimal(scale=2), nullable=False)
    line_gst = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    line_total = db.Column(ExactDecimal(scale=2), nullable=False)

    purchase = db.relationship("Purchase", back_populates="items")
    raw_material = db.relationship("RawMaterial")


class StockBalance(db.Model):
    __tablename__ = "stock_balances"

    id = db.Column(db.Integer, primary_key=True)
    item_type = db.Column(db.String(24), nullable=False, index=True)  # raw_material, product
    raw_material_id = db.Column(
        db.Integer, db.ForeignKey("raw_materials.id"), nullable=True, unique=True
    )
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id"), nullable=True, unique=True
    )
    opening_qty = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("0.000"))
    current_qty = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("0.000"))
    unit = db.Column(db.String(20), nullable=False)
    avg_unit_cost = db.Column(ExactDecimal(scale=4), nullable=False, default=Decimal("0.0000"))
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    raw_material = db.relationship("RawMaterial")
    product = db.relationship("Product")


class StockMovement(db.Model):
    __tablename__ = "stock_movements"

    id = db.Column(db.Integer, primary_key=True)
    movement_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    item_type = db.Column(db.String(24), nullable=False, index=True)  # raw_material, product
    raw_material_id = db.Column(
        db.Integer, db.ForeignKey("raw_materials.id"), nullable=True, index=True
    )
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id"), nullable=True, index=True
    )
    movement_type = db.Column(
        db.String(32), nullable=False, index=True
    )  # OPENING, PURCHASE_IN, PRODUCTION_ISSUE, PRODUCTION_WASTAGE, PRODUCTION_OUT, DISPATCH_OUT, ADJUSTMENT
    qty_delta = db.Column(ExactDecimal(scale=3), nullable=False)
    unit = db.Column(db.String(20), nullable=False)
    unit_cost = db.Column(ExactDecimal(scale=4), nullable=False, default=Decimal("0.0000"))
    balance_after = db.Column(ExactDecimal(scale=3), nullable=False)
    batch_no = db.Column(db.String(64), nullable=True)
    expiry_date = db.Column(db.Date, nullable=True)
    source_type = db.Column(db.String(40), nullable=False)  # Seed, Purchase, ProductionRun, Dispatch, Adjustment
    source_id = db.Column(db.Integer, nullable=True)
    source_ref = db.Column(db.String(64), nullable=False, default="")
    notes = db.Column(db.String(255), default="")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    raw_material = db.relationship("RawMaterial")
    product = db.relationship("Product")
    created_by = db.relationship("User")

    __table_args__ = (
        Index("ix_stock_movements_item_date", "item_type", "movement_date"),
    )


class ProductionRun(db.Model):
    __tablename__ = "production_runs"

    id = db.Column(db.Integer, primary_key=True)
    run_no = db.Column(db.String(40), unique=True, nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    bom_id = db.Column(db.Integer, db.ForeignKey("boms.id"), nullable=False)
    batch_count = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("1.000"))
    batch_no = db.Column(db.String(64), nullable=False)
    expiry_date = db.Column(db.Date, nullable=True)
    run_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    status = db.Column(
        db.String(24), nullable=False, default="in_progress", index=True
    )  # in_progress, completed, cancelled
    expected_output_qty = db.Column(ExactDecimal(scale=3), nullable=False)
    actual_good_qty = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("0.000"))
    yield_variance_qty = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("0.000"))
    yield_variance_pct = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    is_yield_flagged = db.Column(db.Boolean, default=False, nullable=False)
    material_cost = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    overhead_cost = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    total_cost = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    cost_per_packet = db.Column(ExactDecimal(scale=4), nullable=False, default=Decimal("0.0000"))
    notes = db.Column(db.Text, default="")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    completed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    product = db.relationship("Product")
    bom = db.relationship("BOM")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    completed_by = db.relationship("User", foreign_keys=[completed_by_id])
    consumptions = db.relationship(
        "MaterialConsumption",
        back_populates="production_run",
        cascade="all, delete-orphan",
        order_by="MaterialConsumption.id",
    )
    expenses = db.relationship("Expense", back_populates="production_run")


class MaterialConsumption(db.Model):
    __tablename__ = "material_consumptions"

    id = db.Column(db.Integer, primary_key=True)
    production_run_id = db.Column(
        db.Integer, db.ForeignKey("production_runs.id"), nullable=False, index=True
    )
    raw_material_id = db.Column(
        db.Integer, db.ForeignKey("raw_materials.id"), nullable=False, index=True
    )
    planned_qty = db.Column(ExactDecimal(scale=3), nullable=False)
    actual_qty = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("0.000"))
    wastage_qty = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("0.000"))
    total_consumed_qty = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("0.000"))
    unit = db.Column(db.String(20), nullable=False)
    variance_qty = db.Column(ExactDecimal(scale=3), nullable=False, default=Decimal("0.000"))
    variance_pct = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    is_variance_flagged = db.Column(db.Boolean, default=False, nullable=False)
    unit_cost = db.Column(ExactDecimal(scale=4), nullable=False, default=Decimal("0.0000"))
    total_cost = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))

    production_run = db.relationship("ProductionRun", back_populates="consumptions")
    raw_material = db.relationship("RawMaterial")


class Expense(db.Model):
    __tablename__ = "expenses"

    id = db.Column(db.Integer, primary_key=True)
    expense_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    category = db.Column(db.String(40), nullable=False)  # labour, gas_power, maintenance, other
    description = db.Column(db.String(255), nullable=False)
    amount = db.Column(ExactDecimal(scale=2), nullable=False)
    production_run_id = db.Column(
        db.Integer, db.ForeignKey("production_runs.id"), nullable=True, index=True
    )
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    production_run = db.relationship("ProductionRun", back_populates="expenses")
    created_by = db.relationship("User")


class SalesOrder(db.Model):
    __tablename__ = "sales_orders"

    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(40), unique=True, nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False, index=True)
    salesman_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    order_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    status = db.Column(
        db.String(24), nullable=False, default="submitted", index=True
    )  # submitted, approved, rejected, invoiced, dispatched, cancelled
    subtotal = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    gst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    total_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    client_offline_id = db.Column(db.String(80), unique=True, nullable=True)
    rejection_reason = db.Column(db.String(255), default="")
    notes = db.Column(db.Text, default="")
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    customer = db.relationship("Customer")
    salesman = db.relationship("User", foreign_keys=[salesman_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])
    items = db.relationship(
        "SalesOrderItem", back_populates="sales_order", cascade="all, delete-orphan"
    )
    invoice = db.relationship("Invoice", back_populates="sales_order", uselist=False)


class SalesOrderItem(db.Model):
    __tablename__ = "sales_order_items"

    id = db.Column(db.Integer, primary_key=True)
    sales_order_id = db.Column(
        db.Integer, db.ForeignKey("sales_orders.id"), nullable=False, index=True
    )
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    quantity = db.Column(ExactDecimal(scale=3), nullable=False)
    unit_price = db.Column(ExactDecimal(scale=2), nullable=False)
    gst_rate = db.Column(ExactDecimal(scale=2), nullable=False)
    line_taxable = db.Column(ExactDecimal(scale=2), nullable=False)
    line_gst = db.Column(ExactDecimal(scale=2), nullable=False)
    line_total = db.Column(ExactDecimal(scale=2), nullable=False)

    sales_order = db.relationship("SalesOrder", back_populates="items")
    product = db.relationship("Product")


class Invoice(db.Model):
    __tablename__ = "invoices"

    id = db.Column(db.Integer, primary_key=True)
    invoice_no = db.Column(db.String(40), unique=True, nullable=False, index=True)
    financial_year = db.Column(db.String(16), nullable=False, index=True)
    sales_order_id = db.Column(
        db.Integer, db.ForeignKey("sales_orders.id"), nullable=False, unique=True
    )
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False, index=True)
    invoice_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    due_date = db.Column(db.Date, nullable=False, default=date.today)
    place_of_supply_state = db.Column(db.String(64), nullable=False)
    place_of_supply_code = db.Column(db.String(8), nullable=False)
    is_inter_state = db.Column(db.Boolean, default=False, nullable=False)
    taxable_value = db.Column(ExactDecimal(scale=2), nullable=False)
    cgst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    sgst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    igst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    total_amount = db.Column(ExactDecimal(scale=2), nullable=False)
    paid_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    status = db.Column(
        db.String(24), nullable=False, default="unpaid", index=True
    )  # unpaid, partial, paid, cancelled
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    sales_order = db.relationship("SalesOrder", back_populates="invoice")
    customer = db.relationship("Customer")
    created_by = db.relationship("User")
    items = db.relationship(
        "InvoiceItem", back_populates="invoice", cascade="all, delete-orphan"
    )
    credit_notes = db.relationship("CreditNote", back_populates="invoice")
    dispatches = db.relationship("Dispatch", back_populates="invoice")
    payments = db.relationship("Payment", back_populates="invoice", order_by="Payment.payment_date")

    @property
    def credited_amount(self) -> Decimal:
        return sum((cn.total_amount for cn in self.credit_notes), Decimal("0.00"))

    @property
    def outstanding_amount(self) -> Decimal:
        if self.status == "cancelled":
            return Decimal("0.00")
        return max(Decimal("0.00"), round_money(self.total_amount - self.paid_amount - self.credited_amount))


class InvoiceItem(db.Model):
    __tablename__ = "invoice_items"

    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    hsn_code = db.Column(db.String(20), nullable=False)
    quantity = db.Column(ExactDecimal(scale=3), nullable=False)
    unit_price = db.Column(ExactDecimal(scale=2), nullable=False)
    gst_rate = db.Column(ExactDecimal(scale=2), nullable=False)
    taxable_value = db.Column(ExactDecimal(scale=2), nullable=False)
    cgst_rate = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    cgst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    sgst_rate = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    sgst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    igst_rate = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    igst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    line_total = db.Column(ExactDecimal(scale=2), nullable=False)

    invoice = db.relationship("Invoice", back_populates="items")
    product = db.relationship("Product")


class CreditNote(db.Model):
    __tablename__ = "credit_notes"

    id = db.Column(db.Integer, primary_key=True)
    credit_note_no = db.Column(db.String(40), unique=True, nullable=False, index=True)
    financial_year = db.Column(db.String(16), nullable=False)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=False, index=True)
    issue_date = db.Column(db.Date, nullable=False, default=date.today)
    reason = db.Column(db.String(255), nullable=False)
    taxable_value = db.Column(ExactDecimal(scale=2), nullable=False)
    cgst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    sgst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    igst_amount = db.Column(ExactDecimal(scale=2), nullable=False, default=Decimal("0.00"))
    total_amount = db.Column(ExactDecimal(scale=2), nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    invoice = db.relationship("Invoice", back_populates="credit_notes")
    created_by = db.relationship("User")


class Dispatch(db.Model):
    __tablename__ = "dispatches"

    id = db.Column(db.Integer, primary_key=True)
    dispatch_no = db.Column(db.String(40), unique=True, nullable=False, index=True)
    sales_order_id = db.Column(db.Integer, db.ForeignKey("sales_orders.id"), nullable=False)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=False, index=True)
    dispatch_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    vehicle_no = db.Column(db.String(40), default="")
    driver_name = db.Column(db.String(80), default="")
    notes = db.Column(db.String(255), default="")
    dispatched_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    sales_order = db.relationship("SalesOrder")
    invoice = db.relationship("Invoice", back_populates="dispatches")
    dispatched_by = db.relationship("User")


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    payment_no = db.Column(db.String(40), unique=True, nullable=False, index=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False, index=True)
    payment_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    amount = db.Column(ExactDecimal(scale=2), nullable=False)
    payment_mode = db.Column(db.String(24), nullable=False, default="upi")  # cash, upi, neft, cheque
    reference_no = db.Column(db.String(80), default="")
    notes = db.Column(db.String(255), default="")
    recorded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    invoice = db.relationship("Invoice", back_populates="payments")
    customer = db.relationship("Customer")
    recorded_by = db.relationship("User")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    username = db.Column(db.String(64), nullable=False, default="system")
    action = db.Column(db.String(32), nullable=False, index=True)
    entity_type = db.Column(db.String(64), nullable=False, index=True)
    entity_id = db.Column(db.Integer, nullable=True)
    entity_ref = db.Column(db.String(64), default="")
    details = db.Column(db.Text, default="")
    old_values = db.Column(db.Text, default="")
    new_values = db.Column(db.Text, default="")
    ip_address = db.Column(db.String(64), default="")

    user = db.relationship("User")
