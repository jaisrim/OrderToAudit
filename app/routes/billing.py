from datetime import date
from urllib.parse import quote

from flask import Blueprint, Response, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.decorators import roles_required
from app.models import Invoice, Payment
from app.services.billing import (
    cancel_invoice_with_credit_note,
    record_dispatch,
    record_payment,
)
from app.services.pdf_service import build_invoice_pdf

billing_bp = Blueprint("billing", __name__, url_prefix="/billing")


@billing_bp.route("/invoices")
@login_required
@roles_required("admin", "owner", "accountant", "salesman")
def invoices():
    q = Invoice.query
    if current_user.has_role("salesman"):
        q = q.join(Invoice.sales_order).filter_by(salesman_id=current_user.id)
    status = request.args.get("status", "")
    if status:
        q = q.filter(Invoice.status == status)
    invoice_list = q.order_by(Invoice.invoice_date.desc(), Invoice.id.desc()).all()
    return render_template("billing/invoices.html", invoices=invoice_list, status=status)


@billing_bp.route("/invoices/<int:invoice_id>", methods=["GET", "POST"])
@login_required
@roles_required("admin", "owner", "accountant", "salesman")
def invoice_detail(invoice_id: int):
    invoice = Invoice.query.get_or_404(invoice_id)
    if current_user.has_role("salesman") and invoice.sales_order.salesman_id != current_user.id:
        from flask import abort

        abort(403)

    if request.method == "POST":
        if not current_user.has_role("admin"):
            flash("Only Factory Admin can dispatch, record payments, or cancel invoices.", "danger")
            return redirect(url_for("billing.invoice_detail", invoice_id=invoice.id))

        action = request.form.get("action", "")
        try:
            if action == "dispatch":
                dsp = record_dispatch(
                    invoice.id,
                    current_user,
                    dispatch_date=date.fromisoformat(
                        request.form.get("dispatch_date", date.today().isoformat())
                    ),
                    vehicle_no=request.form.get("vehicle_no", ""),
                    driver_name=request.form.get("driver_name", ""),
                    notes=request.form.get("notes", ""),
                )
                flash(f"Dispatched {invoice.invoice_no} ({dsp.dispatch_no}). Stock updated!", "success")
            elif action == "payment":
                pay = record_payment(
                    invoice_id=invoice.id,
                    amount=request.form.get("amount", "0"),
                    payment_mode=request.form.get("payment_mode", "upi"),
                    admin_user=current_user,
                    payment_date=date.fromisoformat(
                        request.form.get("payment_date", date.today().isoformat())
                    ),
                    reference_no=request.form.get("reference_no", ""),
                    notes=request.form.get("notes", ""),
                )
                flash(
                    f"Payment {pay.payment_no} of ₹{pay.amount} recorded. Outstanding: ₹{invoice.outstanding_amount}",
                    "success",
                )
            elif action == "cancel_credit_note":
                reason = request.form.get("reason", "")
                restore_stock = request.form.get("restore_stock") == "on"
                cn = cancel_invoice_with_credit_note(
                    invoice.id, reason, current_user, restore_stock=restore_stock
                )
                flash(
                    f"Invoice cancelled via Credit Note {cn.credit_note_no}. Financial history preserved.",
                    "warning",
                )
        except Exception as exc:
            flash(str(exc), "danger")

        return redirect(url_for("billing.invoice_detail", invoice_id=invoice.id))

    share_msg = (
        f"Tax Invoice {invoice.invoice_no} from {current_app.config['FACTORY_NAME']} | "
        f"Customer: {invoice.customer.name} | Total: Rs. {invoice.total_amount} | "
        f"Balance Due: Rs. {invoice.outstanding_amount}"
    )
    whatsapp_url = f"https://wa.me/?text={quote(share_msg)}"
    return render_template(
        "billing/invoice_detail.html",
        invoice=invoice,
        whatsapp_url=whatsapp_url,
        today=date.today().isoformat(),
    )


@billing_bp.route("/invoices/<int:invoice_id>/pdf")
@login_required
@roles_required("admin", "owner", "accountant", "salesman")
def invoice_pdf(invoice_id: int):
    invoice = Invoice.query.get_or_404(invoice_id)
    if current_user.has_role("salesman") and invoice.sales_order.salesman_id != current_user.id:
        from flask import abort

        abort(403)

    pdf_bytes = build_invoice_pdf(invoice, current_app.config)
    filename = invoice.invoice_no.replace("/", "_") + ".pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@billing_bp.route("/payments", methods=["GET", "POST"])
@login_required
@roles_required("admin", "owner", "accountant")
def payments():
    if request.method == "POST":
        if not current_user.has_role("admin"):
            flash("Only Factory Admin can record customer payments.", "danger")
            return redirect(url_for("billing.payments"))
        try:
            pay = record_payment(
                invoice_id=request.form.get("invoice_id", type=int),
                amount=request.form.get("amount", "0"),
                payment_mode=request.form.get("payment_mode", "upi"),
                admin_user=current_user,
                payment_date=date.fromisoformat(
                    request.form.get("payment_date", date.today().isoformat())
                ),
                reference_no=request.form.get("reference_no", ""),
                notes=request.form.get("notes", ""),
            )
            flash(f"Payment {pay.payment_no} (₹{pay.amount}) recorded!", "success")
            return redirect(url_for("billing.payments"))
        except Exception as exc:
            flash(str(exc), "danger")

    all_payments = Payment.query.order_by(Payment.payment_date.desc(), Payment.id.desc()).all()
    open_invoices = (
        Invoice.query.filter(Invoice.status.in_(["unpaid", "partial"]))
        .order_by(Invoice.invoice_date)
        .all()
    )
    return render_template(
        "billing/payments.html",
        payments=all_payments,
        open_invoices=open_invoices,
        today=date.today().isoformat(),
    )
