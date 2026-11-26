# User Guide by Role

## 1. Salesman (`salesman_a`, `salesman_b`)
1. Sign in (using username or email) -> Opens **Mobile Field Order Entry** (`/sales/mobile`).
2. Select Customer (Retailer or Distributor). The system indicates whether CGST+SGST or IGST applies.
3. Add Products, Units (`packet` or `carton`), and Quantities; live packet count, subtotal, and GST are calculated immediately. Use **Product Price List** in the sidebar to inspect live catalog prices and GST rates.
4. **Offline Mode**: If network drops (or "Weak/Offline Test" toggle is enabled), submitting saves the order into `localStorage` and shows it in the Pending Offline Queue. When connectivity returns, orders auto-sync or can be pushed via **Sync Now** with idempotent deduplication.
5. Check **My Orders & Sales** (`/sales/my-orders`) for real-time statuses (`submitted`, `approved`, `invoiced`, `dispatched`) and customer-wise totals.

## 2. Factory Admin (`admin`)
1. **Workbench** (`/dashboard/admin`): View incoming submitted orders, approved orders ready for invoicing, open receivables, and low-stock reorder alerts.
2. **Verify Orders** (`/sales/orders/<id>`): Review finished-goods stock coverage (shortages are highlighted in red and block approval), edit qty/price if required, **Approve** or **Reject** (with reason).
3. **GST Billing & Dispatch** (`/billing/invoices/<id>`): Click **Generate GST Tax Invoice** (auto-computes CGST+SGST or IGST and FY invoice number), download **PDF**, share via **WhatsApp** or **Email**, then **Record Dispatch** to deduct finished-goods stock.
4. **Payments & Credit Notes**: Record partial/full payments (`UPI`, `NEFT`, `Cash`, `Cheque`) and cancel posted invoices only via **Credit Note**.
5. **Masters & Purchases**: Manage Products, Customers, Suppliers, Raw Materials, BOMs (including Clone/Scale BOM to another pack size), Purchases, and User Accounts (create, enable/disable, reset password).

## 3. Production Supervisor (`supervisor`)
1. **Floor Home** (`/dashboard/production`): Toggle **தமிழ் / English** in the top bar for bilingual floor labels.
2. **Demand Planner** (`/production/planner`): View pending sales shortfalls and start suggested BOM batches in one click.
3. **Run Lifecycle** (`/production/new` -> `/production/<id>`):
   - Select Product & Batch count -> review BOM planned quantities -> adjust actual issued quantities (in `kg`/`g` or `litre`/`ml`).
   - On completion, enter **Actual Good Output**, **Damaged Packaging / Wastage**, and complete the run.
   - Raw materials & packaging automatically deduct; finished goods automatically increase with Batch No & Expiry Date.

## 4. Accountant / Auditor (`auditor`)
1. Sign in -> Opens **Monthly Reports Hub** (`/reports/`).
2. Filter by any date range and open/export (`CSV`, `Excel .xlsx`, `PDF`, `Tally XML`):
   - Sales Register (customer-wise & product-wise)
   - GST Summary (GSTR-1 / GSTR-3B / HSN Table 12)
   - Purchase Register
   - Stock Summary & Stock Ledger (with Reconciliation status)
   - Production Variance Report & Cost per Packet Report
   - Receivables Ageing (`0-30`, `31-60`, `61-90`, `90+` days)
   - Immutable Audit Trail (`/reports/audit-log`)

## 5. Owner (`owner`)
1. Sign in -> Opens **Owner Executive Dashboard** (`/dashboard/owner`).
2. Monitor monthly sales, outstanding receivables, today's/pending orders, variance alerts (`> 3%`), low-stock alerts, cost per packet, and Chart.js visual breakdowns.
