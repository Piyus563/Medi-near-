"""
MediNear AI 4.0 — Super App Upgrade Automated Test Suite (tests/test_v4_features.py)
Tests:
1. Universal Healthcare Search across Medicines, Doctors, Diagnostic Labs, Hospitals
2. Healthcare Provider (Doctor) Console Access & Clinical Appointment Workflow
3. Customer Grievance & Support Ticket Lifecycle (Submit, Track, Admin Resolution)
4. Payment Webhook Idempotency & Server-Side Refund Tracking
5. Customer Favorites & Bookmark Management API
6. AI Assistant 4.0 Multi-Intent & Multilingual Support (Hindi, Hinglish, Siliguri Localities, Emergency 108/112)
"""

import json
import pytest
from app import app, db
from models import (
    User, Doctor, Hospital, Pharmacy, Product, PharmacyInventory,
    Order, Payment, PaymentEvent, Complaint, Favorite, seed_database
)

@pytest.fixture
def test_app():
    """Configures application with an isolated temporary SQLite database."""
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
def client(test_app):
    return test_app.test_client()

@pytest.fixture
def auth_customer(client, test_app):
    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()
    with client.session_transaction() as sess:
        sess["user_id"] = patient.id
        sess["user_role"] = "patient"
        sess["user_name"] = patient.name
    return patient

@pytest.fixture
def auth_provider(client, test_app):
    with test_app.app_context():
        provider = User.query.filter_by(role="healthcare_provider").first()
    with client.session_transaction() as sess:
        sess["user_id"] = provider.id
        sess["user_role"] = "healthcare_provider"
        sess["user_name"] = provider.name
    return provider

@pytest.fixture
def auth_admin(client, test_app):
    with test_app.app_context():
        admin = User.query.filter_by(role="admin").first()
    with client.session_transaction() as sess:
        sess["user_id"] = admin.id
        sess["user_role"] = "admin"
        sess["user_name"] = admin.name
    return admin

# -----------------------------------------------------------------------------
# 1. Universal Search API Tests
# -----------------------------------------------------------------------------
def test_universal_search(client, test_app):
    """Verifies universal search returns categorized matches across healthcare domains."""
    res = client.get("/api/search/universal?q=paracetamol")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert len(data["medicines"]) >= 1
    assert any("Paracetamol" in (m["name"] + m.get("generic_name", "")) for m in data["medicines"])

    # Doctor search
    res_doc = client.get("/api/search/universal?q=dentist")
    assert res_doc.status_code == 200
    data_doc = res_doc.get_json()
    assert len(data_doc["doctors"]) >= 1
    assert "Dentist" in data_doc["doctors"][0]["specialty"]

    # Lab test search
    res_lab = client.get("/api/search/universal?q=blood")
    assert res_lab.status_code == 200
    data_lab = res_lab.get_json()
    assert len(data_lab["lab_tests"]) >= 1

# -----------------------------------------------------------------------------
# 2. Healthcare Provider (Doctor) Console & RBAC Tests
# -----------------------------------------------------------------------------
def test_provider_console_rbac(client, test_app, auth_customer, auth_provider):
    """Ensures customer is blocked from provider dashboard while doctor has full access."""
    # Authenticated as customer -> forbidden/redirect
    with client.session_transaction() as sess:
        sess["user_role"] = "patient"
    res_patient = client.get("/provider-dashboard")
    assert res_patient.status_code == 302 # Redirected to customer dashboard

    # Authenticated as provider -> 200 OK
    with client.session_transaction() as sess:
        sess["user_role"] = "healthcare_provider"
    res_provider = client.get("/provider-dashboard")
    assert res_provider.status_code == 200
    assert b"Doctor Console" in res_provider.data

def test_provider_appointment_and_profile_actions(client, test_app, auth_provider):
    """Doctor can update clinical appointment status and consultation fee."""
    # Update appointment status
    res = client.post("/api/provider/appointments/1/status", json={
        "status": "Confirmed",
        "note": "Verified OPD visit at Siliguri clinic"
    })
    assert res.status_code == 200
    assert res.get_json()["success"] is True

    # Update profile settings
    res_profile = client.post("/api/provider/profile/update", json={
        "consultation_fee": 650.0,
        "is_available": True,
        "next_available_slot": "Tomorrow, 11:00 AM"
    })
    assert res_profile.status_code == 200
    assert res_profile.get_json()["doctor"]["consultation_fee"] == 650.0

# -----------------------------------------------------------------------------
# 3. Customer Grievance & Support Ticket Workflow Tests
# -----------------------------------------------------------------------------
def test_complaints_grievance_lifecycle(client, test_app, auth_customer, auth_admin):
    """Tests patient ticket creation, status check, and admin resolution."""
    # 1. Customer submits complaint
    with client.session_transaction() as sess:
        sess["user_role"] = "patient"
    submit_res = client.post("/api/complaints/submit", json={
        "category": "Medicine Order",
        "subject": "Delivery delayed on Sevoke Road",
        "description": "Medicine order took longer than estimated 45 minutes."
    })
    assert submit_res.status_code in [200, 201]
    sub_data = submit_res.get_json()
    assert sub_data["success"] is True
    ticket_num = sub_data["ticket_number"]

    # 2. Customer checks their tickets
    my_tickets = client.get("/api/complaints/my-tickets")
    assert my_tickets.status_code == 200
    assert any(t["ticket_number"] == ticket_num for t in my_tickets.get_json()["complaints"])

    # 3. Admin resolves complaint
    with client.session_transaction() as sess:
        sess["user_role"] = "admin"
    resolve_res = client.post(f"/api/admin/complaints/{ticket_num}/resolve", json={
        "resolution_notes": "Courier partner dispatched expedited rider. Apology voucher issued."
    })
    assert resolve_res.status_code == 200
    assert resolve_res.get_json()["success"] is True

