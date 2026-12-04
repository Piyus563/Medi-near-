"""
MediNear AI 2.0 — Smart Health Timeline & AI Report Comparison Service (timeline_service.py)
Aggregates longitudinal health records into a unified chronological timeline and provides
deep multi-report comparative biomarker trend analysis with Chart.js visualizations.
"""

import json
import logging
from datetime import datetime, timedelta

from models import (
    db, get_utc_now, User, FamilyMember, MedicalReport, MedicalReportResult,
    Prescription, ScannedPrescription, MedicineSchedule, MedicineDoseLog,
    Appointment, ConsultationSession, HealthTimelineEvent, HealthMeasurement,
    EmergencySOSLog
)

logger = logging.getLogger("medinear.timeline")

# Standard Clinical Reference Ranges for Vital Measurements
VITAL_REFERENCE_RANGES = {
    "blood pressure systolic": {"low": 90.0, "high": 120.0, "unit": "mmHg"},
    "blood pressure diastolic": {"low": 60.0, "high": 80.0, "unit": "mmHg"},
    "fasting glucose": {"low": 70.0, "high": 100.0, "unit": "mg/dL"},
    "postprandial glucose": {"low": 70.0, "high": 140.0, "unit": "mg/dL"},
    "random glucose": {"low": 70.0, "high": 140.0, "unit": "mg/dL"},
    "heart rate": {"low": 60.0, "high": 100.0, "unit": "bpm"},
    "pulse": {"low": 60.0, "high": 100.0, "unit": "bpm"},
    "spo2": {"low": 95.0, "high": 100.0, "unit": "%"},
    "oxygen saturation": {"low": 95.0, "high": 100.0, "unit": "%"},
    "body temperature": {"low": 97.0, "high": 99.0, "unit": "°F"},
    "hemoglobin": {"low": 12.0, "high": 16.0, "unit": "g/dL"},
    "weight": {"low": None, "high": None, "unit": "kg"},
}

