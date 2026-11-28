"""
MediNear AI — Automated Test Suite (tests/test_app.py)
Tests all 16 requirements specified in Phase 9 against an isolated temporary in-memory database.
Never modifies or runs against the local instance/medinear.db database.
"""

import os
import json
import pytest
from datetime import datetime, timedelta, date

from app import app, db
from models import (
    User, Doctor, Hospital, Pharmacy, MedicineInventory, Appointment,
    seed_database, calculate_haversine_distance, SILIGURI_DEFAULT_COORDS
)
from ai_triage import analyze_symptoms, find_matching_doctors

@pytest.fixture
def app_instance():
    """Configures application with an isolated in-memory SQLite database."""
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
def client(app_instance):
    """Test client fixture."""
    return app_instance.test_client()

# -----------------------------------------------------------------------------
# 1. Homepage & Core Page Routes
# -----------------------------------------------------------------------------
def test_homepage_and_page_routes(client):
    """Verifies that all 12 required core pages load successfully (HTTP 200)."""
    routes = [
        "/",
        "/doctors",
        "/doctor/1",
        "/hospitals",
        "/pharmacies",
        "/ai-assistant",
        "/login",
        "/register",
        "/dashboard",
        "/about",
        "/contact",
        "/privacy",
        "/disclaimer"
    ]
    for r in routes:
        response = client.get(r)
        assert response.status_code == 200, f"Route {r} failed with status {response.status_code}"

    homepage = client.get("/")
    assert b'id="doctorSearchInput" name="query"' in homepage.data
    assert b"specialty=Dermatologist" in homepage.data

# -----------------------------------------------------------------------------
# 2. Doctor Search and Filtering
# -----------------------------------------------------------------------------
def test_doctor_search_and_filtering(client):
    """Tests specialty and locality filtering on doctor listings."""
    # Test HTML view with specialty
    res = client.get("/doctors?specialty=Dermatologist")
    assert res.status_code == 200
    assert b"Dermatologist" in res.data

    # Test JSON API search
    api_res = client.get("/api/doctors?specialty=Cardiologist")
    assert api_res.status_code == 200
    data = api_res.get_json()
    assert data["success"] is True
    assert len(data["doctors"]) > 0
    for doc in data["doctors"]:
        assert "Cardiologist" in doc["specialty"]

# -----------------------------------------------------------------------------
# 3. Empty Search Results
# -----------------------------------------------------------------------------
def test_empty_search_results(client):
    """Verifies graceful handling of queries returning no matches."""
    res = client.get("/doctors?query=NonExistentDoctorNameXYZ999&specialty=Astronaut")
    assert res.status_code == 200
    assert b"No Healthcare Providers Found" in res.data

    api_res = client.get("/api/doctors?query=NonExistentDoctorNameXYZ999")
    assert api_res.status_code == 200
    data = api_res.get_json()
    assert data["success"] is True
    assert len(data["doctors"]) == 0

# -----------------------------------------------------------------------------
# 4. Specialty Matching & AI Triage
# -----------------------------------------------------------------------------
def test_specialty_matching_ai_triage(client):
    """Tests English and Hinglish symptom queries matching medical specialties."""
    cases = [
        ("Mujhe skin specialist chahiye", "Dermatologist"),
        ("Daant mein dard hai", "Dentist"),
        ("Aankhon ke doctor chahiye", "Eye Specialist"),
        ("Bachche ke liye doctor chahiye", "Pediatrician"),
        ("Haddi toot gayi fracture hai", "Orthopedic Surgeon"),
        ("Ear pain and throat infection", "ENT Specialist"),
        ("I have high fever and shivering", "General Physician")
    ]
    for phrase, expected_specialty in cases:
        triage = analyze_symptoms(phrase, lang="en")
        assert triage["is_emergency"] is False
        assert expected_specialty in triage["matched_specialty"], f"Query '{phrase}' expected {expected_specialty}, got {triage['matched_specialty']}"

    # Test Emergency red-flag
    emergency_triage = analyze_symptoms("Severe chest pain and difficulty breathing", lang="en")
    assert emergency_triage["is_emergency"] is True
    assert "Cardiologist" in emergency_triage["matched_specialty"]

    # Test /api/ai-chat endpoint
    res = client.post("/api/ai-chat", json={"message": "Daant mein dard hai", "language": "en"})
    assert res.status_code == 200
    res_data = res.get_json()
    assert res_data["is_emergency"] is False
    assert "Dentist" in res_data["recommended_specialty"]
    assert res_data["doctor"] is not None

