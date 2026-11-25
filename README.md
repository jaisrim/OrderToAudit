# Order-to-Audit ERP
### NIT Trichy – Centre for Digital Infrastructure | Winter Internship 2026

> A complete, production-ready **Order-to-Audit Management System** for a small South Indian snacks manufacturer — built with Python Flask, SQLAlchemy, Bootstrap 5, and Chart.js.

---

## Overview

**Sri Kaveri Traditional Snacks Pvt. Ltd.** manufactures Murukku, Mixture, Chips, and Sweets. This ERP system digitises their entire business workflow:

```
Sales Order → Verification → GST Invoice → Dispatch → Receivables → Payment
     ↕
Purchase → Raw Material Stock → BOM Production → Variance Analysis → Costing
```

The system enforces **role-based access control** across five user roles, generates **GST-compliant PDF invoices**, maintains an **immutable stock ledger**, computes **weighted-average cost (WAC)**, and exports reports to PDF / Excel / CSV / Tally XML.

---

## Features

| Module | Key Capabilities |
|---|---|
| **Authentication & RBAC** | Secure bcrypt hashing, 5 roles, backend route enforcement, session timeout |
| **Master Data** | Products, customers, suppliers, raw materials, UoM, GST rates, BOM |
| **Sales Orders** | Mobile-optimised PWA entry, offline sync, approval queue, rejection with reason |
| **Purchase Management** | Supplier invoices, automatic WAC stock updates, purchase ledger |
| **Production & BOM** | BOM explosion, batch planning, actual consumption, damaged materials, yield & variance alerts |
| **GST Billing** | CGST/SGST (intra-state) and IGST (inter-state), ReportLab PDF invoices, credit notes |
| **Inventory** | Immutable movement ledger, low-stock alerts, adjustment entries, reconciliation |
| **Receivables & Payments** | Invoice-wise payment recording, ageing, outstanding summary |
| **Reports & Exports** | Sales register, GST summary, purchase register, stock ledger, production report, costing, receivables, audit log — all exportable as PDF / Excel / CSV / Tally XML |
| **Dashboards** | Role-specific dashboards with Chart.js charts (yield trend, stock levels, receivables) |

---

## User Roles

| Role | Key Access |
|---|---|
| **Salesman** | Mobile order entry, own order status |
| **Factory Admin** | Order approval, invoicing, dispatch, payments, all masters |
| **Production Supervisor** | Production batch recording, material issues, damaged goods |
| **Accountant / Auditor** | Read-only: all reports, invoices, stock ledger, audit log |
| **Owner** | Executive dashboard, all KPIs, alerts, charts |

---

## Technology Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, Flask 3.x, Flask-SQLAlchemy, Flask-Login, Flask-WTF, Flask-Migrate |
| Database | SQLite (dev) — PostgreSQL-compatible architecture |
| Frontend | Bootstrap 5.3, Jinja2, Chart.js 4.4, vanilla JavaScript |
| PDF Generation | ReportLab |
| Excel Export | openpyxl |
| WSGI Server | Waitress (production), Flask dev server (development) |
| Testing | Pytest 9.x |
| Security | CSRF tokens (Flask-WTF), bcrypt password hashing, role enforcement on every route |

---

## Project Folder Structure