# -----------------------------------------------------------------------------
# 1. Unified Timeline Aggregator
# -----------------------------------------------------------------------------
def get_patient_health_timeline(user_id: int, family_member_id: int = None, filter_range: str = "all", category: str = "all") -> dict:
    """
    Consolidates reports, prescriptions, appointments, medicine schedules,
    vital measurements, symptoms, and emergency events into a chronological timeline.
    """
    now = datetime.now()
    start_date = None

    if filter_range == "daily":
        start_date = now - timedelta(days=1)
    elif filter_range == "weekly":
        start_date = now - timedelta(days=7)
    elif filter_range == "monthly":
        start_date = now - timedelta(days=30)
    elif filter_range == "yearly":
        start_date = now - timedelta(days=365)

    events = []

    # 1. Custom Timeline Events & Symptoms
    if category in ["all", "symptoms", "notes"]:
        q_events = HealthTimelineEvent.query.filter_by(user_id=user_id)
        if family_member_id:
            q_events = q_events.filter_by(family_member_id=family_member_id)
        if start_date:
            q_events = q_events.filter(HealthTimelineEvent.event_date >= start_date)

        for ev in q_events.all():
            events.append({
                "type": ev.event_type,
                "category": "symptoms" if ev.event_type == "SYMPTOM" else "notes",
                "title": ev.title,
                "description": ev.description,
                "date": ev.event_date,
                "severity": ev.severity,
                "metadata": json.loads(ev.metadata_json) if ev.metadata_json else {},
                "icon": "bi-journal-medical" if ev.event_type == "NOTE" else "bi-activity"
            })

    # 2. Medical Reports
    if category in ["all", "reports"]:
        q_rep = MedicalReport.query.filter_by(user_id=user_id)
        if family_member_id:
            q_rep = q_rep.filter_by(family_member_id=family_member_id)
        if start_date:
            q_rep = q_rep.filter(MedicalReport.created_at >= start_date)

        for rep in q_rep.all():
            events.append({
                "type": "REPORT",
                "category": "reports",
                "title": rep.report_title or "Laboratory Diagnostic Report",
                "description": f"{rep.report_type} • {len(rep.results)} Biomarkers analyzed ({rep.abnormal_count} flagged)",
                "date": rep.created_at,
                "severity": "CRITICAL" if rep.abnormal_count > 2 else ("ATTENTION" if rep.abnormal_count > 0 else "NORMAL"),
                "metadata": {
                    "report_id": rep.id,
                    "abnormal_count": rep.abnormal_count,
                    "summary": rep.ai_summary[:180] + "..." if rep.ai_summary else ""
                },
                "icon": "bi-file-earmark-medical-fill"
            })

    # 3. Scanned & Uploaded Prescriptions
    if category in ["all", "prescriptions"]:
        q_scan_rx = ScannedPrescription.query.filter_by(user_id=user_id)
        if family_member_id:
            q_scan_rx = q_scan_rx.filter_by(family_member_id=family_member_id)
        if start_date:
            q_scan_rx = q_scan_rx.filter(ScannedPrescription.created_at >= start_date)

        for rx in q_scan_rx.all():
            events.append({
                "type": "PRESCRIPTION",
                "category": "prescriptions",
                "title": f"Prescription: {rx.doctor_detected or 'Physician Consultation'}",
                "description": f"Extracted {len(rx.medicines)} medications • Clinic: {rx.clinic_detected or 'Siliguri Clinic'}",
                "date": rx.created_at,
                "severity": "NORMAL",
                "metadata": {
                    "prescription_id": rx.id,
                    "medicines_count": len(rx.medicines),
                    "status": rx.status
                },
                "icon": "bi-receipt-cutoff"
            })

    # 4. Doctor Appointments & Video Consultations
    if category in ["all", "appointments"]:
        q_appt = Appointment.query.filter_by(user_id=user_id)
        if family_member_id:
            q_appt = q_appt.filter_by(family_member_id=family_member_id)
        if start_date:
            q_appt = q_appt.filter(Appointment.created_at >= start_date)

        for appt in q_appt.all():
            doc_name = appt.doctor.name if appt.doctor else "Medical Specialist"
            events.append({
                "type": "APPOINTMENT",
                "category": "appointments",
                "title": f"Consultation with {doc_name}",
                "description": f"Specialty: {appt.doctor.specialty if appt.doctor else 'Healthcare'} • Status: {appt.status}",
                "date": appt.created_at,
                "severity": "SUCCESS" if appt.status in ["COMPLETED", "CONFIRMED"] else "NORMAL",
                "metadata": {
                    "appointment_id": appt.id,
                    "date": appt.appointment_date,
                    "time": appt.appointment_time
                },
                "icon": "bi-calendar2-check-fill"
            })

    # 5. Health Measurements & Vitals
    if category in ["all", "vitals"]:
        q_vit = HealthMeasurement.query.filter_by(user_id=user_id)
        if family_member_id:
            q_vit = q_vit.filter_by(family_member_id=family_member_id)
        if start_date:
            q_vit = q_vit.filter(HealthMeasurement.recorded_at >= start_date)

        for vit in q_vit.all():
            events.append({
                "type": "VITAL",
                "category": "vitals",
                "title": f"Logged {vit.parameter_name}: {vit.value} {vit.unit}",
                "description": f"Status: {vit.status} (Ref: {vit.reference_low or '--'} - {vit.reference_high or '--'} {vit.unit})",
                "date": vit.recorded_at,
                "severity": "CRITICAL" if vit.status == "CRITICAL" else ("ATTENTION" if vit.status in ["HIGH", "LOW"] else "NORMAL"),
                "metadata": {
                    "measurement_id": vit.id,
                    "parameter": vit.parameter_name,
                    "value": vit.value,
                    "unit": vit.unit,
                    "status": vit.status
                },
                "icon": "bi-heart-pulse-fill"
            })

    # 6. Emergency SOS Triggers
    if category in ["all", "sos"]:
        q_sos = EmergencySOSLog.query.filter_by(user_id=user_id)
        if start_date:
            q_sos = q_sos.filter(EmergencySOSLog.triggered_at >= start_date)

        for sos in q_sos.all():
            events.append({
                "type": "SOS",
                "category": "sos",
                "title": "Emergency SOS Triggered",
                "description": f"Location: {sos.resolved_locality} • Status: {sos.status} ({'Simulation' if sos.is_simulation else 'Live'})",
                "date": sos.triggered_at,
                "severity": "CRITICAL",
                "metadata": {
                    "sos_id": sos.id,
                    "locality": sos.resolved_locality
                },
                "icon": "bi-exclamation-octagon-fill"
            })

    # Sort all events chronologically (newest first)
    events.sort(key=lambda e: e["date"] if e["date"] else datetime.min, reverse=True)

    # Format dates for presentation
    formatted_events = []
    for ev in events:
        d = ev["date"]
        formatted_events.append({
            "type": ev["type"],
            "category": ev["category"],
            "title": ev["title"],
            "description": ev["description"],
            "date_display": d.strftime("%d %b %Y, %I:%M %p") if d else "--",
            "date_iso": d.isoformat() if d else "",
            "severity": ev["severity"],
            "metadata": ev["metadata"],
            "icon": ev["icon"]
        })

    return {
        "success": True,
        "total_events": len(formatted_events),
        "filter_range": filter_range,
        "category": category,
        "events": formatted_events
    }

