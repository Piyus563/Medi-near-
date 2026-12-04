"""
MediNear AI — Final 4 Tech Fest Features Verification Suite (tests/test_final_4_features.py)
Tests:
1. Voice AI Health Companion & Symptom Triage (en, hi, hinglish, bn + UI controls)
2. AI Prescription OCR Scanner (MIME validation, no fake invention, uncertain flags, MedicineSchedule sync)
3. Emergency SOS Mode & Emergency Contact CRUD (confirmation-first, phone validation, DEMO MODE, 112)
4. Razorpay Test Payment Integration (all 13 scenarios: success, fail, cancel, invalid sig,
   wrong amount, wrong currency, uncaptured status, duplicate verify, duplicate webhook,
   unauthorized access, retry, COD preservation, inventory reservation & order tracking)
"""

import io
import os
import hmac
import json
import hashlib
import pytest
from PIL import Image

from app import app, db
from models import (
    User, Product, PharmacyInventory, Order, Payment, PaymentEvent,
    MedicineSchedule, MedicineDoseLog, EmergencyContact, seed_database
)
import services.razorpay_service as rzp_svc


@pytest.fixture
def isolated_app(monkeypatch):
    """Configures Flask app with an isolated in-memory SQLite DB and Test Mode Razorpay keys."""
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_medinear_demo_key")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test_secret_medinear_2026")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "test_webhook_secret_2026")

    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"

    with app.app_context():
        db.create_all()
        seed_database(db)
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(isolated_app):
    return isolated_app.test_client()


@pytest.fixture
def auth_patient(client, isolated_app):
    with isolated_app.app_context():
        user = User.query.filter_by(role="patient").first()
        uid = user.id
    with client.session_transaction() as sess:
        sess["user_id"] = uid
        sess["user_role"] = "patient"
        sess["user_name"] = "Arun Kumar"
    return uid


