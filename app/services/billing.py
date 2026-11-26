from datetime import date, timedelta
from decimal import Decimal

from flask import current_app

from app.extensions import db
from app.models import (
    CreditNote,
    Dispatch,
    Invoice,
    InvoiceItem,
    Payment,
    SalesOrder,
    round_money,
    to_decimal,
)
from app.services.audit import record_audit
from app.services.sequences import get_financial_year, next_doc_number
from app.services.stock import InsufficientStockError, get_current_qty, record_movement


def is_customer_inter_state(customer) -> bool:
    """Determine whether supply to a customer is Inter-State (IGST) vs Intra-State (CGST+SGST)."""
    factory_state = "Tamil Nadu"
    factory_code = "33"
    try:
        factory_state = current_app.config.get("FACTORY_STATE", "Tamil Nadu")
        factory_code = current_app.config.get("FACTORY_STATE_CODE", "33")
    except RuntimeError:
        pass

    cust_state = (customer.state or "").strip().lower()
    f_state = factory_state.strip().lower()
    cust_code = (customer.state_code or "").strip()
    f_code = str(factory_code).strip()

    if cust_state == f_state:
        return False
    if cust_code and f_code and cust_code == f_code and cust_state in ("", "tn", f_state):
        return False
    return True


def generate_gst_invoice(
    order_id: int,
    admin_user,
    invoice_date: date | None = None,
    credit_days: int = 15,
) -> Invoice:
    """Generate a GST-compliant tax invoice from an approved SalesOrder."""
    order = db.session.get(SalesOrder, order_id)
    if not order:
        raise ValueError("Sales order not found.")
    if order.invoice:
        raise ValueError(f"Invoice {order.invoice.invoice_no} already exists for {order.order_no}.")
    if order.status != "approved":
        raise ValueError(f"Order {order.order_no} must be approved before invoicing.")

    inv_date = invoice_date or date.today()
    fy = get_financial_year(inv_date)

    customer = order.customer
    is_inter_state = is_customer_inter_state(customer)

    invoice = Invoice(
        invoice_no=next_doc_number(Invoice, "invoice_no", "INV", inv_date),
        financial_year=fy,
        sales_order_id=order.id,
        customer_id=customer.id,
        invoice_date=inv_date,
        due_date=inv_date + timedelta(days=credit_days),
        place_of_supply_state=customer.state,
        place_of_supply_code=customer.state_code,
        is_inter_state=is_inter_state,
        taxable_value=Decimal("0.00"),
        total_amount=Decimal("0.00"),
        status="unpaid",
        created_by_id=admin_user.id,
    )
    db.session.add(invoice)
    db.session.flush()

    taxable_sum = Decimal("0.00")
    cgst_sum = Decimal("0.00")
    sgst_sum = Decimal("0.00")
    igst_sum = Decimal("0.00")

    for o_item in order.items:
        taxable = round_money(o_item.quantity * o_item.unit_price)
        gst_rate = round_money(o_item.gst_rate)

        if is_inter_state:
            cgst_rate = Decimal("0.00")
            sgst_rate = Decimal("0.00")
            igst_rate = gst_rate
            cgst_amt = Decimal("0.00")
            sgst_amt = Decimal("0.00")
            igst_amt = round_money(taxable * igst_rate / Decimal("100"))
        else:
            half_rate = (gst_rate / Decimal("2")).quantize(Decimal("0.01"))
            cgst_rate = half_rate
            sgst_rate = half_rate
            igst_rate = Decimal("0.00")
            cgst_amt = round_money(taxable * cgst_rate / Decimal("100"))
            sgst_amt = round_money(taxable * sgst_rate / Decimal("100"))
            igst_amt = Decimal("0.00")

        line_total = round_money(taxable + cgst_amt + sgst_amt + igst_amt)
        inv_item = InvoiceItem(
            invoice_id=invoice.id,
            product_id=o_item.product_id,
            hsn_code=o_item.product.hsn_code,
            quantity=o_item.quantity,
            unit_price=o_item.unit_price,
            gst_rate=gst_rate,
            taxable_value=taxable,
            cgst_rate=cgst_rate,
            cgst_amount=cgst_amt,
            sgst_rate=sgst_rate,
            sgst_amount=sgst_amt,
            igst_rate=igst_rate,
            igst_amount=igst_amt,
            line_total=line_total,
        )
        db.session.add(inv_item)

        taxable_sum = round_money(taxable_sum + taxable)
        cgst_sum = round_money(cgst_sum + cgst_amt)
        sgst_sum = round_money(sgst_sum + sgst_amt)
        igst_sum = round_money(igst_sum + igst_amt)

    invoice.taxable_value = taxable_sum
    invoice.cgst_amount = cgst_sum
    invoice.sgst_amount = sgst_sum
    invoice.igst_amount = igst_sum
    invoice.total_amount = round_money(taxable_sum + cgst_sum + sgst_sum + igst_sum)

    order.status = "invoiced"

    record_audit(
        action="CREATE",
        entity_type="Invoice",
        entity_id=invoice.id,
        entity_ref=invoice.invoice_no,
        details=(
            f"Generated GST invoice {invoice.invoice_no} for {customer.name} "
            f"({ 'IGST' if is_inter_state else 'CGST+SGST' }: ₹{invoice.total_amount})"
        ),
        new_values={
            "taxable_value": str(invoice.taxable_value),
            "cgst": str(invoice.cgst_amount),
            "sgst": str(invoice.sgst_amount),
            "igst": str(invoice.igst_amount),
            "total": str(invoice.total_amount),
        },
        user=admin_user,
    )
    db.session.commit()
    return invoice


