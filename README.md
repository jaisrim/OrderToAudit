# Order-to-Audit ERP
### NIT Tiruchirappalli – Centre for Digital Infrastructure | Winter Internship 2026

> A complete, working **Order-to-Audit Management System** for a small South Indian snacks manufacturer (**Sri Kaveri Traditional Snacks Pvt. Ltd.**, Tiruchirappalli) — connecting field sales orders, GST billing, BOM-based production, immutable ledger inventory, costing, and auditor reports in one integrated web application.

---

## 1. Overview & Linked Loops

The system connects both factory operational loops at **Finished Goods Stock** so every transaction is entered once at its source and flows automatically into inventory balances, costing, and monthly audit reports:

```text
Sales Loop:      Salesman Order ──> Admin Verification ──> GST Invoice ──> Dispatch ──(-FG Stock)──┐
                                                                                                   ▼
Production Loop: Purchase ──> Raw Stock ──(BOM Issue)──> Production Run ──(+FG Stock)──> Monthly Auditor Reports
```

---

## 2. Technology Stack & Why

| Layer | Technology |
|---|---|
| Backend | Python 3.13, Flask 3.1, Flask-SQLAlchemy, Flask-Login, Flask-WTF, Flask-Migrate |
| Database | SQLite (local dev/evaluation) — PostgreSQL-compatible schema & `DATABASE_URL` config |
| Frontend | HTML5, CSS3, Bootstrap 5.3, Jinja2, Chart.js 4.4, vanilla JavaScript (mobile PWA-ready) |
| PDF & Exports | ReportLab (GST Tax Invoices & PDF reports), openpyxl (Excel `.xlsx`), CSV, TallyPrime XML |
| Testing | Pytest 9.2 |
| WSGI Server | Waitress (Windows/local), Gunicorn (Linux/Docker/PaaS) |

**Stack Justification:** Python + Flask with SQLAlchemy and Jinja2 provides a lightweight, single-deployment monolith where financial `Decimal` logic, role-based access control, PDF invoicing, and ledger transactions share one ACID transaction boundary without cross-service sync bugs. Bootstrap 5 + `localStorage` offline queueing gives field salesmen a fast mobile browser interface without maintaining separate native apps, while `ExactDecimal` (`BigInteger` paisa/milli-unit columns) keeps arithmetic portable between SQLite and PostgreSQL.

---

## 3. Feature Coverage vs. Problem Statement (Section 6 Scope)

### Must Have (All Implemented ✅)
- Role-based authentication & server-side authorization (`salesman`, `admin`, `production`, `accountant`, `owner`)
- Product, customer, supplier, raw/packaging material, and Bill of Materials (BOM) masters (plus pack-size BOM cloning, e.g. `200g` → `500g`)
- Mobile-friendly field order entry (with `packet`/`carton` unit conversion) and Factory Admin order verification/approval/rejection with stock check
- GST-compliant Tax Invoice PDF (CGST/SGST vs. IGST by place of supply, HSN codes, GSTIN, financial-year numbering `INV/2026-27/XXXX`, WhatsApp & Email share links)
- BOM-based production run that automatically deducts raw/packaging material (including wastage/damage) and adds finished goods with batch & expiry dates
- Planned vs. actual material consumption and yield variance calculation with automatic flagging (`> 3%` tolerance)
- Always-current Stock Summary and append-only Stock Movement Ledger (`Opening + Receipts - Issues/Sales ± Adjustments = Closing`)
- Monthly Sales Register and Stock Report exportable to Excel (`.xlsx`), CSV, and PDF

### Should Have (All Implemented ✅)
- Raw material purchase recording with supplier invoices & Weighted Average Cost (WAC) updates
- Partial/full customer payment tracking, customer outstanding balances, and ageing buckets (`0–30`, `31–60`, `61–90`, `90+` days)
- Cost per packet with direct production overheads (labour, gas/power) and gross margin calculation
- GST Summary report mapped to GSTR-1 (B2B, B2C, Credit Notes, HSN Table 12) & GSTR-3B (Intra-State vs. Inter-State)
- Automated variance alerts (`> 3%`) and Owner Executive Dashboard with Chart.js visualizations