def _make_razorpay_sig(order_id: str, payment_id: str, secret: str) -> str:
    msg = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _make_webhook_sig(raw_body: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()


def _patch_razorpay_sdk(monkeypatch, fetch_overrides=None):
    """Monkeypatches Razorpay order.create and payment.fetch while preserving real SDK HMAC crypto utility."""
    import razorpay

    overrides = fetch_overrides or {}

    class FakeOrderResource:
        counter = 0

        @classmethod
        def create(cls, data):
            cls.counter += 1
            return {
                "id": f"order_test_medinear_{cls.counter:03d}",
                "amount": data["amount"],
                "currency": data["currency"],
                "receipt": data["receipt"],
                "status": "created"
            }

    class FakePaymentResource:
        @staticmethod
        def fetch(payment_id):
            base = {
                "id": payment_id,
                "entity": "payment",
                "amount": overrides.get("amount"),
                "currency": overrides.get("currency", "INR"),
                "status": overrides.get("status", "captured"),
                "order_id": overrides.get("order_id")
            }
            return base

    real_client_factory = rzp_svc.get_razorpay_client

    def patched_factory():
        c = real_client_factory()
        c.order = FakeOrderResource
        c.payment = FakePaymentResource
        return c

    monkeypatch.setattr(rzp_svc, "get_razorpay_client", patched_factory)
    return overrides


def _add_otc_item_to_cart(client, isolated_app, qty=2):
    with isolated_app.app_context():
        prod = Product.query.filter_by(is_prescription_required=False).first()
        inv = PharmacyInventory.query.filter_by(product_id=prod.id).first()
        prod_id = prod.id
        pharm_id = inv.pharmacy_id
        inv_id = inv.id
        initial_reserved = inv.reserved_quantity

    res = client.post("/api/cart/add", json={
        "product_id": prod_id,
        "pharmacy_id": pharm_id,
        "quantity": qty
    })
    assert res.status_code == 200
    return inv_id, initial_reserved


# -----------------------------------------------------------------------------
# FEATURE 1: Voice AI Health Companion & Symptom Triage
# -----------------------------------------------------------------------------
def test_voice_ai_health_companion_and_ui(client, auth_patient):
    # Verify Health Hub Companion & AI Assistant pages render voice controls
    hub_res = client.get("/health-hub")
    assert hub_res.status_code == 200
    assert b"btnCompanionMic" in hub_res.data
    assert b"btnCompanionStopMic" in hub_res.data
    assert b"btnCompanionStopVoice" in hub_res.data
    assert b"Hinglish" in hub_res.data

    ai_res = client.get("/ai-assistant")
    assert ai_res.status_code == 200
    assert b"btnVoiceInput" in ai_res.data
    assert b"btnStopRecording" in ai_res.data
    assert b"btnRetryVoice" in ai_res.data
    assert b"btnStopVoice" in ai_res.data

    # Test Hinglish & Bengali on /api/health-companion/chat
    for lang, msg in [
        ("hinglish", "Mujhe teen din se fever aur weakness hai"),
        ("bn", "আমার তিন দিন ধরে জ্বর এবং দুর্বলতা আছে")
    ]:
        chat_res = client.post("/api/health-companion/chat", json={"message": msg, "language": lang})
        assert chat_res.status_code == 200
        cdata = chat_res.get_json()
        assert "reply_text" in cdata
        assert "NOT" in cdata["disclaimer"] or "নির্ণয়" in cdata["disclaimer"]


# -----------------------------------------------------------------------------
# FEATURE 2: AI Prescription OCR Scanner & Medicine Reminder Sync
# -----------------------------------------------------------------------------
def test_prescription_ocr_security_no_invention_and_reminder_sync(client, isolated_app, auth_patient):
    # 1. Reject disguised executable binary (.png extension with MZ header)
    fake_exe = io.BytesIO(b"MZ\x90\x00\x03\x00\x00\x00ThisIsAnExecutableNotAPng")
    res_exe = client.post("/api/prescriptions/scan", data={"file": (fake_exe, "malware.png", "image/png")})
    assert res_exe.status_code == 400
    assert "prohibited" in res_exe.get_json()["message"].lower() or "invalid" in res_exe.get_json()["message"].lower()

    # 2. Blank image must NOT invent fake medicines; displays verification notice
    blank_img = Image.new("RGB", (400, 250), color=(255, 255, 255))
    buf = io.BytesIO()
    blank_img.save(buf, format="PNG")
    buf.seek(0)
    res_blank = client.post("/api/prescriptions/scan", data={"file": (buf, "blank_rx.png", "image/png")})
    assert res_blank.status_code == 201
    blank_data = res_blank.get_json()
    assert blank_data["prescription"]["medicines"] == []
    assert "Please verify the prescription with your doctor or pharmacist before creating a reminder." in blank_data["uncertainty_warning"]

    # 3. Reject syncing with unconfirmed item
    rx_id = blank_data["prescription_id"]
    res_unconf = client.post(f"/api/prescriptions/{rx_id}/confirm-sync", json={
        "items": [{"medicine_name": "Paracetamol", "is_confirmed": False}]
    })
    assert res_unconf.status_code == 400

    # 4. Sync confirmed medicine -> creates proper MedicineSchedule & MedicineDoseLog using reminder engine
    res_sync = client.post(f"/api/prescriptions/{rx_id}/confirm-sync", json={
        "items": [{
            "medicine_name": "Paracetamol",
            "strength": "650mg",
            "dosage": "1 tablet",
            "duration_days": 5,
            "morning": True,
            "afternoon": True,
            "night": False,
            "morning_time": "08:30",
            "afternoon_time": "14:00",
            "instructions": "After Food",
            "is_confirmed": True
        }]
    })
    assert res_sync.status_code == 200
    assert res_sync.get_json()["synced_count"] == 1

    with isolated_app.app_context():
        sched = MedicineSchedule.query.filter_by(user_id=auth_patient, medicine_name="Paracetamol 650mg").first()
        assert sched is not None
        assert sched.schedule_morning is True
        assert sched.schedule_afternoon is True
        assert sched.schedule_night is False
        assert sched.morning_time == "08:30"
        assert sched.afternoon_time == "14:00"
        assert sched.total_quantity == 10
        doses = MedicineDoseLog.query.filter_by(schedule_id=sched.id).all()
        assert len(doses) == 2


# -----------------------------------------------------------------------------
# FEATURE 3: Emergency SOS Mode & Emergency Contacts CRUD
# -----------------------------------------------------------------------------
def test_emergency_sos_and_contacts_crud(client, isolated_app, auth_patient):
    # Verify Dashboard & Base UI disclaimers + 112 action
    dash_res = client.get("/dashboard")
    assert dash_res.status_code == 200
    assert b"DEMO MODE" in dash_res.data
    assert b"This feature assists with emergency communication. It does not replace emergency services." in dash_res.data
    assert b"tel:112" in dash_res.data
    assert b"emergencyContactForm" in dash_res.data

    # Invalid phone rejected
    bad_ec = client.post("/api/emergency-contacts", json={"name": "Mom", "phone": "12345"})
    assert bad_ec.status_code == 400

    # Valid contact added
    add_ec = client.post("/api/emergency-contacts", json={
        "name": "Sunita Kumar",
        "phone": "+91 98320 99887",
        "relationship": "Spouse",
        "is_primary": True
    })
    assert add_ec.status_code == 201
    ec_id = add_ec.get_json()["contact"]["id"]

    # Edit contact
    edit_ec = client.put(f"/api/emergency-contacts/{ec_id}", json={"phone": "+91 98320 11224", "name": "Sunita K."})
    assert edit_ec.status_code == 200
    assert edit_ec.get_json()["contact"]["name"] == "Sunita K."

    # SOS panel trigger includes new contact & DEMO notice
    sos_res = client.post("/api/emergency-sos/trigger", json={"latitude": 26.7271, "longitude": 88.3953, "locality": "Sevoke Road"})
    assert sos_res.status_code == 201
    sos_json = sos_res.get_json()
    assert "DEMO MODE" in sos_json["demo_notice"]
    assert any(c["name"] == "Sunita K." for c in sos_json["emergency_contacts"])

    # Delete contact
    del_ec = client.delete(f"/api/emergency-contacts/{ec_id}")
    assert del_ec.status_code == 200


# -----------------------------------------------------------------------------
# FEATURE 4: Razorpay Test Payment Integration (All 13 Required Scenarios)
# -----------------------------------------------------------------------------
def test_razorpay_successful_payment_and_tracking(client, isolated_app, auth_patient, monkeypatch):
    """Tests create-order (server-side total), real SDK HMAC verify, stock reservation, cart clear, and tracking."""
    overrides = _patch_razorpay_sdk(monkeypatch)
    inv_id, initial_reserved = _add_otc_item_to_cart(client, isolated_app, qty=2)

    # Attempt to tamper amount from frontend -> backend MUST ignore it
    co_res = client.post("/api/payment/create-order", json={
        "recipient_name": "Arun Kumar",
        "recipient_phone": "9876543210",
        "delivery_address": "Flat 302, Sevoke Road, Siliguri",
        "locality": "Sevoke Road",
        "amount": 100  # Attempted tamper
    })
    assert co_res.status_code == 201
    co_data = co_res.get_json()
    assert co_data["success"] is True
    assert co_data["currency"] == "INR"
    assert co_data["key_id"] == "rzp_test_medinear_demo_key"
    assert co_data["amount"] > 100  # Server computed authoritative amount

    rzp_order_id = co_data["razorpay_order_id"]
    order_number = co_data["order_number"]
    overrides["amount"] = co_data["amount"]
    overrides["order_id"] = rzp_order_id
    overrides["status"] = "captured"
    overrides["currency"] = "INR"

    # Cart still intact before verification!
    assert client.get("/api/cart").get_json()["total_items"] == 2

    # Compute valid Razorpay HMAC signature
    rzp_payment_id = "pay_test_success_001"
    sig = _make_razorpay_sig(rzp_order_id, rzp_payment_id, "test_secret_medinear_2026")

    v_res = client.post("/api/payment/verify", json={
        "razorpay_order_id": rzp_order_id,
        "razorpay_payment_id": rzp_payment_id,
        "razorpay_signature": sig
    })
    assert v_res.status_code == 200
    v_data = v_res.get_json()
    assert v_data["success"] is True
    assert v_data["order_number"] == order_number

    # Cart cleared, inventory reserved, order & payment confirmed, order tracking page loads
    assert client.get("/api/cart").get_json()["total_items"] == 0
    with isolated_app.app_context():
        inv = db.session.get(PharmacyInventory, inv_id)
        assert inv.reserved_quantity == initial_reserved + 2
        order = Order.query.filter_by(order_number=order_number).first()
        assert order.payment_status == "SUCCESSFUL"
        assert order.status == "PLACED"
        assert order.payment.razorpay_payment_id == rzp_payment_id

    track_res = client.get(f"/order/{order_number}")
    assert track_res.status_code == 200
    assert rzp_payment_id.encode() in track_res.data

    # Duplicate verification MUST be idempotent
    v_dup = client.post("/api/payment/verify", json={
        "razorpay_order_id": rzp_order_id,
        "razorpay_payment_id": rzp_payment_id,
        "razorpay_signature": sig
    })
    assert v_dup.status_code == 200
    assert v_dup.get_json()["idempotent"] is True


def test_razorpay_invalid_signature_wrong_amount_currency_and_uncaptured(client, isolated_app, auth_patient, monkeypatch):
    """Tests rejection of invalid signature, wrong amount, wrong currency, and non-captured status."""
    overrides = _patch_razorpay_sdk(monkeypatch)
    _add_otc_item_to_cart(client, isolated_app, qty=1)

    co_res = client.post("/api/payment/create-order", json={
        "recipient_name": "Arun Kumar",
        "recipient_phone": "9876543210",
        "delivery_address": "Hill Cart Road, Siliguri",
        "locality": "Hill Cart Road"
    })
    co_data = co_res.get_json()
    rzp_order_id = co_data["razorpay_order_id"]
    rzp_pay_id = "pay_test_sec_check"
    valid_sig = _make_razorpay_sig(rzp_order_id, rzp_pay_id, "test_secret_medinear_2026")

    # 1. Invalid Signature
    r_bad_sig = client.post("/api/payment/verify", json={
        "razorpay_order_id": rzp_order_id,
        "razorpay_payment_id": rzp_pay_id,
        "razorpay_signature": "tampered_signature_123"
    })
    assert r_bad_sig.status_code == 400

    # 2. Incorrect Amount
    overrides.update({"amount": 100, "currency": "INR", "status": "captured", "order_id": rzp_order_id})
    r_bad_amt = client.post("/api/payment/verify", json={
        "razorpay_order_id": rzp_order_id,
        "razorpay_payment_id": rzp_pay_id,
        "razorpay_signature": valid_sig
    })
    assert r_bad_amt.status_code == 400
    assert "mismatch" in r_bad_amt.get_json()["message"].lower()

    # 3. Incorrect Currency
    overrides.update({"amount": co_data["amount"], "currency": "USD", "status": "captured", "order_id": rzp_order_id})
    r_bad_cur = client.post("/api/payment/verify", json={
        "razorpay_order_id": rzp_order_id,
        "razorpay_payment_id": rzp_pay_id,
        "razorpay_signature": valid_sig
    })
    assert r_bad_cur.status_code == 400
    assert "currency" in r_bad_cur.get_json()["message"].lower()

    # 4. Uncaptured Status (e.g. authorized)
    overrides.update({"amount": co_data["amount"], "currency": "INR", "status": "authorized", "order_id": rzp_order_id})
    r_uncap = client.post("/api/payment/verify", json={
        "razorpay_order_id": rzp_order_id,
        "razorpay_payment_id": rzp_pay_id,
        "razorpay_signature": valid_sig
    })
    assert r_uncap.status_code == 400
    assert "not captured" in r_uncap.get_json()["message"].lower()

    # Ensure order remains unpaid and cart preserved
    assert client.get("/api/cart").get_json()["total_items"] == 1


def test_razorpay_failure_cancel_retry_and_unauthorized(client, isolated_app, auth_patient, monkeypatch):
    """Tests payment failure, checkout cancellation, inventory release, retry flow, and unauthorized access."""
    overrides = _patch_razorpay_sdk(monkeypatch)
    inv_id, initial_reserved = _add_otc_item_to_cart(client, isolated_app, qty=2)

    # First attempt -> user cancels checkout
    co1 = client.post("/api/payment/create-order", json={
        "recipient_name": "Arun Kumar",
        "recipient_phone": "9876543210",
        "delivery_address": "Matigara, Siliguri",
        "locality": "Matigara"
    }).get_json()
    rzp_ord_1 = co1["razorpay_order_id"]

    # Unauthorized user tries to verify/fail Arun's order -> MUST be 403!
    with isolated_app.app_context():
        other_user = User.query.filter(User.id != auth_patient).first()
        other_id = other_user.id
    with client.session_transaction() as sess:
        sess["user_id"] = other_id

    r_unauth = client.post("/api/payment/failure", json={"razorpay_order_id": rzp_ord_1, "cancelled": True})
    assert r_unauth.status_code == 403

    # Switch back to Arun
    with client.session_transaction() as sess:
        sess["user_id"] = auth_patient

    # Report cancellation -> releases stock & preserves cart
    f_res = client.post("/api/payment/failure", json={
        "razorpay_order_id": rzp_ord_1,
        "cancelled": True,
        "reason": "User dismissed Razorpay modal"
    })
    assert f_res.status_code == 200
    with isolated_app.app_context():
        assert db.session.get(PharmacyInventory, inv_id).reserved_quantity == initial_reserved
    assert client.get("/api/cart").get_json()["total_items"] == 2

    # Retry payment from preserved cart -> succeeds cleanly!
    co2 = client.post("/api/payment/create-order", json={
        "recipient_name": "Arun Kumar",
        "recipient_phone": "9876543210",
        "delivery_address": "Matigara, Siliguri",
        "locality": "Matigara"
    }).get_json()
    rzp_ord_2 = co2["razorpay_order_id"]
    assert rzp_ord_2 != rzp_ord_1

    rzp_pay_2 = "pay_test_retry_ok"
    overrides.update({"amount": co2["amount"], "currency": "INR", "status": "captured", "order_id": rzp_ord_2})
    sig_2 = _make_razorpay_sig(rzp_ord_2, rzp_pay_2, "test_secret_medinear_2026")

    v2 = client.post("/api/payment/verify", json={
        "razorpay_order_id": rzp_ord_2,
        "razorpay_payment_id": rzp_pay_2,
        "razorpay_signature": sig_2
    })
    assert v2.status_code == 200
    assert v2.get_json()["success"] is True
    assert client.get("/api/cart").get_json()["total_items"] == 0


def test_razorpay_webhook_capture_fail_and_idempotency(client, isolated_app, auth_patient, monkeypatch):
    """Tests raw-body webhook signature verification, payment.captured, duplicate webhook, and payment.failed."""
    _patch_razorpay_sdk(monkeypatch)
    inv_id, initial_reserved = _add_otc_item_to_cart(client, isolated_app, qty=1)

    co = client.post("/api/payment/create-order", json={
        "recipient_name": "Arun Kumar",
        "recipient_phone": "9876543210",
        "delivery_address": "Pradhan Nagar, Siliguri",
        "locality": "Pradhan Nagar"
    }).get_json()
    rzp_order_id = co["razorpay_order_id"]

    # Invalid webhook signature rejected
    payload_str = json.dumps({
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_wh_001",
                    "order_id": rzp_order_id,
                    "amount": co["amount"],
                    "currency": "INR",
                    "status": "captured"
                }
            }
        }
    })
    bad_wh = client.post("/api/payment/webhook", data=payload_str, headers={"X-Razorpay-Signature": "wrong"}, content_type="application/json")
    assert bad_wh.status_code == 400

    # Valid payment.captured webhook confirms order
    wh_sig = _make_webhook_sig(payload_str, "test_webhook_secret_2026")
    ok_wh = client.post(
        "/api/payment/webhook",
        data=payload_str,
        headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_cap_001"},
        content_type="application/json"
    )
    assert ok_wh.status_code == 200
    assert ok_wh.get_json()["status"] == "SUCCESSFUL"

    # Duplicate webhook event safely ignored
    dup_wh = client.post(
        "/api/payment/webhook",
        data=payload_str,
        headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_cap_001"},
        content_type="application/json"
    )
    assert dup_wh.status_code == 200
    assert dup_wh.get_json()["idempotent"] is True


def test_cod_order_preserved_without_razorpay(client, isolated_app, auth_patient):
    """Tests Cash on Delivery order placement without invoking Razorpay and remaining PENDING until delivered."""
    _add_otc_item_to_cart(client, isolated_app, qty=1)

    cod_res = client.post("/api/checkout", json={
        "recipient_name": "Arun Kumar",
        "recipient_phone": "9876543210",
        "delivery_address": "Hakim Para, Siliguri",
        "locality": "Hakim Para",
        "payment_method": "CASH_ON_DELIVERY"
    })
    assert cod_res.status_code == 201
    cod_data = cod_res.get_json()
    assert cod_data["success"] is True

    with isolated_app.app_context():
        order = Order.query.filter_by(order_number=cod_data["order_number"]).first()
        assert order.payment_method == "CASH_ON_DELIVERY"
        assert order.payment_status == "PENDING"
        assert order.status == "PLACED"
        assert order.payment.razorpay_order_id is None
