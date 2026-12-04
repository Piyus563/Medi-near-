"""
Automated Verification Suite for MediNear AI Automatic WhatsApp & SMS Notification System.
Covers consent gating, all lifecycle events, WA->SMS fallback, PHI stripping, duplicate prevention,
STOP webhook opt-out & HMAC verification, APScheduler reminder jobs, and Admin RBAC.
"""

import hashlib
import hmac
import io
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app import app, db
from models import (
    Appointment,
    Cart,
    CartItem,
    DeliveryAssignment,
    Doctor,
    LabBooking,
    LabTest,
    MedicineDoseLog,
    MedicineSchedule,
    MessageLog,
    Notification,
    NotificationEvent,
    NotificationPreference,
    NotificationTemplate,
    Order,
    Payment,
    Pharmacy,
    PharmacyInventory,
    Prescription,
    Product,
    User,
    seed_database,
)
from services.notification_service import (
    check_appointment_reminders_job,
    dispatch_notification_event,
    ensure_default_templates,
    retry_failed_log,
)
from services.reminder_service import (
    check_scheduled_reminders_job,
    record_dose_action,
    sync_daily_doses_for_user,
)
from services.report_analyzer_service import process_report_upload


@pytest.fixture
def test_app():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"

    with app.app_context():
        db.create_all()
        seed_database(db)
        ensure_default_templates()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(test_app):
    return test_app.test_client()


def _login_as(client, user):
    with client.session_transaction() as sess:
        sess["user_id"] = user.id
        sess["user_role"] = user.role
        sess["user_name"] = user.name


def test_registration_consent_gating(client, test_app):
    # 1. Register WITHOUT opting in to WhatsApp/SMS
    res1 = client.post(
        "/register",
        data={
            "name": "No Consent Patient",
            "email": "noconsent@example.com",
            "phone": "9800011122",
            "password": "password123",
            "blood_group": "O+",
        },
        follow_redirects=False,
    )
    assert res1.status_code in (200, 302)

    with test_app.app_context():
        u1 = User.query.filter_by(email="noconsent@example.com").first()
        assert u1 is not None
        p1 = NotificationPreference.query.filter_by(user_id=u1.id).first()
        assert p1 is not None
        assert p1.consent_given is False
        assert MessageLog.query.filter_by(user_id=u1.id, channel="WHATSAPP").count() == 0
        assert MessageLog.query.filter_by(user_id=u1.id, channel="SMS").count() == 0

    # Logout and register WITH explicit WhatsApp/SMS consent
    client.get("/logout")
    res2 = client.post(
        "/register",
        data={
            "name": "Consented Patient",
            "email": "consented@example.com",
            "phone": "9800033344",
            "password": "password123",
            "blood_group": "A+",
            "notification_consent": "on",
        },
        follow_redirects=False,
    )
    assert res2.status_code in (200, 302)

    with test_app.app_context():
        u2 = User.query.filter_by(email="consented@example.com").first()
        assert u2 is not None
        p2 = NotificationPreference.query.filter_by(user_id=u2.id).first()
        assert p2.consent_given is True
        wa_logs = MessageLog.query.filter_by(
            user_id=u2.id, event_type="REGISTRATION_SUCCESS", channel="WHATSAPP"
        ).all()
        assert len(wa_logs) == 1
        assert wa_logs[0].delivery_status == "SENT"


def test_appointment_lifecycle_and_reminders(client, test_app):
    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        doctor = Doctor.query.first()
        _login_as(client, patient)

    future_date = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
    res_book = client.post(
        "/api/appointments/request",
        json={
            "doctor_id": doctor.id,
            "patient_name": patient.name,
            "patient_phone": "9876543210",
            "appointment_date": future_date,
            "time_slot": "11:00 AM",
            "mode": "In-Clinic Visit",
        },
    )
    assert res_book.status_code == 201
    booking_ref = res_book.get_json()["booking_ref"]

    # Reschedule
    new_date = (datetime.now() + timedelta(days=4)).strftime("%Y-%m-%d")
    res_resched = client.post(
        f"/api/appointments/{booking_ref}/reschedule",
        json={"appointment_date": new_date, "time_slot": "04:00 PM"},
    )
    assert res_resched.status_code == 200

    # Test 24h and 1h reminders job directly with controlled timestamps
    with test_app.app_context():
        apt = Appointment.query.filter_by(booking_ref=booking_ref).first()
        apt_dt = datetime.strptime(f"{apt.appointment_date} {apt.time_slot}", "%Y-%m-%d %I:%M %p")
        out_24h = check_appointment_reminders_job(test_app, reference_now=apt_dt - timedelta(hours=24))
        assert out_24h["sent_24h"] >= 1
        # Calling again in same window must NOT duplicate
        out_24h_dup = check_appointment_reminders_job(test_app, reference_now=apt_dt - timedelta(hours=23, minutes=50))
        assert out_24h_dup["sent_24h"] == 0

        out_1h = check_appointment_reminders_job(test_app, reference_now=apt_dt - timedelta(minutes=55))
        assert out_1h["sent_1h"] >= 1

    # Cancel appointment
    res_cancel = client.post(f"/api/appointments/{booking_ref}/cancel")
    assert res_cancel.status_code == 200

    with test_app.app_context():
        ev_types = {e.event_type for e in NotificationEvent.query.filter_by(user_id=patient.id).all()}
        assert {
            "APPOINTMENT_BOOKED",
            "APPOINTMENT_RESCHEDULED",
            "APPOINTMENT_REMINDER_24H",
            "APPOINTMENT_REMINDER_1H",
            "APPOINTMENT_CANCELLED",
        }.issubset(ev_types)