### Stretch Goals Implemented
- **Offline order capture with idempotent sync**: Field orders queued in browser `localStorage` under weak/offline network conditions sync safely via `/sales/api/sync` with `client_offline_id` deduplication ✅
- **Batch & expiry tracking (FEFO view)**: Finished-goods production lots carry auto-generated batch numbers and `best_before` expiry dates sorted in FEFO order ✅
- **Reorder levels & low-stock alerts**: Surfaced on Owner, Admin, and Production dashboards ✅
- **Production demand planner**: Calculates shortfall across pending submitted/approved orders and recommends exact BOM batch counts (`/production/planner`) ✅
- **Tally-compatible XML export**: Generates TallyPrime Sales Voucher import XML from Sales Register ✅
- **Tamil bilingual floor interface**: English / தமிழ் toggle in the top bar for Mobile Order Entry and Production Floor screens ✅

### Known Gaps / Intentional Simplifications
- **e-Invoice (IRN / QR) & e-Way Bill JSON mock**: Not implemented (only GST Tax Invoice PDF and Tally XML export are included).
- **Salesman GPS check-in / route visit log**: Not included; order attribution relies on logged-in salesman user ID and assigned customers.
- **Factory-wide monthly rent/salary apportionment**: Overheads attach directly to `ProductionRun` batches rather than auto-prorating unlinked monthly utility bills across runs (can be extended using `Expense` rows with `production_run_id=NULL`).
- **Partial dispatch & sales return credit notes**: Dispatch ships the full invoiced order atomically; cancellations reverse full unpaid invoices via `CreditNote` with optional stock restoration.

---

## 4. Valuation, Costing & Key Assumptions

1. **Inventory Valuation — Weighted Average Cost (WAC):** Chosen instead of FIFO because bulk ingredients (flour, frying oil, spices) are stored and replenished in shared bins/tanks rather than physically segregated by purchase lot. Formula on each purchase receipt:
   $$\text{WAC}_{\text{new}} = \frac{(Q_{\text{existing}} \times C_{\text{existing}}) + (Q_{\text{purchased}} \times P_{\text{unit}})}{Q_{\text{existing}} + Q_{\text{purchased}}}$$
2. **Overhead Allocation Rule:** Direct factory overheads (`labour`, `gas_power`, `maintenance`) are attributed directly to each `ProductionRun` (`Expense.production_run_id`), recalculating `total_cost = material_cost + overhead_cost` and `cost_per_packet = total_cost / actual_good_qty`.
3. **Wastage Absorption:** Damaged packaging and over-issued ingredients (e.g., `6` damaged pouches, `10.5 L` oil) are deducted separately in the stock ledger (`PRODUCTION_WASTAGE` / `PRODUCTION_ISSUE`) and absorbed into the batch cost divided by **good saleable packets (`188`)** rather than gross output.
4. **Precision Arithmetic (`ExactDecimal`):** Money (`scale=2`), quantities (`scale=3`), and unit costs (`scale=4`) are stored as scaled `BigInteger` values in SQL and processed via Python `decimal.Decimal` (`ROUND_HALF_UP`) so no floating-point drift occurs.
5. **Immutable Financials & Traceable Stock:** Every stock change runs through `app/services/stock.py:record_movement()` and writes a `StockMovement` row linked to its source document (`Purchase`, `ProductionRun`, `Dispatch`, `CreditNote`, or `Adjustment`). Posted GST invoices are never deleted; cancellations create a `CreditNote` (`CN/FY/XXXX`).

---

## 5. Exact Project Folder Structure