def record_dispatch(
    invoice_id: int,
    admin_user,
    dispatch_date: date | None = None,
    vehicle_no: str = "",
    driver_name: str = "",
    notes: str = "",
) -> Dispatch:
    """Dispatch an invoiced order and reduce finished-goods stock atomically."""
    invoice = db.session.get(Invoice, invoice_id)
    if not invoice:
        raise ValueError("Invoice not found.")
    if invoice.status == "cancelled":
        raise ValueError("Cannot dispatch a cancelled invoice.")
    if invoice.dispatches:
        raise ValueError(f"Invoice {invoice.invoice_no} has already been dispatched.")

    d_date = dispatch_date or date.today()

    # Check stock first for all lines before mutating
    for inv_item in invoice.items:
        avail = get_current_qty("product", inv_item.product_id)
        if avail < inv_item.quantity:
            raise InsufficientStockError(
                item_name=inv_item.product.name,
                available=avail,
                required=inv_item.quantity,
                unit=inv_item.product.unit,
            )

    dispatch = Dispatch(
        dispatch_no=next_doc_number(Dispatch, "dispatch_no", "DSP", d_date),
        sales_order_id=invoice.sales_order_id,
        invoice_id=invoice.id,
        dispatch_date=d_date,
        vehicle_no=vehicle_no.strip(),
        driver_name=driver_name.strip(),
        notes=notes.strip(),
        dispatched_by_id=admin_user.id,
    )
    db.session.add(dispatch)
    db.session.flush()

    for inv_item in invoice.items:
        record_movement(
            item_type="product",
            item_id=inv_item.product_id,
            movement_type="DISPATCH_OUT",
            qty_delta=-inv_item.quantity,
            unit=inv_item.product.unit,
            unit_cost=inv_item.unit_price,
            source_type="Dispatch",
            source_id=dispatch.id,
            source_ref=f"{dispatch.dispatch_no} ({invoice.invoice_no})",
            movement_date=d_date,
            notes=f"Dispatched to {invoice.customer.name}",
            user=admin_user,
        )

    invoice.sales_order.status = "dispatched"

    record_audit(
        action="DISPATCH",
        entity_type="Dispatch",
        entity_id=dispatch.id,
        entity_ref=dispatch.dispatch_no,
        details=f"Dispatched {invoice.invoice_no} via {dispatch.dispatch_no}",
        user=admin_user,
    )
    db.session.commit()
    return dispatch