# -----------------------------------------------------------------------------
# 5. Database Initialization and Seeding
# -----------------------------------------------------------------------------
def test_database_initialization_and_seeding(app_instance):
    """Validates that seed data inserts users, doctors, hospitals, pharmacies, and inventory."""
    with app_instance.app_context():
        assert User.query.count() >= 2
        assert Doctor.query.count() >= 10
        assert Hospital.query.count() >= 4
        assert Pharmacy.query.count() >= 4
        assert MedicineInventory.query.count() >= 10

        # Check sample data flag
        sample_doc = Doctor.query.first()
        assert sample_doc.is_sample_data is True
        assert sample_doc.demo_data_flag is True

# -----------------------------------------------------------------------------
# 6. Registration and Login
# -----------------------------------------------------------------------------
def test_registration_and_login(client):
    """Tests patient registration, validation, and session login."""
    # Register new patient
    reg_res = client.post("/register", data={
        "name": "Pooja Roy",
        "email": "pooja.roy@example.com",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "role": "patient",
        "phone": "9876543210"
    }, follow_redirects=True)
    assert reg_res.status_code == 200
    assert b"Account created successfully" in reg_res.data

    # Verify user saved in DB
    with app.app_context():
        u = User.query.filter_by(email="pooja.roy@example.com").first()
        assert u is not None
        assert u.name == "Pooja Roy"

    # Login with valid password
    login_res = client.post("/login", data={
        "email": "pooja.roy@example.com",
        "password": "Password123!"
    }, follow_redirects=True)
    assert login_res.status_code == 200
    assert b"Welcome back, Pooja Roy" in login_res.data

    # Login with invalid password
    bad_login = client.post("/login", data={
        "email": "pooja.roy@example.com",
        "password": "WrongPassword999"
    }, follow_redirects=True)
    assert b"Invalid email address or password" in bad_login.data

# -----------------------------------------------------------------------------
# 7. Password Hashing Security
# -----------------------------------------------------------------------------
def test_password_hashing(app_instance):
    """Verifies passwords are cryptographically hashed and cannot be read in plaintext."""
    with app_instance.app_context():
        user = User(
            name="Crypto User",
            email="crypto@example.com",
            role="patient"
        )
        raw_pw = "UltraSecret#2026"
        user.set_password(raw_pw)

        assert user.password_hash != raw_pw
        assert len(user.password_hash) > 20
        assert user.password_hash.startswith("pbkdf2:") or user.password_hash.startswith("scrypt:")
        assert user.check_password(raw_pw) is True
        assert user.check_password("WrongPassword") is False

# -----------------------------------------------------------------------------
# 8. Unauthorized Access Protection
# -----------------------------------------------------------------------------
def test_unauthorized_access(client):
    """Ensures unauthenticated and non-admin users cannot access admin routes."""
    # Unauthenticated GET /admin
    res = client.get("/admin")
    assert res.status_code == 302
    assert "/login" in res.headers["Location"]

    # Log in as normal patient
    client.post("/login", data={
        "email": "patient@example.com",
        "password": "password123"
    })
    # Try accessing admin route as patient
    res_patient = client.get("/admin", follow_redirects=False)
    assert res_patient.status_code in [302, 403]

    # Try admin API as patient
    res_api = client.post("/api/admin/providers/1/toggle-status")
    assert res_api.status_code in [302, 403]

# -----------------------------------------------------------------------------
# 9. Patient Appointment Access Restrictions
# -----------------------------------------------------------------------------
def test_patient_appointment_access_restrictions(client, app_instance):
    """Ensures patients cannot cancel or mutate appointments belonging to other patients."""
    with app_instance.app_context():
        patient1 = User.query.filter_by(email="patient@example.com").first()
        doc = Doctor.query.first()

        future_date = (date.today() + timedelta(days=5)).strftime("%Y-%m-%d")
        appt = Appointment(
            booking_ref="APT-PATIENT1",
            user_id=patient1.id,
            doctor_id=doc.id,
            patient_name="Original Patient",
            patient_phone="9876543210",
            appointment_date=future_date,
            time_slot="10:00 AM",
            status="Confirmed"
        )
        db.session.add(appt)
        db.session.commit()

    # Log in as a DIFFERENT patient
    with client.session_transaction() as sess:
        sess["user_id"] = 99999
        sess["user_role"] = "patient"

    # Attempt to cancel Patient 1's appointment
    cancel_res = client.post("/api/appointments/APT-PATIENT1/cancel", json={"reason": "Hacking attempt"})
    assert cancel_res.status_code == 403
    cancel_data = cancel_res.get_json()
    assert cancel_data["success"] is False
    assert cancel_data["error"] == "UNAUTHORIZED_ACCESS"