def test_medicine_reminders_and_refill(test_app):
    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        sched = MedicineSchedule(
            user_id=patient.id,
            medicine_name="Metformin 500mg",
            dosage="500mg",
            schedule_morning=True,
            morning_time="08:00",
            schedule_afternoon=True,
            afternoon_time="13:00",
            schedule_night=True,
            night_time="20:30",
            total_quantity=10,
            remaining_quantity=4,
            refill_threshold=5,
            refill_reminder_sent=False,
            start_date=date.today(),
            end_date=date.today() + timedelta(days=5),
            is_active=True,
        )
        db.session.add(sched)
        db.session.commit()

        all_doses = sync_daily_doses_for_user(patient.id)
        doses = [d for d in all_doses if d.schedule_id == sched.id]
        assert len(doses) == 3

        # 1. Trigger Morning reminder (08:05)
        morning_dt = datetime.combine(date.today(), datetime.strptime("08:05", "%H:%M").time())
        check_scheduled_reminders_job(test_app, reference_now=morning_dt)

        # 2. Mark morning dose TAKEN -> decrements remaining_quantity below threshold -> Refill reminder
        morning_dose = [d for d in doses if d.time_of_day == "morning"][0]
        res_taken, code = record_dose_action(morning_dose.id, patient.id, "TAKEN")
        assert code == 200
        assert res_taken["is_refill_needed"] is True

        # 3. Afternoon & Night overdue at 23:00 -> Missed reminder triggered
        late_dt = datetime.combine(date.today(), datetime.strptime("23:00", "%H:%M").time())
        check_scheduled_reminders_job(test_app, reference_now=late_dt)

        ev_types = {e.event_type for e in NotificationEvent.query.filter_by(user_id=patient.id).all()}
        assert "MEDICINE_REMINDER_MORNING" in ev_types
        assert "MEDICINE_REFILL_REMINDER" in ev_types
        assert "MEDICINE_REMINDER_MISSED" in ev_types


def test_order_pharmacy_and_delivery_notifications(client, test_app):
    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        pharmacist = User.query.filter_by(role="pharmacy_staff").first()
        rider = User.query.filter_by(role="delivery_operator").first()
        prod = Product.query.filter_by(is_prescription_required=False).first()
        inv = PharmacyInventory.query.filter_by(product_id=prod.id).first()
        patient_id = patient.id
        pharmacist_id = pharmacist.id
        rider_id = rider.id
        prod_id = prod.id
        pharmacy_id = inv.pharmacy_id

    # 1. Add OTC item & Place order (COD)
    with client.session_transaction() as sess:
        sess["user_id"] = patient_id
        sess["user_role"] = "patient"

    assert client.post("/api/cart/clear").status_code == 200
    r_add = client.post("/api/cart/add", json={
        "product_id": prod_id,
        "pharmacy_id": pharmacy_id,
        "quantity": 1,
    })
    assert r_add.status_code == 200

    res_checkout = client.post(
        "/api/checkout",
        json={
            "payment_method": "COD",
            "recipient_name": "Test Patient",
            "recipient_phone": "9876543210",
            "delivery_address": "Sevoke Road, Siliguri",
            "locality": "Sevoke Road",
        },
    )
    assert res_checkout.status_code == 201
    order_number = res_checkout.get_json()["order_number"]

    with test_app.app_context():
        ord_obj = Order.query.filter_by(order_number=order_number).first()
        order_id = ord_obj.id

    # 2. Pharmacy actions: accept -> preparing -> ready_pickup
    with client.session_transaction() as sess:
        sess["user_id"] = pharmacist_id
        sess["user_role"] = "pharmacy_staff"

    for action in ("accept", "preparing", "ready_pickup"):
        r_act = client.post(f"/api/pharmacy/order/{order_id}/action", json={"action": action})
        assert r_act.status_code == 200

    # 3. Delivery actions: PICKED_UP -> OUT_FOR_DELIVERY -> DELIVERED
    with test_app.app_context():
        da = DeliveryAssignment.query.filter_by(order_id=order_id).first()
        if not da:
            da = DeliveryAssignment(
                order_id=order_id,
                operator_id=rider_id,
                rider_name="Siliguri Express Rider",
                pickup_address="Siliguri Pharmacy",
                delivery_address="Sevoke Road, Siliguri",
                status="ASSIGNED",
            )
            db.session.add(da)
            db.session.commit()
        da_id = da.id

    with client.session_transaction() as sess:
        sess["user_id"] = rider_id
        sess["user_role"] = "delivery_operator"

    for st in ("PICKED_UP", "OUT_FOR_DELIVERY", "DELIVERED"):
        r_del = client.post(f"/api/delivery/{da_id}/update-status", json={"status": st})
        assert r_del.status_code == 200

    with test_app.app_context():
        ev_types = {e.event_type for e in NotificationEvent.query.filter_by(user_id=patient_id).all()}
        for expected in (
            "ORDER_PLACED",
            "ORDER_ACCEPTED",
            "ORDER_PREPARING",
            "ORDER_DISPATCHED",
            "DELIVERY_PARTNER_ASSIGNED",
            "ORDER_OUT_FOR_DELIVERY",
            "ORDER_DELIVERED",
        ):
            assert expected in ev_types, f"Missing event {expected}"


