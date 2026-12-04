"""
MediNear AI 2.0 — Tech Fest & Hackathon Comprehensive Test Suite (test_v2_ecosystem.py)
Tests:
- Voice AI & Multilingual Triage Engine (en, hi, bn)
- AI Prescription OCR Scanner & Reminder Synchronization
- Smart Health Timeline & Biomarker Comparator
- Emergency SOS Dispatch & Medical ID Card
- Preventive Health & Wellness Dashboard (Water, Sleep, Activity, Screenings)
- Multi-Factor Explainable Doctor Matching
"""

import io
import pytest
from PIL import Image, ImageDraw
from app import app, db
from models import (
    User, ScannedPrescription, HealthMeasurement, WellnessDailyLog,
    PreventiveScreening, EmergencySOSLog, seed_database
)


@pytest.fixture
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.app_context():
        db.create_all()
        seed_database(db)
        with app.test_client() as client:
            yield client
        db.session.remove()
        db.drop_all()


@pytest.fixture
def auth_user(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["_fresh"] = True
    return 1


def test_voice_ai_multilingual_triage(client):
    """Test AI triage engine with multilingual inputs and emergency detection."""
    # 1. English
    r1 = client.post("/api/ai-chat", json={"message": "I have skin allergy and severe itching", "language": "en"})
    assert r1.status_code == 200
    data1 = r1.get_json()
    assert data1["success"] is True
    assert "Dermatologist" in data1.get("recommended_specialty", "")

    # 2. Hindi
    r2 = client.post("/api/ai-chat", json={"message": "मुझे तीन दिन से तेज बुखार और कमजोरी है", "language": "hi"})
    assert r2.status_code == 200
    data2 = r2.get_json()
    assert data2["success"] is True

    # 3. Emergency Red-Flag detection
    r3 = client.post("/api/ai-chat", json={"message": "Sudden severe chest pain radiating to left arm", "language": "en"})
    assert r3.status_code == 200
    data3 = r3.get_json()
    assert data3["is_emergency"] is True
    assert any(n.get("number") == "108" for n in data3.get("emergency_numbers", [])) or "108" in str(data3)


def test_prescription_ocr_scanner_workflow(client, auth_user):
    """Test prescription page render, OCR scan upload, and reminder schedule synchronization."""
    # 1. GET page
    r_page = client.get("/prescription-scanner")
    assert r_page.status_code == 200
    assert b"AI Prescription Scanner" in r_page.data

    # 2. Create in-memory synthetic prescription
    img = Image.new("RGB", (600, 400), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((30, 30), "Dr. Anirban Das, MD - Sevoke Road, Siliguri", fill=(0, 0, 0))
    draw.text((30, 80), "Rx: Tab Paracetamol 650mg twice daily for 5 days after food", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    # 3. Upload & OCR Scan
    r_scan = client.post("/api/prescriptions/scan", data={"file": (buf, "test_rx.png", "image/png")})
    assert r_scan.status_code in [200, 201]
    scan_data = r_scan.get_json()
    assert scan_data["success"] is True
    rx_id = scan_data["prescription_id"]

    # 4. Sync confirmed medicines to reminders
    meds_payload = [
        {
            "medicine_name": "Paracetamol 650mg",
            "dosage": "1 tablet",
            "frequency": "Twice daily",
            "duration_days": 5,
            "morning": True,
            "afternoon": False,
            "night": True,
            "instructions": "After meals"
        }
    ]
    r_sync = client.post(f"/api/prescriptions/{rx_id}/confirm-sync", json={"items": meds_payload})
    assert r_sync.status_code == 200
    sync_data = r_sync.get_json()
    assert sync_data["success"] is True
    assert sync_data["synced_count"] >= 1


def test_health_timeline_and_vitals(client, auth_user):
    """Test smart health timeline view, vitals logging, and timeline event aggregation."""
    # 1. GET Timeline page
    r_page = client.get("/health-timeline")
    assert r_page.status_code == 200
    assert b"Smart Health Timeline" in r_page.data

    # 2. Log Vitals
    vitals_payload = {
        "systolic_bp": 125,
        "diastolic_bp": 82,
        "blood_sugar": 105,
        "heart_rate": 74,
        "oxygen_saturation": 99,
        "temperature": 98.6,
        "weight_kg": 70.5,
        "notes": "Morning test checkup"
    }
    r_vital = client.post("/api/health-vitals/log", json=vitals_payload)
    assert r_vital.status_code in [200, 201]
    assert r_vital.get_json()["success"] is True

    # 3. GET Aggregated Timeline API
    r_api = client.get("/api/health-timeline")
    assert r_api.status_code == 200
    data = r_api.get_json()
    assert data["success"] is True
    assert "events" in data


def test_emergency_sos_and_medical_card(client, auth_user):
    """Test Emergency SOS trigger, nearest trauma hospital lookup, and Emergency Medical ID."""
    # 1. Trigger SOS
    sos_payload = {
        "latitude": 26.7271,
        "longitude": 88.3953,
        "locality": "Sevoke Road, Siliguri",
        "notes": "Automated test SOS"
    }
    r_sos = client.post("/api/emergency-sos/trigger", json=sos_payload)
    assert r_sos.status_code in [200, 201]
    sos_data = r_sos.get_json()
    assert sos_data["success"] is True
    assert len(sos_data.get("hospitals", [])) >= 1
    assert "medical_id" in sos_data

    # 2. GET Emergency Medical ID Card
    r_card = client.get("/api/emergency-sos/medical-card")
    assert r_card.status_code == 200
    card_data = r_card.get_json()
    assert card_data["success"] is True
    assert "patient_name" in card_data["card"]
    assert "emergency_contact_phone" in card_data["card"]


def test_wellness_dashboard_and_screenings(client, auth_user):
    """Test daily wellness dashboard, water tracking, 0-100 score, and preventative screenings."""
    # 1. GET Wellness dashboard
    r_page = client.get("/wellness")
    assert r_page.status_code == 200
    assert b"Daily Lifestyle &amp; Prevention Score" in r_page.data or b"Wellness" in r_page.data

    # 2. Update Daily Wellness Log (Water, Sleep, Activity)
    update_payload = {
        "water_ml": 2250,
        "sleep_hours": 8.0,
        "activity_minutes": 50,
        "steps_count": 8500
    }
    r_up = client.post("/api/wellness/update", json=update_payload)
    assert r_up.status_code == 200
    up_data = r_up.get_json()
    assert up_data["success"] is True
    assert up_data["score"]["overall_score"] >= 70

    # 3. GET Preventative Screenings
    r_scr = client.get("/api/wellness/screenings")
    assert r_scr.status_code == 200
    scr_data = r_scr.get_json()
    assert scr_data["success"] is True
    screenings = scr_data.get("screenings", [])
    assert len(screenings) >= 1

    # 4. Mark Screening Complete
    first_scr_id = screenings[0]["id"]
    r_done = client.post(f"/api/wellness/screenings/{first_scr_id}/complete")
    assert r_done.status_code == 200
    assert r_done.get_json()["success"] is True


def test_smart_multi_factor_doctor_matching(client):
    """Test multi-factor explainable doctor recommendation engine."""
    match_payload = {
        "symptoms": "heart palpitations, chest discomfort, and high blood pressure",
        "preferred_language": "Hindi",
        "max_budget": 1000,
        "locality": "Sevoke Road, Siliguri"
    }
    r_match = client.post("/api/doctors/smart-match", json=match_payload)
    assert r_match.status_code == 200
    match_data = r_match.get_json()
    assert match_data["success"] is True
    doctors = match_data.get("doctors", [])
    assert len(doctors) >= 1

    top_doc = doctors[0]
    assert "match_score" in top_doc
    assert top_doc["match_score"] > 50
    assert len(top_doc.get("match_reasons", [])) >= 1
    assert "Cardiologist" in top_doc["specialty"] or "Physician" in top_doc["specialty"]