# -----------------------------------------------------------------------------
# 10. Appointment Creation Workflow
# -----------------------------------------------------------------------------
def test_appointment_creation(client, app_instance):
    """Tests creating a valid future appointment and verifying DB persistence."""
    future_date = (date.today() + timedelta(days=3)).strftime("%Y-%m-%d")
    payload = {
        "doctor_id": 1,
        "patient_name": "Siddharth Sen",
        "patient_phone": "9876543210",
        "patient_email": "siddharth@example.com",
        "date": future_date,
        "time_slot": "11:30 AM",
        "mode": "In-Person Clinic Visit",
        "symptoms": "Skin rash and itching for three days"
    }

    res = client.post("/api/appointments/request", json=payload)
    assert res.status_code == 201
    data = res.get_json()
    assert data["success"] is True
    assert "appointment_id" in data

    with app_instance.app_context():
        created_appt = Appointment.query.filter_by(booking_ref=data["appointment_id"]).first()
        assert created_appt is not None
        assert created_appt.patient_name == "Siddharth Sen"
        assert created_appt.time_slot == "11:30 AM"
        assert created_appt.status == "Confirmed"

# -----------------------------------------------------------------------------
# 11. Duplicate Booking Prevention
# -----------------------------------------------------------------------------
def test_duplicate_booking_prevention(client):
    """Verifies that reserving the same doctor, date, and slot twice triggers HTTP 409 Conflict."""
    future_date = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")
    payload = {
        "doctor_id": 2,
        "patient_name": "First Patient",
        "patient_phone": "9876543210",
        "date": future_date,
        "time_slot": "03:00 PM"
    }

    # First booking succeeds
    res1 = client.post("/api/appointments/request", json=payload)
    assert res1.status_code == 201

    # Second booking for exact same slot must be rejected
    payload2 = {
        "doctor_id": 2,
        "patient_name": "Second Patient",
        "patient_phone": "9832145678",
        "date": future_date,
        "time_slot": "03:00 PM"
    }
    res2 = client.post("/api/appointments/request", json=payload2)
    assert res2.status_code == 409
    data2 = res2.get_json()
    assert data2["success"] is False
    assert data2["error"] in ["SLOT_UNAVAILABLE", "SLOT_CONFLICT"]

# -----------------------------------------------------------------------------
# 12. Appointment Cancellation
# -----------------------------------------------------------------------------
def test_appointment_cancellation(client, app_instance):
    """Tests cancelling an appointment and updating status in SQLite."""
    future_date = (date.today() + timedelta(days=4)).strftime("%Y-%m-%d")
    book_res = client.post("/api/appointments/request", json={
        "doctor_id": 3,
        "patient_name": "Aditi Roy",
        "patient_phone": "9876543210",
        "date": future_date,
        "time_slot": "05:30 PM"
    })
    assert book_res.status_code == 201
    ref = book_res.get_json()["appointment_id"]

    # Cancel the appointment
    cancel_res = client.post(f"/api/appointments/{ref}/cancel", json={"reason": "Schedule clash"})
    assert cancel_res.status_code == 200
    assert cancel_res.get_json()["success"] is True

    with app_instance.app_context():
        appt = Appointment.query.filter_by(booking_ref=ref).first()
        assert appt.status == "Cancelled"

# -----------------------------------------------------------------------------
# 13. Invalid Form Inputs Handling
# -----------------------------------------------------------------------------
def test_invalid_form_inputs(client):
    """Tests server-side validation rejecting past dates, bad phones, and missing fields."""
    past_date = (date.today() - timedelta(days=2)).strftime("%Y-%m-%d")
    future_date = (date.today() + timedelta(days=2)).strftime("%Y-%m-%d")

    # Past date
    res_past = client.post("/api/appointments/request", json={
        "doctor_id": 1,
        "patient_name": "Test User",
        "patient_phone": "9876543210",
        "date": past_date,
        "time_slot": "10:00 AM"
    })
    assert res_past.status_code == 400
    assert "cannot be in the past" in res_past.get_json()["message"]

    # Short phone number
    res_phone = client.post("/api/appointments/request", json={
        "doctor_id": 1,
        "patient_name": "Test User",
        "patient_phone": "123",
        "date": future_date,
        "time_slot": "10:00 AM"
    })
    assert res_phone.status_code == 400
    assert "10-digit" in res_phone.get_json()["message"]

    # Missing doctor ID
    res_no_doc = client.post("/api/appointments/request", json={
        "patient_name": "Test User",
        "patient_phone": "9876543210",
        "date": future_date,
        "time_slot": "10:00 AM"
    })
    assert res_no_doc.status_code == 400