def test_report_notification_strips_phi(test_app):
    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        # Attempt to pass raw diagnostic PHI inside variables
        res = dispatch_notification_event(
            event_type="REPORT_ANALYSIS_COMPLETED",
            user_id=patient.id,
            event_key="REPORT_PHI_TEST:1",
            variables={
                "patient_name": patient.name,
                "report_title": "Confidential Hemoglobin 6.1 Critical",
                "findings": "Severe anemia detected",
                "values": "HbA1c 11.2%",
            },
            link_url="/health-hub?tab=reports",
        )
        assert res["success"] is True

        wa_log = MessageLog.query.filter_by(
            user_id=patient.id, event_type="REPORT_ANALYSIS_COMPLETED", channel="WHATSAPP"
        ).first()
        assert wa_log is not None
        # Verify NO diagnostic details or numbers appear in WhatsApp message preview
        preview = wa_log.message_preview
        assert "6.1" not in preview
        assert "Severe anemia" not in preview
        assert "HbA1c" not in preview
        assert "/health-hub?tab=reports" in preview


def test_whatsapp_failure_triggers_sms_fallback_and_duplicate_blocked(test_app):
    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()

        def failing_wa(phone, template_name, variables=None, fallback_text=""):
            return {"success": False, "status": "FAILED", "provider": "meta_cloud", "error": "Simulated WA outage"}

        def ok_sms(phone, message_text):
            return {"success": True, "status": "SENT", "provider": "twilio_sms", "provider_message_id": "SM_FALLBACK_99"}

        first = dispatch_notification_event(
            event_type="PAYMENT_SUCCESS",
            user_id=patient.id,
            event_key="FALLBACK_DEDUP_KEY:100",
            variables={"ref": "ORD-100", "amount": "450.00"},
            wa_sender=failing_wa,
            sms_sender=ok_sms,
        )
        assert first["success"] is True

        wa_failed = MessageLog.query.filter_by(event_type="PAYMENT_SUCCESS", channel="WHATSAPP").first()
        sms_fallback = MessageLog.query.filter_by(event_type="PAYMENT_SUCCESS", channel="SMS").first()
        assert wa_failed.delivery_status == "FAILED"
        assert sms_fallback.delivery_status == "SENT"
        assert "FALLBACK_FROM_WHATSAPP" in sms_fallback.template_name
        assert sms_fallback.provider_message_id == "SM_FALLBACK_99"

        # Duplicate event_key must be rejected cleanly without creating another event/log
        second = dispatch_notification_event(
            event_type="PAYMENT_SUCCESS",
            user_id=patient.id,
            event_key="FALLBACK_DEDUP_KEY:100",
            variables={"ref": "ORD-100", "amount": "450.00"},
            wa_sender=failing_wa,
            sms_sender=ok_sms,
        )
        assert second["deduplicated"] is True
        assert NotificationEvent.query.filter_by(event_key="FALLBACK_DEDUP_KEY:100").count() == 1