def record_payment(
    invoice_id: int,
    amount,
    payment_mode: str,
    admin_user,
    payment_date: date | None = None,
    reference_no: str = "",
    notes: str = "",
) -> Payment:
    """Record full or partial customer payment against an invoice."""
    invoice = db.session.get(Invoice, invoice_id)
    if not invoice:
        raise ValueError("Invoice not found.")
    if invoice.status == "cancelled":
        raise ValueError("Cannot record payment for a cancelled invoice.")

    amt = round_money(amount)
    if amt <= Decimal("0.00"):
        raise ValueError("Payment amount must be greater than zero.")

    outstanding = invoice.outstanding_amount
    if amt > outstanding:
        raise ValueError(
            f"Payment ₹{amt} exceeds outstanding balance ₹{outstanding} for {invoice.invoice_no}."
        )

    p_date = payment_date or date.today()
    payment = Payment(
        payment_no=next_doc_number(Payment, "payment_no", "PAY", p_date),
        invoice_id=invoice.id,
        customer_id=invoice.customer_id,
        payment_date=p_date,
        amount=amt,
        payment_mode=payment_mode.strip().lower(),
        reference_no=reference_no.strip(),
        notes=notes.strip(),
        recorded_by_id=admin_user.id,
    )
    db.session.add(payment)

    invoice.paid_amount = round_money(to_decimal(invoice.paid_amount) + amt)
    if invoice.outstanding_amount == Decimal("0.00"):
        invoice.status = "paid"
    else:
        invoice.status = "partial"

    record_audit(
        action="PAYMENT",
        entity_type="Payment",
        entity_id=payment.id,
        entity_ref=payment.payment_no,
        details=(
            f"Recorded {payment_mode.upper()} payment ₹{amt} against {invoice.invoice_no}; "
            f"remaining outstanding ₹{invoice.outstanding_amount}"
        ),
        new_values={
            "paid_amount": str(invoice.paid_amount),
            "outstanding": str(invoice.outstanding_amount),
            "status": invoice.status,
        },
        user=admin_user,
    )
    db.session.commit()
    return payment


def cancel_invoice_with_credit_note(
    invoice_id: int,
    reason: str,
    admin_user,
    issue_date: date | None = None,
    restore_stock: bool = True,
) -> CreditNote:
    """Cancel a posted invoice by issuing a Credit Note (never deleting financial records)."""
    invoice = db.session.get(Invoice, invoice_id)
    if not invoice:
        raise ValueError("Invoice not found.")
    if invoice.status == "cancelled":
        raise ValueError(f"Invoice {invoice.invoice_no} is already cancelled.")
    if to_decimal(invoice.paid_amount) > Decimal("0.00"):
        raise ValueError(
            f"Cannot cancel invoice {invoice.invoice_no} with ₹{invoice.paid_amount} paid."
        )
    if not reason or not reason.strip():
        raise ValueError("A cancellation reason is required for the Credit Note.")

    cn_date = issue_date or date.today()
    cn = CreditNote(
        credit_note_no=next_doc_number(CreditNote, "credit_note_no", "CN", cn_date),
        financial_year=get_financial_year(cn_date),
        invoice_id=invoice.id,
        issue_date=cn_date,
        reason=reason.strip(),
        taxable_value=invoice.taxable_value,
        cgst_amount=invoice.cgst_amount,
        sgst_amount=invoice.sgst_amount,
        igst_amount=invoice.igst_amount,
        total_amount=invoice.total_amount,
        created_by_id=admin_user.id,
    )
    db.session.add(cn)
    db.session.flush()

    if restore_stock and invoice.dispatches:
        for inv_item in invoice.items:
            record_movement(
                item_type="product",
                item_id=inv_item.product_id,
                movement_type="ADJUSTMENT",
                qty_delta=inv_item.quantity,
                unit=inv_item.product.unit,
                unit_cost=inv_item.unit_price,
                source_type="CreditNote",
                source_id=cn.id,
                source_ref=cn.credit_note_no,
                movement_date=cn_date,
                notes=f"Stock returned on cancellation of {invoice.invoice_no}",
                user=admin_user,
            )

    invoice.status = "cancelled"
    invoice.sales_order.status = "cancelled"

    record_audit(
        action="CANCEL",
        entity_type="Invoice",
        entity_id=invoice.id,
        entity_ref=invoice.invoice_no,
        details=f"Cancelled {invoice.invoice_no} via Credit Note {cn.credit_note_no}: {reason}",
        new_values={"credit_note_no": cn.credit_note_no},
        user=admin_user,
    )
    db.session.commit()
    return cn