# -----------------------------------------------------------------------------
# 14. Missing Location Coordinates Handling
# -----------------------------------------------------------------------------
def test_missing_location_coordinates(client):
    """Verifies that API search routes handle absent coordinates gracefully."""
    # Doctor search without lat/lng
    doc_res = client.get("/api/doctors?city=Siliguri")
    assert doc_res.status_code == 200
    data = doc_res.get_json()
    assert data["success"] is True
    assert len(data["doctors"]) > 0

    # Hospital search without lat/lng
    hosp_res = client.get("/api/hospitals")
    assert hosp_res.status_code == 200
    assert len(hosp_res.get_json()["hospitals"]) > 0

    # Haversine distance with None coordinates returns None safely
    assert calculate_haversine_distance(None, None, 26.7271, 88.4312) is None
    assert calculate_haversine_distance(26.7271, 88.4312, None, None) is None

# -----------------------------------------------------------------------------
# 15. Location and Radius Distance Filtering
# -----------------------------------------------------------------------------
def test_location_radius_filtering(client):
    """Tests Haversine distance calculation and radius filtering in Siliguri."""
    # Center coordinates on Sevoke Road (26.7360, 88.4325)
    center_lat = 26.7360
    center_lng = 88.4325

    # Filter by 2 km radius
    res_2km = client.get(f"/api/doctors?lat={center_lat}&lng={center_lng}&radius=2")
    assert res_2km.status_code == 200
    docs_2km = res_2km.get_json()["doctors"]

    for d in docs_2km:
        assert d["distance_km"] is not None
        assert d["distance_km"] <= 2.05  # within floating tolerance

    # Filter by 10 km radius should return >= 2 km count
    res_10km = client.get(f"/api/doctors?lat={center_lat}&lng={center_lng}&radius=10")
    docs_10km = res_10km.get_json()["doctors"]
    assert len(docs_10km) >= len(docs_2km)

# -----------------------------------------------------------------------------
# 16. Admin Operations & Moderation
# -----------------------------------------------------------------------------
def test_admin_only_operations(client, app_instance):
    """Tests authorized admin operations: status toggle, provider addition, update, and deletion."""
    # Authenticate as superadmin
    with client.session_transaction() as sess:
        admin_user = User.query.filter_by(role="admin").first()
        sess["user_id"] = admin_user.id
        sess["user_role"] = "admin"

    # 1. Admin dashboard loads
    admin_page = client.get("/admin")
    assert admin_page.status_code == 200
    assert b"Healthcare Provider Operations" in admin_page.data

    # 2. Toggle doctor verification status
    toggle_res = client.post("/api/admin/providers/1/toggle-status")
    assert toggle_res.status_code == 200
    assert toggle_res.get_json()["success"] is True

    # 3. Add new provider
    add_res = client.post("/api/admin/providers/add", json={
        "name": "Dr. Subhash Bose",
        "specialty": "Cardiologist",
        "qualifications": "MBBS, MD, DM - Cardiology",
        "clinic_name": "Siliguri Heart Center",
        "locality": "Sevoke Road",
        "city": "Siliguri",
        "consultation_fee": 800,
        "verification_status": True
    })
    assert add_res.status_code == 201
    new_doc_id = add_res.get_json()["doctor"]["id"]

    # 4. Update provider
    upd_res = client.post(f"/api/admin/providers/{new_doc_id}/update", json={
        "consultation_fee": 900
    })
    assert upd_res.status_code == 200
    assert upd_res.get_json()["success"] is True

    # 5. Delete provider
    del_res = client.post(f"/api/admin/providers/{new_doc_id}/delete")
    assert del_res.status_code == 200
    assert del_res.get_json()["success"] is True

    with app_instance.app_context():
        assert db.session.get(Doctor, new_doc_id) is None