def test_opt_out_and_whatsapp_stop_webhook_signature(client, test_app, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "top-secret-hmac-key")
    monkeypatch.setenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "verify-123")

    # 1. GET hub challenge check
    r_get_bad = client.get("/api/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=999")
    assert r_get_bad.status_code == 403
    r_get_ok = client.get("/api/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=verify-123&hub.challenge=CHALLENGE_OK")
    assert r_get_ok.status_code == 200
    assert r_get_ok.get_data(as_text=True) == "CHALLENGE_OK"

    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        pref = NotificationPreference.query.filter_by(user_id=patient.id).first()
        pref.verified_phone = "+919876543210"
        pref.consent_given = True
        db.session.commit()
        patient_id = patient.id

    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {"from": "+919876543210", "text": {"body": "STOP"}}
                            ]
                        }
                    }
                ]
            }
        ]
    }
    raw_bytes = json.dumps(payload).encode("utf-8")

    # 2. Invalid signature must be rejected (403)
    r_bad_sig = client.post(
        "/api/webhooks/whatsapp",
        data=raw_bytes,
        content_type="application/json",
        headers={"X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert r_bad_sig.status_code == 403

    # 3. Valid HMAC signature honors STOP opt-out
    good_sig = "sha256=" + hmac.new(b"top-secret-hmac-key", raw_bytes, hashlib.sha256).hexdigest()
    r_ok_sig = client.post(
        "/api/webhooks/whatsapp",
        data=raw_bytes,
        content_type="application/json",
        headers={"X-Hub-Signature-256": good_sig},
    )
    assert r_ok_sig.status_code == 200
    assert r_ok_sig.get_json()["opt_outs_processed"] >= 1

    # 4. Subsequent notification dispatch must NOT send WhatsApp or SMS externally
    with test_app.app_context():
        pref_after = NotificationPreference.query.filter_by(user_id=patient_id).first()
        assert pref_after.consent_given is False
        dispatch_notification_event(
            event_type="ORDER_ACCEPTED",
            user_id=patient_id,
            event_key="POST_STOP_TEST:1",
            variables={"order_number": "ORD-STOP"},
        )
        assert MessageLog.query.filter_by(event_type="ORDER_ACCEPTED", channel="WHATSAPP", delivery_status="SENT").count() == 0
        assert MessageLog.query.filter_by(event_type="ORDER_ACCEPTED", channel="SMS", delivery_status="SENT").count() == 0


def test_patient_preferences_history_and_admin_rbac(client, test_app):
    with test_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        admin = User.query.filter_by(role="admin").first()
        patient_id = patient.id
        admin_id = admin.id

    # Patient access to Admin Notification APIs must be denied
    with client.session_transaction() as sess:
        sess["user_id"] = patient_id
        sess["user_role"] = "patient"

    assert client.get("/api/admin/notifications/summary").status_code in (302, 403)
    assert client.post("/api/admin/notifications/retry/1").status_code in (302, 403)

    # Patient preferences & history work for logged-in patient
    r_pref = client.post(
        "/api/notifications/preferences",
        json={"consent_given": True, "whatsapp_enabled": True, "verified_phone": "9876543210"},
    )
    assert r_pref.status_code == 200
    assert r_pref.get_json()["preferences"]["verified_phone"] == "+919876543210"

    with test_app.app_context():
        # Create a failed log to verify Admin retry
        fail_log = MessageLog(
            user_id=patient_id,
            recipient="+919876543210",
            channel="WHATSAPP",
            event_type="APPOINTMENT_BOOKED",
            message_preview="Retry test message",
            delivery_status="FAILED",
            error_details="Transient timeout",
        )
        db.session.add(fail_log)
        db.session.commit()
        fail_id = fail_log.id

    r_hist = client.get("/api/notifications/history")
    assert r_hist.status_code == 200
    assert len(r_hist.get_json()["logs"]) >= 1

    # Admin access succeeds and exposes no secrets
    with client.session_transaction() as sess:
        sess["user_id"] = admin_id
        sess["user_role"] = "admin"

    r_sum = client.get("/api/admin/notifications/summary")
    assert r_sum.status_code == 200
    summary_data = r_sum.get_json()
    assert summary_data["success"] is True
    assert "WHATSAPP_ACCESS_TOKEN" not in json.dumps(summary_data)
    assert "TWILIO_AUTH_TOKEN" not in json.dumps(summary_data)

    r_retry = client.post(f"/api/admin/notifications/retry/{fail_id}")
    assert r_retry.status_code == 200
    assert r_retry.get_json()["success"] is True

    with test_app.app_context():
        retried = db.session.get(MessageLog, fail_id)
        assert retried.delivery_status == "SENT"
        assert retried.retry_count == 1
        tpl = NotificationTemplate.query.first()
        tpl_id = tpl.id

    r_tpl = client.post(
        f"/api/admin/notifications/templates/{tpl_id}/update",
        json={"sms_template_text": "Updated MediNear SMS copy for {order_number}"},
    )
    assert r_tpl.status_code == 200
    assert "Updated MediNear SMS copy" in r_tpl.get_json()["template"]["sms_template_text"]