```text
OrderToAudit/
├── app/
│   ├── __init__.py                     # Flask app factory, context processor, CLI seed, error handlers
│   ├── config.py                       # Config, DevelopmentConfig, TestingConfig, ProductionConfig
│   ├── decorators.py                   # Server-side @roles_required decorator
│   ├── extensions.py                   # SQLAlchemy, LoginManager, CSRFProtect, Flask-Migrate
│   ├── models.py                       # Normalized ORM schema with ExactDecimal BigInteger storage
│   ├── seed.py                         # Idempotent Section 5 benchmark & catalog seeder
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── auth.py                     # Login (username/email), logout, language toggle, user mgmt
│   │   ├── billing.py                  # GST invoices, PDF download, dispatch, payments, credit notes
│   │   ├── dashboard.py                # Role landing redirect, Owner/Admin/Production dashboards, Chart API
│   │   ├── inventory.py                # Reconciled stock summary, ledger filters, audited adjustments
│   │   ├── masters.py                  # Products, customers, suppliers, materials, BOMs & pack cloning
│   │   ├── production.py               # Run start/complete/cancel, overhead entry, demand planner
│   │   ├── purchases.py                # RM/packaging purchases & WAC updates
│   │   ├── reports.py                  # Monthly reports & CSV/XLSX/PDF/Tally exports
│   │   └── sales.py                    # Mobile order entry, offline sync API, my orders, approval queue
│   ├── services/
│   │   ├── __init__.py
│   │   ├── audit.py                    # Immutable AuditLog helper
│   │   ├── billing.py                  # CGST/SGST/IGST logic, dispatch stock deduction, payments, CN
│   │   ├── pdf_service.py              # ReportLab GST Tax Invoice PDF & tabular audit report PDFs
│   │   ├── production.py               # BOM explosion, unit conversion, variance alerts, run costing
│   │   ├── purchasing.py               # Purchase validation, WAC recalculation & PURCHASE_IN ledger
│   │   ├── reports.py                  # Register/GST/Stock/Ageing queries, CSV/Excel/Tally XML builders
│   │   ├── sales.py                    # Order creation (packet/carton), stock check, demand planner
│   │   ├── sequences.py                # FY-scoped sequential document numbers (SO/INV/DSP/PAY/CN/PUR/PR)
│   │   ├── stock.py                    # Ledger-backed balance engine, negative-stock guard, reconcile check
│   │   └── units.py                    # Exact Decimal conversions (kg<->g, litre<->ml, carton<->packet)
│   ├── static/
│   │   ├── css/app.css                 # Responsive ERP navy theme, status pills, touch targets
│   │   ├── js/app.js                   # Mobile sidebar toggle & post-interaction validation
│   │   ├── js/dashboard.js             # Chart.js dashboard chart renderer
│   │   └── manifest.json               # PWA manifest for mobile field sales
│   └── templates/
│       ├── base.html
│       ├── auth/
│       │   ├── login.html
│       │   └── users.html
│       ├── billing/
│       │   ├── invoice_detail.html
│       │   ├── invoices.html
│       │   └── payments.html
│       ├── dashboard/
│       │   ├── admin.html
│       │   ├── owner.html
│       │   └── production.html
│       ├── errors/
│       │   ├── 403.html
│       │   ├── 404.html
│       │   └── 500.html
│       ├── inventory/
│       │   ├── adjust.html
│       │   ├── ledger.html
│       │   └── summary.html
│       ├── masters/
│       │   ├── bom_detail.html
│       │   ├── boms.html
│       │   ├── customers.html
│       │   ├── materials.html
│       │   ├── products.html
│       │   └── suppliers.html
│       ├── production/
│       │   ├── detail.html
│       │   ├── index.html
│       │   ├── new.html
│       │   └── planner.html
│       ├── purchases/
│       │   ├── index.html
│       │   └── new.html
│       ├── reports/
│       │   ├── _period_filter.html
│       │   ├── audit_log.html
│       │   ├── costing.html
│       │   ├── gst_summary.html
│       │   ├── index.html
│       │   ├── production_report.html
│       │   ├── purchase_register.html
│       │   ├── receivables.html
│       │   ├── sales_register.html
│       │   └── stock_report.html
│       └── sales/
│           ├── detail.html
│           ├── mobile_order.html
│           ├── my_orders.html
│           └── queue.html
├── docs/
│   ├── DEMO_WALKTHROUGH.md             # Under-8-minute benchmark walkthrough script
│   ├── DESIGN.md                       # Technical architecture, ER summary & costing math
│   ├── DESIGN_NOTE_SUBMISSION.md       # 2-page internship submission design note
│   └── USER_GUIDE.md                   # Role-by-role operational instructions
├── instance/                           # Created at runtime; holds local SQLite database (gitignored)
│   └── order_to_audit.db
├── scripts/
│   ├── __init__.py
│   └── verify_benchmark.py             # Executable Section 5 benchmark runner & strict assertions
├── tests/
│   ├── conftest.py                     # Pytest client & seeded in-memory DB fixture
│   ├── test_auth_rbac.py               # Role redirects, login by username/email, RBAC 403 matrix
│   ├── test_benchmark_scenario.py      # Full HTTP end-to-end Section 5 benchmark test
│   ├── test_dashboards_and_ui.py       # Role dashboards, Chart API, inventory adjustment
│   ├── test_production_and_costing.py  # BOM variance, costing, pack-size clone, run cancel
│   ├── test_sales_gst_payments.py      # Carton orders, offline sync rollback, IGST, CN, PDF, exports
│   └── test_units_and_stock.py         # Unit conversions, negative stock block, ledger reconciliation
├── .env.example                        # Environment configuration template
├── .gitignore
├── Dockerfile                          # Container build
├── Procfile                            # PaaS web startup command
├── README.md
├── docker-compose.yml                  # One-command containerized run
├── requirements.txt
├── run.py                              # Flask app entry point
└── seed.py                             # Database initializer & Section 5 master data seeder
```

