# System Architecture & Technical Design

## 1. High-Level Architecture

The application follows a layered **Flask + SQLAlchemy + Jinja2** monolith with strict separation between HTTP routing, domain business services, and database persistence:

```text
  [Mobile Salesman Browser / Offline Queue]    [Desktop Browser (Admin / Floor / Auditor / Owner)]
                     |                                               |
                     +-----------------------+-----------------------+
                                             v
                              Flask Blueprints (app/routes/)
                          @login_required + @roles_required(...)
                                             |
                                             v
                            Domain Services (app/services/)
       +-------------+--------------+---------------+--------------+-------------+
       | units.py    | stock.py     | production.py | sales.py     | billing.py  |
       | Decimal     | Immutable    | BOM Explosion | Stock Check  | CGST/SGST   |
       | Conversions | Stock Ledger | & Variances   | & Approval   | IGST & CN   |
       +-------------+--------------+---------------+--------------+-------------+
                                             |
                                             v
                     SQLAlchemy ORM (ExactDecimal / BigInteger Storage)
                            SQLite (Dev)  <-->  PostgreSQL (Prod)
```

## 2. Two Linked Operational Loops

1. **Production Loop**:
   - `Purchase` -> `StockMovement (PURCHASE_IN)` + Weighted Average Cost update -> `StockBalance` (Raw & Packaging).
   - `ProductionRun` -> `BOM` explosion (`planned_qty`) -> Supervisor records `actual_qty`, `wastage_qty`, and `actual_good_qty` -> atomic `PRODUCTION_ISSUE`, `PRODUCTION_WASTAGE`, and `PRODUCTION_OUT` movements -> Variance flagging (`> 3%`) & Cost/Packet calculation.
2. **Sales Loop**:
   - `SalesOrder` (Mobile UI or Offline JSON Sync) -> Admin Verification (inline qty/price edit + real-time FG stock coverage check) -> Approval -> `Invoice` (`CGST+SGST` or `IGST` by Place of Supply) -> `Dispatch` (`DISPATCH_OUT`) -> `Payment` (partial/full) & `CreditNote` cancellations.

Both loops converge at **Finished Goods Stock** (`StockBalance` + `StockMovement`) and feed the **Monthly Auditor Reports** (`Sales Register`, `GSTR-1/3B`, `Purchase Register`, `Stock Summary`, `Production Variance`, `Costing`, `Receivables Ageing`).

## 3. Financial & Quantity Precision (`ExactDecimal`)

To eliminate IEEE-754 floating-point drift across both SQLite and PostgreSQL, `app/models.py` defines an `ExactDecimal(TypeDecorator)` backed by `BigInteger`:
- **Money** (`scale=2`): Stored as integer paisa (`₹187.50` -> `18750`).
- **Quantities** (`scale=3`): Stored as integer milli-units (`10.500 L` -> `10500`).
- **Unit Rates** (`scale=4`): Stored as integer 10,000ths (`₹43.1250/kg` -> `431250`).

All arithmetic uses Python's `decimal.Decimal` with `ROUND_HALF_UP`.

## 4. Stock Ledger & Reconciliation Design

- `StockBalance.current_qty` is **never mutated directly** by routes or views.
- Every change flows through `app/services/stock.py:record_movement()`, which:
  1. Converts the input quantity into the item's canonical unit (`units.py`).
  2. Rejects any deduction that would result in negative stock (`InsufficientStockError`), unless explicitly overridden.
  3. Updates `StockBalance.current_qty` and inserts an immutable `StockMovement` row carrying `balance_after`, `source_type`, `source_id`, and `source_ref` inside the same database transaction.
- `reconcile_all_balances()` verifies `StockBalance.current_qty == sum(StockMovement.qty_delta)` across every item.

## 5. Costing & Overhead Allocation

- **Inventory Valuation Method**: **Weighted Average Cost (WAC)** updated on every purchase receipt:
  $$\text{WAC}_{\text{new}} = \frac{(Q_{\text{existing}} \times C_{\text{existing}}) + (Q_{\text{purchased}} \times P_{\text{unit}})}{Q_{\text{existing}} + Q_{\text{purchased}}}$$
  Example (Flour): $(100 \times 42 + 60 \times 45) / 160 = 6900 / 160 = ₹43.1250/\text{kg}$.
- **Overhead Rule**: Direct factory overheads (`labour`, `gas_power`, `maintenance`) are linked directly to the `ProductionRun` (`Expense.production_run_id`), automatically recalculating `total_cost = material_cost + overhead_cost` and `cost_per_packet = total_cost / actual_good_qty`.
- **Wastage Treatment**: Damaged pouches and material over-usage are included in `material_cost` and divided by **good saleable packets** (`188`), giving the true absorption cost per packet.

## 6. Security & Auditability

- **Authentication**: Password hashing via Werkzeug (`scrypt`/`pbkdf2`) and session cookies managed by `Flask-Login`.
- **CSRF Protection**: Global `CSRFProtect` on all forms and JSON sync header (`X-CSRFToken`).
- **RBAC**: `@roles_required(...)` enforced server-side on every blueprint route; unauthorized requests return HTTP `403`.
- **Immutable Financials**: Posted GST invoices cannot be deleted; cancellations require issuing a `CreditNote` (`CN/FY/XXXX`) with reason and optional stock restoration. All sensitive actions append to `AuditLog`.
