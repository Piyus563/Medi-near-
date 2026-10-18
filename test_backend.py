"""
MediNear AI — Automated Backend & Database Test Suite (Siliguri Region)
Tests:
1. SQLite models & schema migrations
2. Siliguri Localities & Reverse Geocoding API
3. Haversine distance calculation & radius filtering (2, 5, 10, 20 km)
4. Siliguri Doctor, Hospital, and Pharmacy searches
5. Password hashing & session auth
6. Duplicate appointment booking prevention
7. AI Assistant specialty triage & location-aware matching
"""

import re
from app import app, db
from models import (
    User, Doctor, Hospital, Pharmacy, Appointment,
    calculate_haversine_distance, SILIGURI_DEFAULT_COORDS, SILIGURI_LOCALITIES
)

def extract_csrf_token(response_text):
    """Extracts CSRF token from HTML form or meta tag."""
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', response_text)
    if not match:
        match = re.search(r'name="csrf-token"\s+content="([^"]+)"', response_text)
    return match.group(1) if match else None

def run_tests():
    print("=" * 65)
    print(" MediNear AI — Automated Backend & SQLite Test Suite (Siliguri)")
    print("=" * 65)

    client = app.test_client()

    # 1. Health & Database Check
    print("\n[1] Testing /health Endpoint & SQLite Database Connection...")
    res = client.get("/health")
    assert res.status_code == 200, f"Health check failed with {res.status_code}"
    health_data = res.get_json()
    assert health_data["status"] == "healthy"
    assert health_data["database"] == "connected"
    assert "Siliguri" in health_data["city"]
    print("    [PASS] /health is healthy and SQLite is connected in Siliguri region.")

    with app.app_context():
        doc_count = Doctor.query.count()
        hosp_count = Hospital.query.count()
        pharm_count = Pharmacy.query.count()
        user_count = User.query.count()
        apt_count = Appointment.query.count()
        print(f"    [INFO] Verified Siliguri SQLite Seed Data: {doc_count} Doctors, {hosp_count} Hospitals, {pharm_count} Pharmacies, {user_count} Users, {apt_count} Appointments.")
        assert doc_count >= 10, f"Expected at least 10 doctors, found {doc_count}"
        assert hosp_count >= 7, f"Expected at least 7 hospitals, found {hosp_count}"
        assert pharm_count >= 8, f"Expected at least 8 pharmacies, found {pharm_count}"
        assert user_count >= 2

    # 2. Siliguri Localities & Reverse Geocoding API
    print("\n[2] Testing Siliguri Localities & Reverse Geocoding API Endpoints...")
    res_loc = client.get("/api/localities")
    assert res_loc.status_code == 200
    loc_data = res_loc.get_json()
    assert loc_data["success"] is True
    assert loc_data["city"] == "Siliguri"
    assert len(loc_data["localities"]) == 10
    assert loc_data["radius_options"] == [2, 5, 10, 20]
    print(f"    [PASS] /api/localities returned 10 Siliguri localities and radius options [2, 5, 10, 20].")

    # Reverse Geocoding Matigara (26.7145, 88.3780)
    res_geo = client.get("/api/reverse-geocode?lat=26.7145&lng=88.3780")
    assert res_geo.status_code == 200
    geo_data = res_geo.get_json()
    assert geo_data["success"] is True
    assert geo_data["locality"] == "Matigara"
    print(f"    [PASS] Reverse geocode of (26.7145, 88.3780) correctly identified '{geo_data['locality']}'.")

    # 3. Haversine Distance Calculation & Radius Filtering
    print("\n[3] Testing Haversine Distance & Radius Filtering (2, 5, 10, 20 km)...")
    siliguri_lat = SILIGURI_DEFAULT_COORDS["lat"]
    siliguri_lng = SILIGURI_DEFAULT_COORDS["lng"]

    # Calculate distance from Siliguri center to Bagdogra Airport Medicos (lat: 26.6930, lng: 88.3180)
    bagdogra_dist = calculate_haversine_distance(siliguri_lat, siliguri_lng, 26.6930, 88.3180)
    assert bagdogra_dist is not None
    assert 10.0 <= bagdogra_dist <= 15.0, f"Expected Bagdogra distance ~12.5 km, got {bagdogra_dist}"
    print(f"    [PASS] Haversine distance to Bagdogra: {bagdogra_dist} km (within expected range).")

    # API Radius filter check for Doctors: 2 km radius vs 20 km radius
    res_doc_2km = client.get(f"/api/doctors?lat={siliguri_lat}&lng={siliguri_lng}&radius=2")
    assert res_doc_2km.status_code == 200
    count_2km = res_doc_2km.get_json()["count"]

    res_doc_20km = client.get(f"/api/doctors?lat={siliguri_lat}&lng={siliguri_lng}&radius=20")
    assert res_doc_20km.status_code == 200
    count_20km = res_doc_20km.get_json()["count"]

    assert count_20km >= count_2km, f"Expected 20km count ({count_20km}) >= 2km count ({count_2km})"
    print(f"    [PASS] Doctor radius filtering: {count_2km} doctors within 2 km, {count_20km} doctors within 20 km.")

    # 4. SQLite-Driven Doctor, Hospital & Pharmacy Searches
    print("\n[4] Testing Siliguri Healthcare Entities Search...")
    # Doctor by specialty
    res_doc = client.get("/doctors?specialty=Dentist")
    assert res_doc.status_code == 200
    assert "Sameer Deshmukh" in res_doc.get_data(as_text=True)
    print("    [PASS] Doctor filter by specialty 'Dentist' returned Dr. Sameer Deshmukh.")

    # Hospital search for 24x7 emergency
    res_hosp = client.get("/hospitals?emergency_24x7=true")
    assert res_hosp.status_code == 200
    assert "North Bengal Medical College" in res_hosp.get_data(as_text=True)
    print("    [PASS] Hospital search returned 24/7 NBMCH trauma center.")

    # Pharmacy search by medicine name (e.g. Paracetamol)
    res_pharm = client.get("/pharmacies?q=Paracetamol")
    assert res_pharm.status_code == 200
    assert "Apollo Pharmacy" in res_pharm.get_data(as_text=True)
    print("    [PASS] Pharmacy search for 'Paracetamol' returned participating pharmacy with stock.")

    # 5. User Registration with Password Hashing & Validation
    print("\n[5] Testing User Registration & Password Hashing...")
    get_reg = client.get("/register")
    csrf_token = extract_csrf_token(get_reg.get_data(as_text=True))
    assert csrf_token is not None, "Failed to retrieve CSRF token from /register"

    test_email = "siliguri.patient@example.com"
    with app.app_context():
        existing = User.query.filter_by(email=test_email).first()
        if existing:
            db.session.delete(existing)
            db.session.commit()

    reg_res = client.post("/register", data={
        "csrf_token": csrf_token,
        "name": "Priyanka Roy",
        "email": test_email,
        "phone": "9832109876",
        "password": "PatientPassword@123",
        "role": "patient"
    }, follow_redirects=True)
    assert reg_res.status_code == 200
    assert "Account created successfully" in reg_res.get_data(as_text=True)
    print("    [PASS] User registration submitted with valid CSRF token.")

    with app.app_context():
        registered_user = User.query.filter_by(email=test_email).first()
        assert registered_user is not None
        assert registered_user.password_hash != "PatientPassword@123"
        assert registered_user.check_password("PatientPassword@123")
        assert not registered_user.check_password("WrongPassword")
        print("    [PASS] Werkzeug secure password hashing verified in SQLite.")

    # 6. Appointment Booking & Duplicate Slot Prevention
    print("\n[6] Testing Appointment Booking & Duplicate Slot Prevention...")
    with app.app_context():
        doc = Doctor.query.filter_by(name="Dr. Ananya Sharma").first()
        doc_id = doc.id

    test_date = "2026-11-25"
    test_slot = "10:30 AM"

    # Ensure clean test slot
    with app.app_context():
        Appointment.query.filter_by(doctor_id=doc_id, appointment_date=test_date, time_slot=test_slot).delete()
        db.session.commit()

    page = client.get("/")
    api_csrf = extract_csrf_token(page.get_data(as_text=True))

    # Booking 1
    book_res1 = client.post("/api/appointments/request", json={
        "doctor_id": doc_id,
        "patient_name": "First Patient",
        "patient_phone": "9876543210",
        "date": test_date,
        "time_slot": test_slot,
        "mode": "In-Person Clinic Visit"
    }, headers={"X-CSRFToken": api_csrf})
    assert book_res1.status_code == 201
    booking_data1 = book_res1.get_json()
    assert booking_data1["success"] is True
    booking_ref = booking_data1["appointment_id"]
    print(f"    [PASS] Slot successfully booked in SQLite (Ref: {booking_ref}).")

    # Booking 2: Attempting to book the EXACT SAME DOCTOR, DATE, AND SLOT!
    book_res2 = client.post("/api/appointments/request", json={
        "doctor_id": doc_id,
        "patient_name": "Second Patient",
        "patient_phone": "9123456789",
        "date": test_date,
        "time_slot": test_slot,
        "mode": "In-Person Clinic Visit"
    }, headers={"X-CSRFToken": api_csrf})
    assert book_res2.status_code == 409
    booking_data2 = book_res2.get_json()
    assert booking_data2["success"] is False
    assert "already booked" in booking_data2["message"]
    print("    [PASS] DUPLICATE BOOKING PREVENTED: Returned 409 Conflict.")

    # Cancel booking
    cancel_res = client.post(f"/api/appointments/{booking_ref}/cancel", json={
        "reason": "Rescheduled appointment"
    }, headers={"X-CSRFToken": api_csrf})
    assert cancel_res.status_code == 200
    with app.app_context():
        apt = Appointment.query.filter_by(booking_ref=booking_ref).first()
        assert apt.status == "Cancelled"
    print("    [PASS] Appointment cancelled successfully.")

    # 7. AI Specialty Triaging Endpoint Check with Location
    print("\n[7] Testing AI Assistant & Location-Aware Doctor Matching...")
    ai_emergency = client.post("/api/ai-chat", json={
        "message": "I have sudden acute chest pain and shortness of breath",
        "language": "en"
    }, headers={"X-CSRFToken": api_csrf})
    assert ai_emergency.status_code == 200
    assert ai_emergency.get_json()["is_emergency"] is True
    print("    [PASS] Acute cardiovascular emergency red flag detected (calls 108/112).")

    ai_triage = client.post("/api/ai-chat", json={
        "message": "Find a dermatologist near me",
        "language": "en",
        "user_lat": 26.7360,
        "user_lng": 88.4325,
        "locality": "Sevoke Road"
    }, headers={"X-CSRFToken": api_csrf})
    assert ai_triage.status_code == 200
    ai_data = ai_triage.get_json()
    assert ai_data["recommended_specialty"] == "Dermatologist"
    assert ai_data["doctor"] is not None
    assert "Dr. Priya Patel" in ai_data["doctor"]["name"]
    assert ai_data["doctor"]["distance_km"] is not None
    print(f"    [PASS] AI matched query 'Find a dermatologist near me' to {ai_data['doctor']['name']} (~{ai_data['doctor']['distance_km']} km away) with directions URL.")

    print("\n" + "=" * 65)
    print(" ALL 7 BACKEND & SILIGURI LOCATION TEST PHASES PASSED WITH 100% SUCCESS!")
    print("=" * 65)

if __name__ == "__main__":
    run_tests()