# -----------------------------------------------------------------------------
# 2. Record Health Measurement (Vitals)
# -----------------------------------------------------------------------------
def log_health_vital(user_id: int, parameter_name: str, value: float, unit: str = None, notes: str = None, family_member_id: int = None) -> tuple[dict, int]:
    """Logs a numeric vital sign, evaluates against reference ranges, and adds to timeline."""
    if not parameter_name or value is None:
        return {"success": False, "message": "Parameter name and numeric value are required."}, 400

    clean_param = parameter_name.strip()
    param_key = clean_param.lower()

    ref = VITAL_REFERENCE_RANGES.get(param_key, {"low": None, "high": None, "unit": unit or ""})
    ref_low = ref.get("low")
    ref_high = ref.get("high")
    assigned_unit = unit or ref.get("unit") or ""

    status = "NORMAL"
    if ref_low is not None and value < ref_low:
        status = "LOW"
    elif ref_high is not None and value > ref_high:
        status = "HIGH"

    # Extreme critical alerts
    if param_key in ["blood pressure systolic"] and (value > 180 or value < 70):
        status = "CRITICAL"
    elif param_key in ["spo2", "oxygen saturation"] and value < 90:
        status = "CRITICAL"
    elif param_key in ["fasting glucose", "random glucose"] and (value > 300 or value < 50):
        status = "CRITICAL"

    measurement = HealthMeasurement(
        user_id=user_id,
        family_member_id=family_member_id,
        parameter_name=clean_param,
        value=float(value),
        unit=assigned_unit,
        reference_low=ref_low,
        reference_high=ref_high,
        status=status,
        notes=notes
    )
    db.session.add(measurement)

    # Also log to timeline events
    timeline_ev = HealthTimelineEvent(
        user_id=user_id,
        family_member_id=family_member_id,
        event_type="VITAL",
        title=f"Logged {clean_param}: {value} {assigned_unit}",
        description=f"Status: {status} • Ref: {ref_low or '--'} - {ref_high or '--'} {assigned_unit}",
        severity="CRITICAL" if status == "CRITICAL" else ("ATTENTION" if status in ["HIGH", "LOW"] else "NORMAL"),
        metadata_json=json.dumps({"parameter": clean_param, "value": value, "unit": assigned_unit, "status": status})
    )
    db.session.add(timeline_ev)
    db.session.commit()

    return {
        "success": True,
        "message": f"Successfully recorded {clean_param} ({value} {assigned_unit}) as {status}.",
        "measurement": measurement.to_dict()
    }, 201