---

## 6. Installation & Running Locally (Windows / Linux / Docker)

### Windows Setup

```bat
git clone https://github.com/jaisrim/OrderToAudit.git
cd OrderToAudit
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python seed.py --reset
python run.py
```

Open **http://127.0.0.1:5000** in your browser.  
*(Note: If you created `.venv` with `uv`, install via `uv pip install -r requirements.txt`.)*

### Docker Compose (Single-Command Run)

```bat
docker compose up --build
```

---

## 7. Demo Role Login Credentials

You can sign in using either **Username** or **Email**, or click any role card on `/login`.  
All demo accounts use the password: **`Demo@123`**

| Role | Username | Email | Permitted Workspace |
|---|---|---|---|
| **Salesman A** | `salesman_a` | `salesman_a@srikaverisnacks.example` | Mobile Order Entry, Own Orders & Sales, Price List |
| **Salesman B** | `salesman_b` | `salesman_b@srikaverisnacks.example` | Mobile Order Entry, Own Orders & Sales, Price List |
| **Factory Admin** | `admin` | `admin@srikaverisnacks.example` | Order Verification, GST Invoices, Dispatch, Payments, Masters, Purchases, Users |
| **Production Supervisor** | `supervisor` | `production@srikaverisnacks.example` | Production Floor, Demand Planner, BOM Runs, Purchases, Stock Summary/Ledger |
| **Accountant / Auditor** | `auditor` | `auditor@srikaverisnacks.example` | Read-Only Reports Hub, GSTR-1/3B, Ageing, Audit Trail, Exports |
| **Owner** | `owner` | `owner@srikaverisnacks.example` | Owner Executive Dashboard, KPIs, Chart.js Charts, Variance & Stock Alerts |

---

## 8. Running Tests & Benchmark Verification

### Run Automated Test Suite

```bat
.venv\Scripts\python.exe -m pytest tests\ -v
```

### Run Standalone Section 5 Benchmark Verification

```bat
.venv\Scripts\python.exe scripts/verify_benchmark.py
```

### Section 5 Benchmark Check Results

