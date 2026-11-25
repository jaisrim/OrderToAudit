# Design Note — Order-to-Audit System (NIT Trichy Internship Submission)

*Concise architecture & accounting note (2-page limit).*

## 1. Entity-Relationship Model

```text
  [Role] 1---* [User] 1---* [SalesOrder] *---1 [Customer]
                  |               | 1
                  |               | *
                  |         [SalesOrderItem] *---1 [Product] 1---* [BOM] 1---* [BOMItem] *---1 [RawMaterial]
                  |               | 1                                                                |
                  |               v 1                                                                |
                  +-------> [Invoice] 1---* [InvoiceItem]                                            |
                  |            |   |                                                                 |
                  |            |   +---* [Payment]                                                   |
                  |            +-------* [CreditNote]                                                |
                  |            +-------* [Dispatch]                                                  |
                  |                                                                                  |
                  +-------> [ProductionRun] 1---* [MaterialConsumption] -----------------------------+
                  |               | 1                                                                |
                  |               +---* [Expense (Labour / Gas & Power)]                             |
                  |                                                                                  |
                  +-------> [Purchase] 1---* [PurchaseItem] *----------------------------------------+
                                                                                                     |
             [StockBalance] <=== (Atomic DB Transaction) === [StockMovement Ledger] <----------------+
```

**Core Design Principle**: Every business event (`Purchase`, `ProductionRun`, `Dispatch`, `Adjustment`) enters the system once at its source and atomically updates `StockBalance`, appends a traceable `StockMovement`, and writes an `AuditLog` record.

## 2. How Stock & BOM Consumption Are Computed

1. **Unit Normalization (`app/services/units.py`)**: All quantities convert via `Decimal` arithmetic (`kg <-> g`, `litre <-> ml`, `carton <-> packet/piece`, `packet <-> g/kg`).
2. **BOM Explosion (`app/services/production.py`)**: Starting a run multiplies each `BOMItem.qty_per_batch` by `batch_count` to compute `planned_qty` and `expected_output_qty`.
3. **Completion & Variance**: When the floor supervisor enters `actual_good_qty` and per-material `actual_qty` + `wastage_qty`:
   - `total_consumed = actual_qty + wastage_qty`
   - `variance_pct = ((total_consumed - planned_qty) / planned_qty) * 100`
   - `yield_variance_pct = ((actual_good_qty - expected_output_qty) / expected_output_qty) * 100`
   - Any variance with `|variance_pct| > 3.0%` is automatically flagged.
   - `PRODUCTION_ISSUE` (`-actual_qty`) and `PRODUCTION_WASTAGE` (`-wastage_qty`) are deducted from raw/packaging stock, and `PRODUCTION_OUT` (`+actual_good_qty`) is credited to finished goods with `batch_no` and `expiry_date`.
4. **Ledger Reconciliation**: For every item, `StockBalance.current_qty` is strictly constrained to equal `sum(StockMovement.qty_delta)` (`OPENING + RECEIPTS - ISSUES - WASTAGE - DISPATCH +/- ADJUSTMENTS`), verified by `reconcile_all_balances()`. Negative inventory is blocked unless explicitly permitted.

## 3. Costing, Valuation & GST Method

- **Exact Arithmetic**: Money and quantities use `ExactDecimal` (`BigInteger` scaled to paisa / milli-units) and Python `Decimal` (`ROUND_HALF_UP`). Floats are never used for financial calculations.
- **Raw Material Valuation — Weighted Average Cost (WAC)**: Chosen over FIFO/Last-Price because bulk food ingredients (flour, frying oil) are blended continuously in storage bins/tanks. On each purchase:
  $$\text{New WAC} = \frac{(\text{Old Qty} \times \text{Old WAC}) + (\text{New Qty} \times \text{Purchase Rate})}{\text{Old Qty} + \text{New Qty}}$$
  - *Benchmark Flour*: $(100 \times ₹42 + 60 \times ₹45) / 160 = ₹43.1250/\text{kg}$.
- **Overhead Rule**: Direct production overheads (`₹1,200` labour + `₹600` gas/power = `₹1,800`) are attached directly to the `ProductionRun`. Wastage (e.g., 6 damaged pouches) is absorbed into the batch cost and divided across **good saleable packets** (`188`):
  - Materials (`₹4,055.00`) + Overheads (`₹1,800.00`) = `₹5,855.00 / 188` = **`₹31.14` per packet** (Margin `₹18.86` at `₹50` selling price).
- **GST Compliance**: Place of supply compares `Customer.state` vs Factory State (`Tamil Nadu`, code `33`). Intra-state applies `2.5% CGST + 2.5% SGST`; inter-state (`Karnataka`, code `29`) applies `5% IGST`. Posted invoices are immutable and cancelled solely via `CreditNote` (`CN/FY/XXXX`).