```
OrderToAudit/
├── app/
│   ├── __init__.py          # Application factory
│   ├── config.py            # Config, TestingConfig
│   ├── decorators.py        # @roles_required decorator
│   ├── extensions.py        # db, login_manager, csrf, migrate
│   ├── models.py            # All SQLAlchemy models (ExactDecimal BigInt)
│   ├── routes/
│   │   ├── auth.py          # Login, logout, user management
│   │   ├── billing.py       # Invoices, dispatch, payments, credit notes
│   │   ├── dashboard.py     # Role-specific dashboards + Chart.js API
│   │   ├── inventory.py     # Stock summary, ledger, adjustments
│   │   ├── masters.py       # Products, customers, suppliers, materials, BOM
│   │   ├── production.py    # Batches, consumption, output, variance
│   │   ├── purchases.py     # Purchase orders and stock updates
│   │   ├── reports.py       # All report views and exports
│   │   └── sales.py         # Order entry, approval queue, offline sync
│   ├── services/
│   │   ├── audit.py         # Audit log recording
│   │   ├── billing.py       # GST calculation, invoice creation
│   │   ├── pdf_service.py   # ReportLab PDF invoice + reports
│   │   ├── production.py    # BOM explosion, variances, costing
│   │   ├── purchasing.py    # WAC update logic
│   │   ├── reports.py       # CSV/Excel/PDF/Tally XML exports
│   │   ├── sales.py         # Order creation, approval, rejection
│   │   ├── sequences.py     # FY-scoped document numbers
│   │   ├── stock.py         # Immutable ledger, reconcile, low-stock
│   │   └── units.py         # Unit conversions (kg↔g, L↔mL, carton↔pkt)
│   ├── static/
│   │   ├── css/app.css      # ERP navy theme, responsive, status pills
│   │   ├── js/app.js        # Sidebar, form validation
│   │   ├── js/dashboard.js  # Chart.js charts
│   │   └── manifest.json    # PWA manifest (mobile)
│   └── templates/
│       ├── base.html        # Bootstrap 5 layout, sidebar, CSRF
│       ├── auth/            # Login, user management
│       ├── dashboard/       # Owner, admin, production dashboards
│       ├── masters/         # Products, customers, suppliers, BOM
│       ├── purchases/       # Purchase entry and history
│       ├── production/      # Batch list, detail, planner
│       ├── inventory/       # Stock summary, ledger, adjust
│       ├── sales/           # Mobile order, queue, detail
│       ├── billing/         # Invoices, payments
│       ├── reports/         # All report pages
│       └── errors/          # 403, 404, 500 error pages
├── docs/
│   ├── DESIGN.md                  # Architecture, ER model, design decisions
│   ├── DESIGN_NOTE_SUBMISSION.md  # 2-page academic design note
│   ├── DEMO_WALKTHROUGH.md        # 8-minute demo script
│   └── USER_GUIDE.md              # Role-by-role user guide
├── tests/
│   ├── conftest.py                   # Pytest fixtures (test client, seed DB)
│   ├── test_auth_rbac.py             # Login, RBAC enforcement
│   ├── test_benchmark_scenario.py    # Section 5 end-to-end benchmark
│   ├── test_dashboards_and_ui.py     # Role dashboards, charts, inventory
│   ├── test_production_and_costing.py# BOM variance, cost/packet, BOM clone
│   ├── test_sales_gst_payments.py    # Offline sync, IGST, credit note, PDF
│   └── test_units_and_stock.py       # Unit conversions, negative stock, reconcile
├── .env.example             # Environment variable template
├── .gitignore
├── Dockerfile               # Container build
├── docker-compose.yml       # Compose for app + (optional) PostgreSQL
├── Procfile                 # Heroku/Railway deployment
├── requirements.txt
├── run.py                   # Development entry point
├── seed.py                  # CLI entry point for seeding benchmark data
└── verify_benchmark.py      # Runs Section 5 benchmark, prints expected vs actual
```

---

## Installation — Windows

### Prerequisites