| Check | Expected (PDF Section 5) | Actual System Output | Status |
|---|---|---|---|
| Flour closing balance | `120 kg` (`100 + 60 − 40`) | `120.000 kg` (WAC `₹43.1250/kg`) | ✅ |
| Oil closing balance | `19.5 L` | `19.500 L` (`10.5 L` issued) | ✅ |
| Pouches closing balance | `306 pcs` (`500 − 188 − 6`) | `306.000 pcs` | ✅ |
| Cartons closing balance | `21 pcs` (`30 − 9`) | `21.000 pcs` | ✅ |
| Finished goods after run | `238 packets` (`50 + 188`) | `238.000 packet` | ✅ |
| Finished goods after Retailer A dispatch | `88 packets` | `88.000 packet` | ✅ |
| Yield variance | `188` vs `200` (`−6%`, flagged) | `-6.00%` (`is_yield_flagged=True`) | ✅ |
| Oil consumption variance | `+5%`, flagged | `5.00%` (`is_variance_flagged=True`) | ✅ |
| Retailer A invoice (Tamil Nadu) | `₹7,500 + ₹187.50 CGST + ₹187.50 SGST = ₹7,875` | `Taxable ₹7500.00 + CGST ₹187.50 + SGST ₹187.50 = ₹7875.00` | ✅ |
| Retailer A outstanding after `₹4,000` payment | `₹3,875` | `₹3875.00` (Status: `partial`) | ✅ |
| Distributor B order (`120` pkts, Karnataka) | `Shortage of 32 packets flagged; IGST applies` | `Short by 32.000 packet`; approval blocked; IGST `₹300.00` previewed | ✅ |
| Cost per packet (`Murukku 200g`) | Stated valuation & overhead rule | **`₹31.1436/pkt`** (`₹31.14` rounded) — `(₹4,055.00 mat + ₹1,800.00 ovh) / 188` | ✅ |
| Stock ledger reconciliation | Balance equals ledger movements | `reconcile_all_balances()` = `100% True` | ✅ |

**Cost/Packet Formula Breakdown:**
- Materials (WAC): Flour (`40 × 43.1250 = ₹1,725.00`) + Oil (`10.5 × 140 = ₹1,470.00`) + Spice (`1.2 × 200 = ₹240.00`) + Pouches (`194 × 2.50 = ₹485.00`) + Cartons (`9 × 15 = ₹135.00`) = **`₹4,055.00`**
- Direct Overheads: Labour (`₹1,200.00`) + Gas/Power (`₹600.00`) = **`₹1,800.00`**
- Total Batch Cost: `₹5,855.00 / 188 good packets` = **`₹31.1436/packet`** (Selling price `₹50.00` → Gross Margin `₹18.86/packet`)

---

## 9. Environment Variables (`.env.example`)

| Variable | Default | Description |
|---|---|---|
| `FLASK_APP` | `run.py` | Flask application entry point |
| `FLASK_ENV` | `development` | `development` or `production` |
| `SECRET_KEY` | `change-me-to-a-long-random-secret-key` | Session & CSRF signing secret |
| `DATABASE_URL` | `sqlite:///order_to_audit.db` | SQLite default or PostgreSQL connection URI |
| `FACTORY_NAME` | `Sri Kaveri Traditional Snacks Pvt. Ltd.` | Company legal name on PDF invoices |
| `FACTORY_GSTIN` | `33AABCS1429B1Z5` | Factory 15-digit GSTIN (State `33` = Tamil Nadu) |
| `FACTORY_STATE` | `Tamil Nadu` | Place-of-supply home state |
| `FACTORY_STATE_CODE` | `33` | GST home state code |
| `FACTORY_ADDRESS` | `42, Industrial Estate, Thuvakudi, Tiruchirappalli, Tamil Nadu - 620015` | Address on GST invoices |
| `FACTORY_PHONE` | `+91 431 2501234` | Contact phone on GST invoices |
| `VARIANCE_TOLERANCE_PCT` | `3.0` | Threshold (%) for production variance flags |

---

## 10. Documentation

- [`docs/DESIGN.md`](docs/DESIGN.md) — System architecture, `ExactDecimal` precision, WAC costing & security model
- [`docs/DESIGN_NOTE_SUBMISSION.md`](docs/DESIGN_NOTE_SUBMISSION.md) — Concise 2-page design note with ER diagram for evaluation
- [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) — Step-by-step instructions by user role
- [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md) — Sub-8-minute demo walkthrough matching Section 5