# -----------------------------------------------------------------------------
# 3. AI Multi-Report Comparative Biomarker Analyzer
# -----------------------------------------------------------------------------
def compare_medical_reports(user_id: int, report_id_1: int, report_id_2: int) -> tuple[dict, int]:
    """
    Compares two medical reports parameter-by-parameter, computes delta, percentage change,
    determines trend direction, evaluates normal ranges, and provides explainable synthesis.
    """
    rep1 = MedicalReport.query.filter_by(id=report_id_1, user_id=user_id).first()
    rep2 = MedicalReport.query.filter_by(id=report_id_2, user_id=user_id).first()

    if not rep1 or not rep2:
        return {"success": False, "message": "One or both selected reports not found or unauthorized."}, 404

    # Ensure chronological order (rep_earlier is earlier, rep_latest is more recent)
    if rep1.created_at > rep2.created_at:
        earlier, latest = rep2, rep1
    else:
        earlier, latest = rep1, rep2

    earlier_results = {r.test_name.strip().lower(): r for r in earlier.results}
    latest_results = {r.test_name.strip().lower(): r for r in latest.results}

    all_keys = set(earlier_results.keys()).union(set(latest_results.keys()))
    comparisons = []
    chart_labels = []
    chart_earlier_values = []
    chart_latest_values = []

    for key in sorted(all_keys):
        r_old = earlier_results.get(key)
        r_new = latest_results.get(key)

        test_display = (r_new.test_name if r_new else r_old.test_name).title()
        val_old = r_old.numeric_value if r_old else None
        val_new = r_new.numeric_value if r_new else None
        unit = (r_new.unit if r_new else r_old.unit) or ""
        ref_text = (r_new.reference_range_raw if r_new else r_old.reference_range_raw) or ""

        delta = None
        pct_change = None
        trend = "STABLE"

        if val_old is not None and val_new is not None:
            delta = round(val_new - val_old, 2)
            if val_old != 0:
                pct_change = round(((val_new - val_old) / val_old) * 100.0, 1)

            if delta > 0.05:
                trend = "INCREASED"
            elif delta < -0.05:
                trend = "DECREASED"
            else:
                trend = "STABLE"

            # Add to chart data
            chart_labels.append(test_display)
            chart_earlier_values.append(val_old)
            chart_latest_values.append(val_new)

        status_old = r_old.status if r_old else "--"
        status_new = r_new.status if r_new else "--"

        # Plain language trend insight
        insight = generate_biomarker_insight(test_display, val_old, val_new, unit, status_old, status_new, delta)

        comparisons.append({
            "test_name": test_display,
            "unit": unit,
            "reference_range": ref_text,
            "earlier_value": val_old,
            "earlier_status": status_old,
            "latest_value": val_new,
            "latest_status": status_new,
            "delta": delta,
            "percentage_change": pct_change,
            "trend": trend,
            "insight": insight
        })

    # Overall Summary Narrative
    summary_text = (
        f"Comparative longitudinal analysis between Report from {earlier.created_at.strftime('%d %b %Y')} "
        f"and Report from {latest.created_at.strftime('%d %b %Y')}. "
        f"Analyzed {len(comparisons)} biomarker parameters. "
        f"{sum(1 for c in comparisons if c['latest_status'] == 'NORMAL')} parameters are currently within normal lab ranges, "
        f"while {sum(1 for c in comparisons if c['latest_status'] in ['HIGH', 'LOW', 'CRITICAL'])} require clinical attention."
    )

    return {
        "success": True,
        "earlier_report": {
            "id": earlier.id,
            "title": earlier.report_title,
            "date": earlier.created_at.strftime("%d %b %Y")
        },
        "latest_report": {
            "id": latest.id,
            "title": latest.report_title,
            "date": latest.created_at.strftime("%d %b %Y")
        },
        "comparisons": comparisons,
        "summary": summary_text,
        "chart_data": {
            "labels": chart_labels,
            "earlier_values": chart_earlier_values,
            "latest_values": chart_latest_values,
            "earlier_label": f"Earlier ({earlier.created_at.strftime('%b %Y')})",
            "latest_label": f"Latest ({latest.created_at.strftime('%b %Y')})"
        },
        "medical_disclaimer": "This longitudinal comparison is for educational visualization only and does not constitute a clinical diagnosis or disease resolution declaration. Please review all lab trend variations with your consulting doctor."
    }, 200


def generate_biomarker_insight(test_name: str, val_old, val_new, unit: str, status_old: str, status_new: str, delta) -> str:
    """Generates simple, reassuring plain-language explanations of biomarker deltas."""
    if val_old is None:
        return f"Newly analyzed in latest report at {val_new} {unit} ({status_new})."
    if val_new is None:
        return f"Present in earlier report ({val_old} {unit}) but not tested in latest report."

    sign = "+" if delta > 0 else ""
    if status_old != "NORMAL" and status_new == "NORMAL":
        return f"{test_name} moved from {status_old} ({val_old}) into healthy normal range ({val_new} {unit}, {sign}{delta}). Positive progression."
    elif status_old == "NORMAL" and status_new != "NORMAL":
        return f"{test_name} changed from normal to {status_new} ({sign}{delta} {unit}). Recommend doctor review."
    elif status_new == "CRITICAL":
        return f"{test_name} is in critical zone ({val_new} {unit}). Immediate physician consultation advised."
    elif abs(delta or 0) < 0.1:
        return f"{test_name} is stable with minimal variation ({val_old} → {val_new} {unit})."
    else:
        return f"{test_name} shifted by {sign}{delta} {unit} from {val_old} to {val_new} ({status_new})."
