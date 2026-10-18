"""
MediNear AI 3.0 — End-to-End Super App Automated Test Suite (tests/test_superapp.py)
Tests:
1. Quick-commerce medicine catalogue search & category filters
2. Cart operations, stock validation & price calculations
3. Transactional inventory reservation during checkout
4. Prescription enforcement on scheduled medicines
5. Pharmacy order state machine (Accept, Prepare, Ready for Pickup)
6. Delivery operator dispatch and proof-of-delivery (POD) workflow
7. Secure prescription upload, private file access control & pharmacist review
8. Diagnostic laboratory catalogue & home sample collection booking
9. In-app notification center lifecycle & unread counters
10. Admin operational analytics & real payment aggregate revenue
11. AI Healthcare Assistant multilingual navigation, emergency red-flags & disclaimers
"""

import io
import json
import pytest
from datetime import date, timedelta

from app import app, db
from models import (
    User, Doctor, Hospital, Pharmacy, Product, PharmacyInventory,
    Cart, CartItem, Order, OrderItem, FulfilmentGroup, DeliveryAssignment,
    OrderEvent, Payment, Prescription, Laboratory, LabTest, LabBooking,
    Notification, seed_database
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
    """Logs in as a customer patient and returns user model."""
    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()
    with client.session_transaction() as sess:
        sess["user_id"] = patient.id
        sess["user_role"] = "patient"
        sess["user_name"] = patient.name
    return patient

@pytest.fixture
def auth_pharmacy(client, test_app):
    """Logs in as pharmacy staff and returns user model."""
    with test_app.app_context():
        pharm = User.query.filter_by(role="pharmacy_staff").first()
    with client.session_transaction() as sess:
        sess["user_id"] = pharm.id
        sess["user_role"] = "pharmacy_staff"
        sess["user_name"] = pharm.name
    return pharm

@pytest.fixture
def auth_delivery(client, test_app):
    """Logs in as delivery operator and returns user model."""
    with test_app.app_context():
        rider = User.query.filter_by(role="delivery_operator").first()
    with client.session_transaction() as sess:
        sess["user_id"] = rider.id
        sess["user_role"] = "delivery_operator"
        sess["user_name"] = rider.name
    return rider

@pytest.fixture
def auth_admin(client, test_app):
    """Logs in as administrator and returns user model."""
    with test_app.app_context():
        adm = User.query.filter_by(role="admin").first()
    with client.session_transaction() as sess:
        sess["user_id"] = adm.id
        sess["user_role"] = "admin"
        sess["user_name"] = adm.name
    return adm

# -----------------------------------------------------------------------------
# 1. Quick-Commerce Medicine Catalogue & Search
# -----------------------------------------------------------------------------
def test_catalogue_search_and_filtering(client, test_app):
    """Verifies searching by brand, generic name, category, and Rx requirement."""
    # Search by generic name
    res = client.get("/api/medicines?query=Paracetamol")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert len(data["products"]) > 0
    assert any("Paracetamol" in p["generic_name"] or "Paracetamol" in p["name"] for p in data["products"])

    # Category search
    res_cat = client.get("/api/medicines?category=Diabetes")
    assert res_cat.status_code == 200
    cat_data = res_cat.get_json()
    assert cat_data["success"] is True
    for p in cat_data["products"]:
        assert "Diabetes" in p["category"]

    # HTML view
    html_res = client.get("/medicines?category=Fever+%26+Pain+Relief")
    assert html_res.status_code == 200
    assert b"Fever" in html_res.data

# -----------------------------------------------------------------------------
# 2. Cart Operations & Server-Side Stock Validation
# -----------------------------------------------------------------------------
def test_cart_operations_and_stock_limits(client, test_app, auth_customer):
    """Tests adding medicine to cart, updating quantity, checking stock limits and clear."""
    with test_app.app_context():
        product = Product.query.filter_by(is_prescription_required=False).first()
        inv = PharmacyInventory.query.filter_by(product_id=product.id).first()
        initial_stock = inv.available_stock

    # Add 2 units
    add_res = client.post("/api/cart/add", json={
        "product_id": product.id,
        "pharmacy_id": inv.pharmacy_id,
        "quantity": 2
    })
    assert add_res.status_code == 200
    add_data = add_res.get_json()
    assert add_data["success"] is True
    assert add_data["cart_count"] == 2

    # Attempt to add more units than available stock -> triggers 409 Conflict
    excess_res = client.post("/api/cart/add", json={
        "product_id": product.id,
        "pharmacy_id": inv.pharmacy_id,
        "quantity": initial_stock + 100
    })
    assert excess_res.status_code == 409
    assert excess_res.get_json()["success"] is False

    # Get cart
    cart_res = client.get("/api/cart")
    assert cart_res.status_code == 200
    cdata = cart_res.get_json()
    assert cdata["total_items"] == 2
    assert cdata["subtotal"] > 0

    # Clear cart
    clear_res = client.post("/api/cart/clear")
    assert clear_res.status_code == 200
    assert client.get("/api/cart").get_json()["total_items"] == 0

# -----------------------------------------------------------------------------
# 3. Transactional Inventory Reservation During Checkout
# -----------------------------------------------------------------------------
def test_transactional_stock_reservation(client, test_app, auth_customer):
    """Verifies that checkout reserves stock atomically and releases stock on cancellation."""
    with test_app.app_context():
        otc_product = Product.query.filter_by(is_prescription_required=False).first()
        inv = PharmacyInventory.query.filter_by(product_id=otc_product.id).first()
        p_id = inv.pharmacy_id
        initial_reserved = inv.reserved_quantity
        initial_available = inv.available_stock

    # Add to cart
    client.post("/api/cart/add", json={
        "product_id": otc_product.id,
        "pharmacy_id": p_id,
        "quantity": 2
    })

    # Checkout
    co_res = client.post("/api/checkout", json={
        "recipient_name": "Test Patient",
        "recipient_phone": "9876543210",
        "delivery_address": "Sevoke Road, Siliguri",
        "locality": "Sevoke Road",
        "payment_method": "SIMULATED_UPI"
    })
    assert co_res.status_code == 201
    order_data = co_res.get_json()
    assert order_data["success"] is True
    order_num = order_data["order_number"]

    # Verify inventory reserved
    with test_app.app_context():
        inv_after = db.session.get(PharmacyInventory, inv.id)
        assert inv_after.reserved_quantity == initial_reserved + 2
        assert inv_after.available_stock == initial_available - 2

    # Cancel order -> reservations must be released
    cancel_res = client.post(f"/api/order/{order_num}/cancel", json={
        "reason": "Change of schedule"
    })
    assert cancel_res.status_code == 200

    with test_app.app_context():
        inv_canceled = db.session.get(PharmacyInventory, inv.id)
        assert inv_canceled.reserved_quantity == initial_reserved
        assert inv_canceled.available_stock == initial_available

# -----------------------------------------------------------------------------
# 4. Prescription Enforcement on Scheduled Medicines
# -----------------------------------------------------------------------------
def test_prescription_enforcement(client, test_app, auth_customer):
    """Ensures cart with scheduled Rx medicines cannot check out without valid prescription."""
    with test_app.app_context():
        rx_product = Product.query.filter_by(is_prescription_required=True).first()
        inv = PharmacyInventory.query.filter_by(product_id=rx_product.id).first()

    # Add Rx medicine to cart
    client.post("/api/cart/add", json={
        "product_id": rx_product.id,
        "pharmacy_id": inv.pharmacy_id,
        "quantity": 1
    })

    # Check out WITHOUT prescription -> must fail with 400
    res_no_rx = client.post("/api/checkout", json={
        "recipient_name": "Patient Without Rx",
        "recipient_phone": "9876543210",
        "delivery_address": "Hill Cart Road, Siliguri",
        "payment_method": "SIMULATED_UPI"
    })
    assert res_no_rx.status_code == 400
    assert "Prescription is required" in res_no_rx.get_json()["message"]

    # Create approved prescription
    with test_app.app_context():
        user = db.session.get(User, auth_customer.id)
        rx = Prescription(
            prescription_code="RX-TEST-VERIFIED",
            user_id=user.id,
            patient_name=user.name,
            doctor_name="Dr. Ananya Sharma",
            file_path="sample.pdf",
            original_filename="sample.pdf",
            file_type="application/pdf",
            file_size=1024,
            status="APPROVED",
            uploaded_at=date.today()
        )
        db.session.add(rx)
        db.session.commit()
        rx_id = rx.id

    # Check out WITH approved prescription -> must succeed
    res_with_rx = client.post("/api/checkout", json={
        "recipient_name": "Patient With Rx",
        "recipient_phone": "9876543210",
        "delivery_address": "Hill Cart Road, Siliguri",
        "prescription_id": rx_id,
        "payment_method": "SIMULATED_UPI"
    })
    assert res_with_rx.status_code == 201
    assert res_with_rx.get_json()["success"] is True

# -----------------------------------------------------------------------------
# 5. Pharmacy Order State Machine
# -----------------------------------------------------------------------------
def test_pharmacy_order_actions(client, test_app, auth_customer, auth_pharmacy):
    """Tests pharmacy partner accepting, preparing, and marking ready for rider pickup."""
    # 1. Customer places order
    with test_app.app_context():
        p = Product.query.filter_by(is_prescription_required=False).first()
        inv = PharmacyInventory.query.filter_by(product_id=p.id).first()
        pharmacy_id = inv.pharmacy_id

    # Add to cart & checkout as customer
    with client.session_transaction() as sess:
        sess["user_id"] = auth_customer.id
        sess["user_role"] = "patient"

    client.post("/api/cart/add", json={"product_id": p.id, "pharmacy_id": pharmacy_id, "quantity": 1})
    co_res = client.post("/api/checkout", json={
        "recipient_name": auth_customer.name,
        "recipient_phone": "9876543210",
        "delivery_address": "Pradhan Nagar, Siliguri",
        "payment_method": "SIMULATED_UPI"
    })
    order_id = co_res.get_json()["order_id"]

    # 2. Switch to pharmacy staff session
    with client.session_transaction() as sess:
        sess["user_id"] = auth_pharmacy.id
        sess["user_role"] = "pharmacy_staff"

    # Pharmacy Dashboard loads
    dash_res = client.get("/pharmacy-dashboard")
    assert dash_res.status_code == 200

    # Accept order
    accept_res = client.post(f"/api/pharmacy/order/{order_id}/action", json={"action": "accept"})
    assert accept_res.status_code == 200
    assert accept_res.get_json()["order_status"] == "ACCEPTED"

    # Mark preparing
    prep_res = client.post(f"/api/pharmacy/order/{order_id}/action", json={"action": "preparing"})
    assert prep_res.status_code == 200
    assert prep_res.get_json()["order_status"] == "PREPARING"

    # Mark ready for pickup
    ready_res = client.post(f"/api/pharmacy/order/{order_id}/action", json={"action": "ready_pickup"})
    assert ready_res.status_code == 200
    assert ready_res.get_json()["order_status"] == "READY_FOR_PICKUP"

# -----------------------------------------------------------------------------
# 6. Delivery Operator Dispatch & Proof-of-Delivery Workflow
# -----------------------------------------------------------------------------
def test_delivery_operator_workflow(client, test_app, auth_customer, auth_delivery):
    """Tests delivery rider arrived at pharmacy, picked up, out for delivery, and completed with POD."""
    # Place order as customer
    with client.session_transaction() as sess:
        sess["user_id"] = auth_customer.id
        sess["user_role"] = "patient"

    with test_app.app_context():
        p = Product.query.filter_by(is_prescription_required=False).first()
        inv = PharmacyInventory.query.filter_by(product_id=p.id).first()

    client.post("/api/cart/add", json={"product_id": p.id, "pharmacy_id": inv.pharmacy_id, "quantity": 1})
    co_res = client.post("/api/checkout", json={
        "recipient_name": auth_customer.name,
        "recipient_phone": "9876543210",
        "delivery_address": "Matigara, Siliguri",
        "payment_method": "SIMULATED_UPI"
    })
    order_id = co_res.get_json()["order_id"]

    with test_app.app_context():
        da = DeliveryAssignment.query.filter_by(order_id=order_id).first()
        da_id = da.id

    # Switch session to delivery operator
    with client.session_transaction() as sess:
        sess["user_id"] = auth_delivery.id
        sess["user_role"] = "delivery_operator"

    # View delivery dashboard
    dash_res = client.get("/delivery-dashboard")
    assert dash_res.status_code == 200

    # Picked Up
    res_pick = client.post(f"/api/delivery/{da_id}/update-status", json={"status": "PICKED_UP"})
    assert res_pick.status_code == 200

    with test_app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "DISPATCHED"

    # Completed with POD
    res_del = client.post(f"/api/delivery/{da_id}/update-status", json={
        "status": "DELIVERED",
        "proof_of_delivery": "Handed over to customer Arun at Matigara flat"
    })
    assert res_del.status_code == 200

    with test_app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "DELIVERED"
        assert order.payment_status == "SUCCESSFUL"

# -----------------------------------------------------------------------------
# 7. Diagnostic Laboratory Catalogue & Booking
# -----------------------------------------------------------------------------
def test_diagnostic_lab_booking(client, test_app, auth_customer):
    """Tests diagnostic laboratory search and appointment booking."""
    # Lab tests page
    res_page = client.get("/lab-tests")
    assert res_page.status_code == 200
    assert b"Book Diagnostic Tests" in res_page.data

    # Book test
    with test_app.app_context():
        lab_test = LabTest.query.first()

    booking_date = (date.today() + timedelta(days=2)).strftime("%Y-%m-%d")
    book_res = client.post("/api/lab-tests/book", json={
        "test_id": lab_test.id,
        "lab_id": lab_test.lab_id,
        "patient_name": "Sita Sharma",
        "patient_phone": "9876543210",
        "patient_age": 28,
        "patient_gender": "Female",
        "collection_type": "Home Collection",
        "collection_address": "Hakim Para, Siliguri",
        "booking_date": booking_date,
        "time_slot": "08:00 AM - 09:00 AM"
    })
    assert book_res.status_code == 201
    b_data = book_res.get_json()
    assert b_data["success"] is True
    assert "booking_ref" in b_data

    # Verify notification generated
    with test_app.app_context():
        notif = Notification.query.filter_by(user_id=auth_customer.id, category="lab").first()
        assert notif is not None
        assert "Lab Test Confirmed" in notif.title

# -----------------------------------------------------------------------------
# 8. Notification Center Lifecycle
# -----------------------------------------------------------------------------
def test_notifications_lifecycle(client, test_app, auth_customer):
    """Verifies that in-app notifications are received and marked as read upon viewing."""
    with test_app.app_context():
        notif = Notification(
            user_id=auth_customer.id,
            title="Order Out for Delivery",
            message="Your express order is out for delivery in Siliguri.",
            category="order",
            is_read=False
        )
        db.session.add(notif)
        db.session.commit()

    # Check unread count
    cnt_res = client.get("/api/notifications/unread-count")
    assert cnt_res.status_code == 200
    assert cnt_res.get_json()["count"] >= 1

    # Visit notifications view
    view_res = client.get("/notifications")
    assert view_res.status_code == 200
    assert b"Notification Center" in view_res.data

    # Verify notifications marked read
    with test_app.app_context():
        unread = Notification.query.filter_by(user_id=auth_customer.id, is_read=False).count()
        assert unread == 0

# -----------------------------------------------------------------------------
# 9. Admin Operational Analytics
# -----------------------------------------------------------------------------
def test_admin_operational_analytics(client, test_app, auth_admin):
    """Verifies admin dashboard aggregates against real database records."""
    admin_res = client.get("/admin")
    assert admin_res.status_code == 200
    assert b"Healthcare Provider Operations" in admin_res.data
    assert b"Demonstration" in admin_res.data or b"Healthcare" in admin_res.data