- Python 3.13 (download from [python.org](https://www.python.org/downloads/))
- Git

### Step 1 — Clone the repository

```bat
git clone https://github.com/jaisrim/OrderToAudit.git
cd OrderToAudit
```

### Step 2 — Create a virtual environment

```bat
python -m venv .venv
.venv\Scripts\activate
```

Your prompt will now show `(.venv)`.

### Step 3 — Install dependencies

```bat
pip install -r requirements.txt
```

### Step 4 — Configure environment variables

```bat
copy .env.example .env
```

Open `.env` in any text editor and set:

```env
SECRET_KEY=your-long-random-secret-key-here
FLASK_ENV=development
DATABASE_URL=sqlite:///order_to_audit.db
```

> **Tip:** Generate a secret key with:
> ```bat
> python -c "import secrets; print(secrets.token_hex(32))"
> ```

### Step 5 — Seed the database

```bat
python seed.py
```

This creates all tables and loads the **Section 5 benchmark scenario** (products, customers, suppliers, materials, BOM, users, orders, production, invoices, payments).

### Step 6 — Run the application

```bat
python run.py
```

Open your browser at: **http://127.0.0.1:5000**

---

## Demo Login Credentials

All accounts use the password: **`Demo@123`**

| Role | Email | Access |
|---|---|---|
| Owner | `owner@kaveri.com` | Executive dashboard, all KPIs |
| Factory Admin | `admin@kaveri.com` | All operations, masters, billing |
| Salesman | `salesman@kaveri.com` | Mobile order entry, own orders |
| Production Supervisor | `production@kaveri.com` | Production batches, consumption |
| Accountant / Auditor | `accountant@kaveri.com` | Read-only reports, audit log |
| Salesman 2 | `salesman2@kaveri.com` | Second salesman (testing) |

---

## Running Tests

Ensure the virtual environment is active, then:

```bat
.venv\Scripts\python.exe -m pytest tests\ -v
```

Expected output:

```
10 passed in ~60s
```

### Test coverage

| Test file | What it covers |
|---|---|
| `test_auth_rbac.py` | Login redirects by role, backend RBAC on protected routes |
| `test_benchmark_scenario.py` | Full Section 5 workflow: orders, production, invoices, payments |
| `test_dashboards_and_ui.py` | All role dashboards, Chart.js API, inventory adjustment |
| `test_production_and_costing.py` | BOM explosion, yield variance, cost/packet (₹31.1436) |
| `test_sales_gst_payments.py` | Offline sync idempotency, IGST, credit note, PDF, CSV export |
| `test_units_and_stock.py` | Unit conversion, negative stock prevention, reconciliation |

---

## Benchmark Verification

Run the benchmark verification script to confirm all Section 5 expected values:

```bat
python verify_benchmark.py
```

### Section 5 Benchmark Results

| Metric | Expected | Result |
|---|---|---|
| Flour WAC after purchase | ₹43.1250 / kg | ✅ |
| Oil WAC | ₹120.00 / L | ✅ |
| Flour consumed (40 kg batch) | 40.00 kg | ✅ |
| Flour stock after production | 120.00 kg | ✅ |
| Oil stock after production | 19.50 L | ✅ |
| Pouches stock after production | 306 pcs | ✅ |
| FG Murukku produced | 188 pkts | ✅ |
| FG Murukku after dispatch 150 | 88 pkts | ✅ |
| Retailer A invoice (intra-state) | CGST ₹187.50 + SGST ₹187.50 | ✅ |
| Retailer A total | ₹7,875.00 | ✅ |
| Outstanding after ₹4,000 payment | ₹3,875.00 | ✅ |
| Distributor B shortfall (120 req.) | 32 pkts short | ✅ |
| Cost per packet (Murukku) | **₹31.1436** | ✅ |
| Yield variance | **−6.00%** (flagged) | ✅ |
| Oil usage variance | **+5.00%** (flagged) | ✅ |
| Stock ledger reconciled | True | ✅ |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | *(required)* | Flask session signing key |
| `FLASK_ENV` | `development` | `development` or `production` |
| `DATABASE_URL` | `sqlite:///order_to_audit.db` | SQLAlchemy database URI |
| `MAIL_SERVER` | *(optional)* | SMTP server for email alerts |
| `LOW_STOCK_ALERT_EMAIL` | *(optional)* | Email address for stock alerts |

---

## Key Design Decisions

### ExactDecimal — No Floating Point Money
All financial amounts and stock quantities are stored as `BigInteger` with a fixed scale factor (money ×100, qty ×1000, rate ×10000). This avoids IEEE 754 rounding errors in financial calculations.

### WAC Valuation (not FIFO)
Weighted-average cost is used because bulk raw materials (rice flour, oil) are mixed across batches — per-batch FIFO tracking is impractical.

### Immutable Stock Ledger
Every stock change is recorded as an append-only `StockMovement` row. Balances are always derived from the ledger; there is no direct balance column to corrupt.

### RBAC on Every Route
The `@roles_required(...)` decorator is applied to every blueprint route. POST handlers additionally verify the caller's role and return an HTTP 403 / redirect on violations — not just hidden UI buttons.

### Negative Stock Prevention
`stock.record_movement()` raises a `StockError` if a deduction would push the balance below zero. Production and dispatch routes catch this and show a user-friendly error.

---

## Screenshots

> *Add screenshots of the application here during your demo.*

Suggested screenshots:
1. Owner dashboard (Chart.js charts)
2. Mobile salesman order entry
3. BOM production batch detail
4. GST invoice PDF
5. Reports — Stock ledger

---

## Deployment (Optional)

### Docker

```bat
docker compose up --build
```

### Heroku / Railway

The `Procfile` is included. Set the `DATABASE_URL` environment variable to a PostgreSQL URL.

---

## Acknowledgements

Developed as part of the **NIT Trichy – Centre for Digital Infrastructure** Winter Internship 2026 selection assignment.

**Company**: Sri Kaveri Traditional Snacks Pvt. Ltd. (fictional case study)  
**Problem statement**: Winter Internship Application 2026 — Order-to-Audit System for a Small Food Manufacturer