# -----------------------------------------------------------------------------
# 4. Payment Webhook Idempotency & Refund Tests
# -----------------------------------------------------------------------------
def test_payment_webhook_idempotency_and_refund(client, test_app, auth_admin):
    """Verifies duplicate webhook idempotency and payment refund workflow."""
    with test_app.app_context():
        ord_obj = Order.query.first()
        ord_num = ord_obj.order_number if ord_obj else "MN-ORD-2026-1001"

    webhook_payload = {
        "order_number": ord_num,
        "gateway_payment_id": "pay_sim_siliguri_001",
        "status": "success",
        "amount": 250.0
    }
    res1 = client.post("/api/payments/webhook", json=webhook_payload)
    assert res1.status_code == 200
    data1 = res1.get_json()
    assert data1["success"] is True

    # 2. Replayed duplicate webhook with exact same gateway_payment_id
    res2 = client.post("/api/payments/webhook", json=webhook_payload)
    assert res2.status_code == 200
    data2 = res2.get_json()
    assert data2["success"] is True
    assert data2["message"] == "Duplicate payment event ignored (idempotent)."

    # 3. Admin initiates payment refund
    with test_app.app_context():
        pay = Payment.query.filter_by(order_id=1).first()
        pay_id = pay.id if pay else 1
    refund_res = client.post(f"/api/payments/{pay_id}/refund", json={
        "reason": "Customer cancellation and return"
    })
    assert refund_res.status_code == 200
    assert refund_res.get_json()["success"] is True

# -----------------------------------------------------------------------------
# 5. Customer Favorites Management API Tests
# -----------------------------------------------------------------------------
def test_customer_favorites_workflow(client, test_app, auth_customer):
    """Customer can toggle and list favorite medicines and specialists."""
    # Add product to favorites
    res_add = client.post("/api/favorites/toggle", json={
        "item_type": "product",
        "item_id": 1
    })
    assert res_add.status_code == 200
    assert res_add.get_json()["favorited"] is True

    # Check favorites list
    res_list = client.get("/api/favorites/list")
    assert res_list.status_code == 200
    favs = res_list.get_json()["favorites"]
    assert any(f["item_type"] == "product" and f["item_id"] == 1 for f in favs)

    # Toggle off
    res_remove = client.post("/api/favorites/toggle", json={
        "item_type": "product",
        "item_id": 1
    })
    assert res_remove.status_code == 200
    assert res_remove.get_json()["favorited"] is False

# -----------------------------------------------------------------------------
# 6. AI Assistant 4.0 Multi-Intent & Emergency Tests
# -----------------------------------------------------------------------------
def test_ai_assistant_multi_intents(client, test_app):
    """Tests the unified AI assistant for hinglish, localities, stock check, order tracking and red flags."""
    # 1. Hinglish query: "Fever ke liye doctor chahiye"
    res1 = client.post("/api/ai-chat", json={"message": "Fever ke liye doctor chahiye"})
    assert res1.status_code == 200
    d1 = res1.get_json()
    assert d1["intent"] == "DOCTOR_APPOINTMENT"
    assert len(d1["recommended_doctors"]) >= 1

    # 2. Locality specific query: "Find a dermatologist near Matigara"
    res2 = client.post("/api/ai-chat", json={"message": "Find a dermatologist near Matigara"})
    assert res2.status_code == 200
    d2 = res2.get_json()
    assert d2["locality"] == "Matigara"

    # 3. Stock availability: "Show pharmacies with this medicine in stock"
    res3 = client.post("/api/ai-chat", json={"message": "Show pharmacies with Paracetamol in stock"})
    assert res3.status_code == 200
    d3 = res3.get_json()
    assert d3["intent"] == "PHARMACY_STOCK"

    # 4. Lab test: "Book a blood test near me"
    res4 = client.post("/api/ai-chat", json={"message": "Book a blood test near me"})
    assert res4.status_code == 200
    d4 = res4.get_json()
    assert d4["intent"] == "LAB_BOOKING"

    # 5. Order tracking: "Where is my order?"
    res5 = client.post("/api/ai-chat", json={"message": "Where is my order?"})
    assert res5.status_code == 200
    d5 = res5.get_json()
    assert d5["intent"] == "ORDER_TRACKING"

    # 6. Emergency red flag: Severe chest pain
    res_em = client.post("/api/ai-chat", json={"message": "Severe crushing chest pain and unconsciousness"})
    assert res_em.status_code == 200
    d_em = res_em.get_json()
    assert d_em["intent"] == "EMERGENCY"
    assert d_em["is_emergency"] is True
    assert "108" in d_em["response"]
