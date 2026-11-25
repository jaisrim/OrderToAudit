# Demo Video Walkthrough Script (< 8 Minutes)

Target duration: **~6–7 minutes**. Follow the exact Section 5 Benchmark order:

1. **[0:00 - 0:45] Intro & Architecture**:
   - Show login screen with 5 RBAC roles and explain the two linked loops (Sales + Production meeting at Finished Goods Stock).
2. **[0:45 - 1:30] Step 1 — Raw Material Purchase (`admin`)**:
   - Open Purchases -> Record 60 kg Flour @ ₹45/kg -> Show Stock Summary updating Flour from 100 kg to 160 kg (WAC ₹43.125/kg).
3. **[1:30 - 3:00] Steps 2 & 3 — BOM Production Run (`supervisor`)**:
   - Switch to `supervisor` (optionally show Tamil floor toggle).
   - Start 1 batch of Murukku 200g; issue 40 kg Flour, 10.5 L Oil (+0.5 L), 1.2 kg Spice.
   - Complete run: 188 good packets, 6 damaged pouches, 9 cartons used.
   - Show automatic stock updates (Flour 120 kg, Oil 19.5 L, Pouches 306 pcs, Finished Murukku 238 pkts) and automatic flags (**-6% yield**, **+5% oil**).
4. **[3:00 - 3:45] Step 4 — Mobile Field Order Entry (`salesman_a`)**:
   - Open Mobile Order view in responsive mobile viewport -> Select Retailer A (Tamil Nadu) -> Order 150 pkts -> Submit directly to factory (also briefly show Offline Queue toggle).
5. **[3:45 - 4:45] Step 5 — Admin Verification, GST Invoice PDF & Dispatch (`admin`)**:
   - Open Order -> Show Stock OK (238 available vs 150 ordered) -> Approve -> Generate GST Invoice (`₹7,500 + ₹187.50 CGST + ₹187.50 SGST = ₹7,875`) -> Download PDF -> Record Dispatch (FG stock drops to 88 pkts).
6. **[4:45 - 5:30] Step 6 — Insufficient Stock & Inter-State IGST (`salesman_b` + `admin`)**:
   - Salesman B orders 120 pkts for Distributor B (Karnataka).
   - Admin opens order -> Show **Shortage of 32 packets flagged**, approval blocked, **IGST** tax preview, and link to Production Demand Planner.
7. **[5:30 - 6:15] Steps 7 & 8 — Partial Payment & Cost Per Packet (`admin`)**:
   - Record ₹4,000 payment from Retailer A -> Show **₹3,875** outstanding.
   - Add ₹1,200 labour + ₹600 gas/power to the run -> Show Cost/Packet **`₹31.14`** and margin `₹18.86`.
8. **[6:15 - 7:15] Step 9 — Auditor Reports & Owner Dashboard (`auditor` & `owner`)**:
   - Log in as `auditor` -> Show GSTR-1/3B, Stock Ledger reconciliation, Ageing, and CSV/Excel/PDF/Tally export.
   - Log in as `owner` -> Show Chart.js dashboard & variance/shortage alerts.
