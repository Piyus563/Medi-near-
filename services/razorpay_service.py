"""
MediNear AI — Razorpay Test Payment Integration Service (services/razorpay_service.py)
Handles server-side order creation, atomic stock reservation, cryptographic signature
verification, payment capture verification, failure stock release, and webhook idempotency.
"""

import os
import json
import hashlib
import logging
import random
import razorpay

from models import (
    db, get_utc_now, User, Pharmacy, PharmacyInventory, Cart, CartItem,
    Prescription, Order, OrderItem, FulfilmentGroup, DeliveryAssignment,
    OrderEvent, Payment, PaymentEvent, Notification, log_audit_event
)

logger = logging.getLogger("medinear.razorpay")


def get_razorpay_credentials() -> tuple[str, str, str]:
    """Reads Razorpay credentials safely from environment variables."""
    key_id = (os.environ.get("RAZORPAY_KEY_ID") or "").strip()
    key_secret = (os.environ.get("RAZORPAY_KEY_SECRET") or "").strip()
    webhook_secret = (os.environ.get("RAZORPAY_WEBHOOK_SECRET") or "").strip()
    return key_id, key_secret, webhook_secret


def is_test_key(key_id: str) -> bool:
    """Enforces Test Mode only so live credentials cannot be used accidentally."""
    return bool(key_id and key_id.startswith("rzp_test_"))


def get_razorpay_client():
    """Returns configured official Razorpay SDK client in Test Mode."""
    key_id, key_secret, _ = get_razorpay_credentials()
    if not key_id or not key_secret:
        raise ValueError("Razorpay Test API credentials (RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET) are not configured.")
    if key_id.startswith("rzp_live_"):
        raise ValueError("Live Razorpay keys are blocked. Only Razorpay Test Mode keys (rzp_test_*) are allowed.")
    return razorpay.Client(auth=(key_id, key_secret))


def compute_cart_totals(cart: Cart) -> tuple[float, float, float, float, int]:
    """Calculates authoritative server-side totals in INR and paise."""
    subtotal = round(float(cart.subtotal), 2)
    delivery_fee = 0.0 if subtotal >= 499.0 else 30.0
    tax_amount = round(subtotal * 0.05, 2)
    total_amount = round(subtotal + delivery_fee + tax_amount, 2)
    amount_paise = int(round(total_amount * 100))
    return subtotal, delivery_fee, tax_amount, total_amount, amount_paise


def compute_cart_signature(user_id: int, cart: Cart, delivery_address: str, locality: str, prescription_id) -> str:
    """Produces deterministic hash of cart & delivery details to prevent duplicate order creation."""
    items_repr = sorted([
        f"{item.pharmacy_id}:{item.product_id}:{item.quantity}:{item.unit_price}"
        for item in cart.items
    ])
    raw = json.dumps({
        "user_id": user_id,
        "items": items_repr,
        "delivery_address": delivery_address.strip().lower(),
        "locality": locality.strip().lower(),
        "prescription_id": str(prescription_id or "")
    }, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def release_order_inventory(order: Order) -> bool:
    """Idempotently releases reserved inventory for an unpaid/failed/cancelled order."""
    if not order or not order.inventory_reserved:
        return False

    for item in order.items:
        inv = PharmacyInventory.query.filter_by(
            pharmacy_id=item.pharmacy_id,
            product_id=item.product_id
        ).first()
        if inv:
            inv.reserved_quantity = max(0, (inv.reserved_quantity or 0) - item.quantity)

    order.inventory_reserved = False
    return True


def create_razorpay_checkout_order(user_id: int, data: dict, client_factory=None) -> tuple[dict, int]:
    """
    Validates cart, stock, address, and prescriptions; creates local Order (PAYMENT_PENDING)
    and Razorpay Order via official SDK. Keeps cart intact until verified payment.
    """
    cart = Cart.query.filter_by(user_id=user_id).first()
    if not cart or not cart.items:
        return {"success": False, "message": "Your cart is empty."}, 400

    user = db.session.get(User, user_id)
    if not user:
        return {"success": False, "message": "Authenticated user not found."}, 401

    recipient_name = (data.get("recipient_name") or user.name or "").strip()
    recipient_phone = (data.get("recipient_phone") or user.phone or "").strip()
    delivery_address_text = (data.get("delivery_address") or "").strip()
    delivery_locality = (data.get("locality") or "Sevoke Road").strip()
    delivery_pincode = (data.get("pincode") or "734001").strip()
    prescription_id = data.get("prescription_id")

    if not recipient_name or not recipient_phone or not delivery_address_text:
        return {"success": False, "message": "Recipient name, phone, and delivery address are required."}, 400

    # Prescription Compliance Validation
    requires_rx = cart.requires_prescription
    prescription_record = None
    if requires_rx:
        if not prescription_id:
            return {
                "success": False,
                "message": "Prescription is required for scheduled medicines in your cart. Please select or upload a valid prescription."
            }, 400
        try:
            rx_id_int = int(prescription_id)
        except (TypeError, ValueError):
            return {"success": False, "message": "Invalid prescription selection."}, 400
        prescription_record = db.session.get(Prescription, rx_id_int)
        if not prescription_record or prescription_record.user_id != user_id:
            return {"success": False, "message": "Invalid prescription selected."}, 400

    # Check Razorpay client & keys before mutating DB
    key_id, _, _ = get_razorpay_credentials()
    try:
        rzp_client = (client_factory or get_razorpay_client)()
    except ValueError as cfg_err:
        return {"success": False, "message": str(cfg_err)}, 503

    subtotal, delivery_fee, tax_amount, total_amount, amount_paise = compute_cart_totals(cart)
    if amount_paise <= 0:
        return {"success": False, "message": "Order total must be greater than zero."}, 400

    cart_sig = compute_cart_signature(user_id, cart, delivery_address_text, delivery_locality, prescription_id)

    # Prevent duplicate active unpaid order for exact same cart click
    existing_pending = Order.query.filter_by(
        user_id=user_id,
        status="PAYMENT_PENDING",
        payment_status="PENDING",
        cart_signature=cart_sig
    ).order_by(Order.created_at.desc()).first()

    if existing_pending and existing_pending.payment and existing_pending.payment.razorpay_order_id:
        if round(existing_pending.total_amount, 2) == total_amount and existing_pending.inventory_reserved:
            return {
                "success": True,
                "idempotent": True,
                "order_id": existing_pending.id,
                "order_number": existing_pending.order_number,
                "razorpay_order_id": existing_pending.payment.razorpay_order_id,
                "amount": amount_paise,
                "amount_inr": total_amount,
                "currency": "INR",
                "key_id": key_id,
                "receipt": existing_pending.order_number,
                "prefill": {
                    "name": recipient_name,
                    "email": user.email or "",
                    "contact": recipient_phone
                }
            }, 200

    try:
        # Validate & reserve inventory atomically
        items_by_pharmacy = {}
        for item in cart.items:
            inv = PharmacyInventory.query.filter_by(
                pharmacy_id=item.pharmacy_id, product_id=item.product_id
            ).with_for_update().first()

            if not inv or inv.available_stock < item.quantity:
                db.session.rollback()
                return {
                    "success": False,
                    "message": f"Item '{item.product.name}' is out of stock at {item.pharmacy.name}. Please adjust your cart."
                }, 409

            inv.reserved_quantity += item.quantity
            items_by_pharmacy.setdefault(item.pharmacy_id, []).append((item, inv))

        rand_code = random.randint(100000, 999999)
        order_number = f"MN-ORD-2026-{rand_code}"

        new_order = Order(
            order_number=order_number,
            user_id=user_id,
            customer_name=recipient_name,
            customer_phone=recipient_phone,
            customer_email=user.email,
            delivery_address_text=delivery_address_text,
            delivery_locality=delivery_locality,
            delivery_city="Siliguri",
            delivery_pincode=delivery_pincode,
            requires_prescription=requires_rx,
            prescription_id=prescription_record.id if prescription_record else None,
            prescription_verified=(prescription_record.status == "APPROVED") if prescription_record else True,
            status="PAYMENT_PENDING",
            subtotal=subtotal,
            delivery_fee=delivery_fee,
            tax_amount=tax_amount,
            total_amount=total_amount,
            payment_status="PENDING",
            payment_method="RAZORPAY",
            inventory_reserved=True,
            cart_signature=cart_sig,
            estimated_delivery_time="Within 35-45 minutes",
            created_at=get_utc_now()
        )
        db.session.add(new_order)
        db.session.flush()

        for p_id, item_list in items_by_pharmacy.items():
            for cart_item, _ in item_list:
                oi = OrderItem(
                    order_id=new_order.id,
                    product_id=cart_item.product_id,
                    pharmacy_id=p_id,
                    product_name=cart_item.product.name,
                    generic_name=cart_item.product.generic_name,
                    quantity=cart_item.quantity,
                    unit_price=cart_item.unit_price,
                    total_price=cart_item.total_price,
                    is_prescription_required=cart_item.product.is_prescription_required
                )
                db.session.add(oi)

        # Create Razorpay Order on Razorpay API
        rzp_order = rzp_client.order.create({
            "amount": amount_paise,
            "currency": "INR",
            "receipt": order_number,
            "payment_capture": 1,
            "notes": {
                "order_number": order_number,
                "user_id": str(user_id),
                "locality": delivery_locality
            }
        })
        rzp_order_id = rzp_order.get("id")
        if not rzp_order_id:
            db.session.rollback()
            return {"success": False, "message": "Failed to generate Razorpay order ID."}, 502

        payment = Payment(
            order_id=new_order.id,
            transaction_ref=rzp_order_id,
            gateway="RAZORPAY",
            razorpay_order_id=rzp_order_id,
            receipt=order_number,
            amount=total_amount,
            currency="INR",
            status="PENDING",
            idempotency_key=f"RZP-{rzp_order_id}"
        )
        db.session.add(payment)
        db.session.flush()

        pe = PaymentEvent(
            payment_id=payment.id,
            event_type="order.created",
            payload_json=json.dumps({"razorpay_order_id": rzp_order_id, "amount_paise": amount_paise, "currency": "INR"}),
            signature=f"CREATE-{rzp_order_id}",
            is_processed=True,
            created_at=get_utc_now()
        )
        db.session.add(pe)

        ev = OrderEvent(
            order_id=new_order.id,
            from_status=None,
            to_status="PAYMENT_PENDING",
            triggered_by_id=user_id,
            event_type="PAYMENT_INITIATED",
            message=f"Razorpay Test order {rzp_order_id} created for ₹{total_amount:.2f}. Inventory held awaiting payment verification.",
            created_at=get_utc_now()
        )
        db.session.add(ev)
        db.session.commit()

        return {
            "success": True,
            "order_id": new_order.id,
            "order_number": new_order.order_number,
            "razorpay_order_id": rzp_order_id,
            "amount": amount_paise,
            "amount_inr": total_amount,
            "currency": "INR",
            "key_id": key_id,
            "receipt": order_number,
            "prefill": {
                "name": recipient_name,
                "email": user.email or "",
                "contact": recipient_phone
            }
        }, 201

    except Exception as e:
        db.session.rollback()
        logger.exception("Error creating Razorpay order: %s", e)
        return {"success": False, "message": f"Unable to initiate Razorpay payment: {str(e)}"}, 500


def finalize_verified_order(payment: Payment, razorpay_payment_id: str, razorpay_signature: str = None, event_payload: dict = None, triggered_by_id: int = None) -> tuple[bool, str]:
    """
    Finalizes an order strictly AFTER cryptographic verification & capture confirmation:
    - Ensures stock reservation is active
    - Marks Payment & Order SUCCESSFUL
    - Creates FulfilmentGroups & DeliveryAssignment
    - Clears user's cart
    - Logs OrderEvent, PaymentEvent & Notification
    """
    order = payment.order
    if not order:
        return False, "Order missing for payment record."

    # Ensure stock reservation is in place (re-reserve if previously released on earlier failed attempt)
    if not order.inventory_reserved:
        for oi in order.items:
            inv = PharmacyInventory.query.filter_by(
                pharmacy_id=oi.pharmacy_id, product_id=oi.product_id
            ).with_for_update().first()
            if not inv or inv.available_stock < oi.quantity:
                return False, f"Insufficient stock remaining for '{oi.product_name}' during payment confirmation."
            inv.reserved_quantity += oi.quantity
        order.inventory_reserved = True

    old_status = order.status
    target_order_status = "PENDING_VERIFICATION" if (order.requires_prescription and not order.prescription_verified) else "PLACED"

    payment.razorpay_payment_id = razorpay_payment_id
    if razorpay_signature:
        payment.razorpay_signature = razorpay_signature
    payment.transaction_ref = razorpay_payment_id
    payment.status = "SUCCESSFUL"
    payment.failure_reason = None

    order.payment_status = "SUCCESSFUL"
    order.payment_method = "RAZORPAY"
    order.status = target_order_status

    # Create FulfilmentGroups & link OrderItems if not yet created
    if not order.fulfilment_groups:
        items_by_pharmacy = {}
        for oi in order.items:
            items_by_pharmacy.setdefault(oi.pharmacy_id, []).append(oi)

        first_pharmacy = None
        for p_id, oi_list in items_by_pharmacy.items():
            pharmacy = db.session.get(Pharmacy, p_id)
            if not first_pharmacy:
                first_pharmacy = pharmacy
            fg = FulfilmentGroup(
                order_id=order.id,
                pharmacy_id=p_id,
                status="PENDING",
                accepted_at=None
            )
            db.session.add(fg)
            db.session.flush()
            for oi in oi_list:
                oi.fulfilment_group_id = fg.id

        # Create Delivery Assignment
        if not order.delivery_assignment:
            pickup_addr = first_pharmacy.address if first_pharmacy else "Sevoke Road, Siliguri"
            rider = User.query.filter_by(role="delivery_operator").first()
            da = DeliveryAssignment(
                order_id=order.id,
                operator_id=rider.id if rider else None,
                rider_name=rider.name if rider else "Siliguri Express Partner",
                rider_phone=rider.phone if rider else "+91 98320 54321",
                status="ASSIGNED",
                pickup_address=pickup_addr,
                delivery_address=order.delivery_address_text,
                delivery_instructions="Call recipient upon arrival",
                current_lat=first_pharmacy.latitude if first_pharmacy else 26.7360,
                current_lng=first_pharmacy.longitude if first_pharmacy else 88.4325,
                assigned_at=get_utc_now()
            )
            db.session.add(da)

    # Clear user's cart
    cart = Cart.query.filter_by(user_id=order.user_id).first()
    if cart:
        CartItem.query.filter_by(cart_id=cart.id).delete()

    # Record OrderEvent & Notification
    ev = OrderEvent(
        order_id=order.id,
        from_status=old_status,
        to_status=target_order_status,
        triggered_by_id=triggered_by_id or order.user_id,
        event_type="ORDER_CONFIRMED",
        message=f"Razorpay payment {razorpay_payment_id} verified & captured (₹{order.total_amount:.2f}). Order confirmed.",
        created_at=get_utc_now()
    )
    db.session.add(ev)

    notif = Notification(
        user_id=order.user_id,
        title="Payment Verified & Order Placed",
        message=f"Payment of ₹{order.total_amount:.2f} received for Order {order.order_number}.",
        category="order",
        link_url=f"/order/{order.order_number}"
    )
    db.session.add(notif)

    return True, "Payment verified and order confirmed."


def verify_razorpay_payment(user_id: int, data: dict, client_factory=None) -> tuple[dict, int]:
    """
    Cryptographically verifies Razorpay Checkout callback signature, validates captured status,
    amount, and currency via Razorpay API, and atomically confirms the order.
    """
    rzp_payment_id = (data.get("razorpay_payment_id") or "").strip()
    rzp_order_id = (data.get("razorpay_order_id") or "").strip()
    rzp_signature = (data.get("razorpay_signature") or "").strip()

    if not rzp_payment_id or not rzp_order_id or not rzp_signature:
        return {"success": False, "message": "Missing Razorpay payment verification parameters."}, 400

    payment = Payment.query.filter_by(razorpay_order_id=rzp_order_id).first()
    if not payment or not payment.order:
        return {"success": False, "message": "Matching payment order not found."}, 404

    if payment.order.user_id != user_id:
        return {"success": False, "message": "Unauthorized access to this payment order."}, 403

    # Idempotent check
    if payment.status == "SUCCESSFUL" and payment.razorpay_payment_id == rzp_payment_id:
        return {
            "success": True,
            "idempotent": True,
            "message": "Payment already verified.",
            "order_number": payment.order.order_number,
            "order_id": payment.order.id,
            "redirect_url": f"/order/{payment.order.order_number}"
        }, 200

    # Prevent reusing same razorpay_payment_id on a different order
    dup_pay = Payment.query.filter(
        Payment.razorpay_payment_id == rzp_payment_id,
        Payment.id != payment.id
    ).first()
    if dup_pay:
        return {"success": False, "message": "Duplicate Razorpay payment ID detected."}, 409

    try:
        rzp_client = (client_factory or get_razorpay_client)()
    except ValueError as cfg_err:
        return {"success": False, "message": str(cfg_err)}, 503

    # 1. Verify HMAC Signature using Official Razorpay SDK
    try:
        rzp_client.utility.verify_payment_signature({
            "razorpay_order_id": rzp_order_id,
            "razorpay_payment_id": rzp_payment_id,
            "razorpay_signature": rzp_signature
        })
    except Exception as sig_err:
        pe = PaymentEvent(
            payment_id=payment.id,
            event_type="payment.signature_invalid",
            payload_json=json.dumps({"razorpay_payment_id": rzp_payment_id, "error": str(sig_err)}),
            signature=f"INVALID-{rzp_payment_id}-{get_utc_now().timestamp()}",
            is_processed=True,
            created_at=get_utc_now()
        )
        db.session.add(pe)
        db.session.commit()
        return {"success": False, "message": "Invalid payment signature verification."}, 400

    # 2. Fetch Payment Entity from Razorpay API & Validate Status, Amount, Currency, Order ID
    try:
        rzp_pay_entity = rzp_client.payment.fetch(rzp_payment_id)
    except Exception as fetch_err:
        return {"success": False, "message": f"Unable to verify payment status with Razorpay: {str(fetch_err)}"}, 502

    pay_status = (rzp_pay_entity.get("status") or "").lower()
    pay_currency = (rzp_pay_entity.get("currency") or "").upper()
    pay_amount_paise = int(rzp_pay_entity.get("amount") or 0)
    expected_paise = int(round(payment.order.total_amount * 100))
    pay_order_ref = rzp_pay_entity.get("order_id")

    if pay_order_ref and pay_order_ref != rzp_order_id:
        return {"success": False, "message": "Payment order ID mismatch."}, 400

    if pay_currency != "INR":
        return {"success": False, "message": f"Invalid payment currency '{pay_currency}'. Expected INR."}, 400

    if pay_amount_paise != expected_paise:
        return {"success": False, "message": f"Payment amount mismatch (expected {expected_paise} paise, got {pay_amount_paise} paise)."}, 400

    if pay_status != "captured":
        return {"success": False, "message": f"Payment is not captured yet (current status: {pay_status})."}, 400

    # 3. Record verification event & confirm order atomically
    verify_sig_key = f"VERIFY-{rzp_payment_id}"
    if not PaymentEvent.query.filter_by(signature=verify_sig_key).first():
        pe = PaymentEvent(
            payment_id=payment.id,
            event_type="payment.verified",
            payload_json=json.dumps({
                "razorpay_order_id": rzp_order_id,
                "razorpay_payment_id": rzp_payment_id,
                "amount": pay_amount_paise,
                "currency": pay_currency,
                "status": pay_status
            }),
            signature=verify_sig_key,
            is_processed=True,
            created_at=get_utc_now()
        )
        db.session.add(pe)

    ok, msg = finalize_verified_order(
        payment=payment,
        razorpay_payment_id=rzp_payment_id,
        razorpay_signature=rzp_signature,
        event_payload=rzp_pay_entity,
        triggered_by_id=user_id
    )
    if not ok:
        db.session.rollback()
        return {"success": False, "message": msg}, 409

    log_audit_event(
        action="RAZORPAY_PAYMENT_VERIFIED",
        target_type="Order",
        target_id=payment.order.order_number,
        details=f"Verified Razorpay payment {rzp_payment_id} for {payment.order.order_number}",
        user_id=user_id
    )
    db.session.commit()

    try:
        from services.notification_service import dispatch_notification_event
        ord_obj = payment.order
        dispatch_notification_event(
            event_type="PAYMENT_SUCCESS",
            user_id=ord_obj.user_id,
            event_key=f"PAYMENT_SUCCESS:{payment.id}",
            variables={"ref": ord_obj.order_number, "amount": f"{ord_obj.total_amount:.2f}"},
            entity_type="Payment",
            entity_id=str(payment.id),
            link_url=f"/order/{ord_obj.order_number}",
            recipient_phone=ord_obj.customer_phone,
            create_in_app=False,
        )
        dispatch_notification_event(
            event_type="ORDER_PLACED",
            user_id=ord_obj.user_id,
            event_key=f"ORDER_PLACED:{ord_obj.order_number}",
            variables={"order_number": ord_obj.order_number, "amount": f"{ord_obj.total_amount:.2f}"},
            entity_type="Order",
            entity_id=ord_obj.order_number,
            link_url=f"/order/{ord_obj.order_number}",
            recipient_phone=ord_obj.customer_phone,
            create_in_app=False,
        )
    except Exception:
        pass

    return {
        "success": True,
        "message": "Payment verified and order placed successfully!",
        "order_number": payment.order.order_number,
        "order_id": payment.order.id,
        "payment_id": rzp_payment_id,
        "redirect_url": f"/order/{payment.order.order_number}"
    }, 200


def handle_razorpay_failure_or_cancel(user_id: int, data: dict) -> tuple[dict, int]:
    """
    Handles frontend payment failure or checkout cancellation:
    - Never marks order paid
    - Keeps user's cart available for retry
    - Releases reserved inventory idempotently
    """
    rzp_order_id = (data.get("razorpay_order_id") or "").strip()
    rzp_payment_id = (data.get("razorpay_payment_id") or "").strip() or None
    reason = (data.get("reason") or "Payment cancelled or failed during checkout.").strip()
    is_cancelled = bool(data.get("cancelled", False))

    if not rzp_order_id:
        return {"success": False, "message": "Razorpay order ID is required."}, 400

    payment = Payment.query.filter_by(razorpay_order_id=rzp_order_id).first()
    if not payment or not payment.order:
        return {"success": False, "message": "Order not found."}, 404

    if payment.order.user_id != user_id:
        return {"success": False, "message": "Unauthorized access to this payment order."}, 403

    if payment.status == "SUCCESSFUL":
        return {"success": False, "message": "Cannot mark an already verified payment as failed."}, 400

    order = payment.order
    release_order_inventory(order)

    payment.status = "FAILED"
    if rzp_payment_id:
        payment.razorpay_payment_id = rzp_payment_id
    payment.failure_reason = reason

    order.payment_status = "FAILED"
    order.status = "PAYMENT_FAILED"

    pe = PaymentEvent(
        payment_id=payment.id,
        event_type="payment.cancelled" if is_cancelled else "payment.failed",
        payload_json=json.dumps({"reason": reason, "razorpay_payment_id": rzp_payment_id}),
        signature=f"FAIL-{rzp_order_id}-{int(get_utc_now().timestamp())}",
        is_processed=True,
        created_at=get_utc_now()
    )
    db.session.add(pe)

    ev = OrderEvent(
        order_id=order.id,
        from_status="PAYMENT_PENDING",
        to_status="PAYMENT_FAILED",
        triggered_by_id=user_id,
        event_type="PAYMENT_FAILED",
        message=f"{reason} Reserved inventory released; cart kept intact for retry.",
        created_at=get_utc_now()
    )
    db.session.add(ev)
    db.session.commit()

    try:
        from services.notification_service import dispatch_notification_event
        dispatch_notification_event(
            event_type="PAYMENT_FAILED",
            user_id=order.user_id,
            event_key=f"PAYMENT_FAILED:{payment.id}:{int(get_utc_now().timestamp())}",
            variables={"ref": order.order_number, "amount": f"{order.total_amount:.2f}"},
            entity_type="Payment",
            entity_id=str(payment.id),
            link_url="/checkout",
            recipient_phone=order.customer_phone,
        )
    except Exception:
        pass

    return {
        "success": True,
        "message": reason,
        "can_retry": True,
        "order_number": order.order_number
    }, 200


def process_razorpay_webhook(raw_body: str, signature: str, event_id_header: str = None, client_factory=None) -> tuple[dict, int]:
    """
    Verifies Razorpay webhook HMAC-SHA256 signature against raw body and processes
    payment.captured, payment.failed, and order.paid events idempotently.
    """
    _, _, webhook_secret = get_razorpay_credentials()
    if not webhook_secret:
        return {"success": False, "message": "RAZORPAY_WEBHOOK_SECRET is not configured."}, 503

    if not signature:
        return {"success": False, "message": "Missing X-Razorpay-Signature header."}, 400

    try:
        rzp_client = (client_factory or get_razorpay_client)()
        rzp_client.utility.verify_webhook_signature(raw_body, signature, webhook_secret)
    except Exception as sig_err:
        logger.warning("Invalid Razorpay webhook signature: %s", sig_err)
        return {"success": False, "message": "Invalid webhook signature."}, 400

    try:
        payload = json.loads(raw_body)
    except Exception:
        return {"success": False, "message": "Invalid JSON webhook payload."}, 400

    event_type = payload.get("event") or ""
    pay_entity = (payload.get("payload") or {}).get("payment", {}).get("entity", {})
    ord_entity = (payload.get("payload") or {}).get("order", {}).get("entity", {})

    rzp_payment_id = pay_entity.get("id")
    rzp_order_id = pay_entity.get("order_id") or ord_entity.get("id")

    if not rzp_order_id and not rzp_payment_id:
        return {"success": False, "message": "Webhook payload missing order_id or payment_id."}, 400

    # Deterministic idempotency key
    idemp_key = event_id_header or f"RZPWH:{event_type}:{rzp_payment_id or rzp_order_id}"
    existing_ev = PaymentEvent.query.filter_by(signature=idemp_key, is_processed=True).first()
    if existing_ev:
        return {
            "success": True,
            "idempotent": True,
            "message": "Duplicate Razorpay webhook event ignored."
        }, 200

    payment = None
    if rzp_order_id:
        payment = Payment.query.filter_by(razorpay_order_id=rzp_order_id).first()
    if not payment and rzp_payment_id:
        payment = Payment.query.filter_by(razorpay_payment_id=rzp_payment_id).first()

    if not payment or not payment.order:
        return {"success": False, "message": "Matching order/payment not found for webhook."}, 404

    order = payment.order

    if event_type in ("payment.captured", "order.paid"):
        # Validate currency & amount if payment entity present
        if pay_entity:
            wh_currency = (pay_entity.get("currency") or "").upper()
            wh_amount = int(pay_entity.get("amount") or 0)
            expected_paise = int(round(order.total_amount * 100))
            if wh_currency != "INR" or wh_amount != expected_paise:
                return {"success": False, "message": "Webhook amount or currency mismatch."}, 400

        pe = PaymentEvent(
            payment_id=payment.id,
            event_type=event_type,
            payload_json=raw_body,
            signature=idemp_key,
            is_processed=True,
            created_at=get_utc_now()
        )
        db.session.add(pe)

        if payment.status != "SUCCESSFUL":
            ok, msg = finalize_verified_order(
                payment=payment,
                razorpay_payment_id=rzp_payment_id or payment.razorpay_payment_id or f"wh_{rzp_order_id}",
                event_payload=payload,
                triggered_by_id=order.user_id
            )
            if not ok:
                db.session.rollback()
                return {"success": False, "message": msg}, 409

        db.session.commit()
        try:
            from services.notification_service import dispatch_notification_event
            dispatch_notification_event(
                event_type="PAYMENT_SUCCESS",
                user_id=order.user_id,
                event_key=f"PAYMENT_SUCCESS:{payment.id}",
                variables={"ref": order.order_number, "amount": f"{order.total_amount:.2f}"},
                entity_type="Payment",
                entity_id=str(payment.id),
                link_url=f"/order/{order.order_number}",
                recipient_phone=order.customer_phone,
                create_in_app=False,
            )
            dispatch_notification_event(
                event_type="ORDER_PLACED",
                user_id=order.user_id,
                event_key=f"ORDER_PLACED:{order.order_number}",
                variables={"order_number": order.order_number, "amount": f"{order.total_amount:.2f}"},
                entity_type="Order",
                entity_id=order.order_number,
                link_url=f"/order/{order.order_number}",
                recipient_phone=order.customer_phone,
                create_in_app=False,
            )
        except Exception:
            pass
        return {"success": True, "event": event_type, "status": payment.status}, 200

    elif event_type == "payment.failed":
        pe = PaymentEvent(
            payment_id=payment.id,
            event_type=event_type,
            payload_json=raw_body,
            signature=idemp_key,
            is_processed=True,
            created_at=get_utc_now()
        )
        db.session.add(pe)

        if payment.status != "SUCCESSFUL":
            release_order_inventory(order)
            payment.status = "FAILED"
            if rzp_payment_id:
                payment.razorpay_payment_id = rzp_payment_id
            payment.failure_reason = pay_entity.get("error_description") or "Payment failed (webhook)."
            order.payment_status = "FAILED"
            order.status = "PAYMENT_FAILED"

        db.session.commit()
        try:
            from services.notification_service import dispatch_notification_event
            dispatch_notification_event(
                event_type="PAYMENT_FAILED",
                user_id=order.user_id,
                event_key=f"PAYMENT_FAILED:{payment.id}:{idemp_key}",
                variables={"ref": order.order_number, "amount": f"{order.total_amount:.2f}"},
                entity_type="Payment",
                entity_id=str(payment.id),
                link_url="/checkout",
                recipient_phone=order.customer_phone,
            )
        except Exception:
            pass
        return {"success": True, "event": event_type, "status": payment.status}, 200

    # Ignore unhandled Razorpay events gracefully while logging idempotently
    pe = PaymentEvent(
        payment_id=payment.id,
        event_type=event_type or "unknown",
        payload_json=raw_body,
        signature=idemp_key,
        is_processed=True,
        created_at=get_utc_now()
    )
    db.session.add(pe)
    db.session.commit()
    return {"success": True, "event": event_type, "ignored": True}, 200
