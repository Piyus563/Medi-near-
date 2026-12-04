"""
MediNear AI 2.0 — Preventive Health & Wellness Service (wellness_service.py)
Tracks daily preventative habits: hydration, sleep, exercise, medicine adherence,
transparent explainable wellness score, and preventative clinical checkup reminders.
"""

import logging
from datetime import datetime, date, timedelta

from models import (
    db, get_utc_now, User, WellnessDailyLog, PreventiveScreening,
    MedicineSchedule, MedicineDoseLog
)

logger = logging.getLogger("medinear.wellness")

DEFAULT_SCREENINGS = [
    {
        "name": "Comprehensive Annual Blood Profile (CBC, Lipid, LFT, KFT)",
        "category": "Pathology Diagnostics",
        "frequency_months": 12,
        "due_offset_days": 30
    },
    {
        "name": "Fasting Blood Sugar & HbA1c Diabetes Screening",
        "category": "Metabolic Wellness",
        "frequency_months": 6,
        "due_offset_days": 15
    },
    {
        "name": "Annual Dental Examination & Scaling Checkup",
        "category": "Dental Care",
        "frequency_months": 12,
        "due_offset_days": 60
    },
    {
        "name": "Comprehensive Vision & Eye Health Assessment",
        "category": "Ophthalmology",
        "frequency_months": 12,
        "due_offset_days": 90
    },
    {
        "name": "Cardiovascular Screening & Blood Pressure Evaluation",
        "category": "Cardiology",
        "frequency_months": 6,
        "due_offset_days": 20
    }
]

# -----------------------------------------------------------------------------
# 1. Daily Wellness Tracker & Explainable Score
# -----------------------------------------------------------------------------
def get_or_create_today_wellness(user_id: int) -> WellnessDailyLog:
    """Retrieves or creates today's wellness log for the patient."""
    today = datetime.now().date()
    log = WellnessDailyLog.query.filter_by(user_id=user_id, log_date=today).first()
    if not log:
        log = WellnessDailyLog(
            user_id=user_id,
            log_date=today,
            water_intake_ml=750,
            sleep_hours=7.0,
            activity_minutes=30,
            steps_count=4200,
            mood="Good"
        )
        adherence = calculate_today_adherence(user_id, today)
        log.calculate_score(adherence)
        db.session.add(log)
        db.session.commit()
    return log


def calculate_today_adherence(user_id: int, log_date: date) -> float:
    """Calculates medicine adherence percentage for today."""
    schedules = MedicineSchedule.query.filter_by(user_id=user_id, is_active=True).all()
    if not schedules:
        return 100.0  # No medicines scheduled means 100% adherence
    sched_ids = [s.id for s in schedules]
    doses = MedicineDoseLog.query.filter(MedicineDoseLog.schedule_id.in_(sched_ids), MedicineDoseLog.dose_date == log_date).all()
    if not doses:
        return 100.0
    taken = sum(1 for d in doses if d.status == "TAKEN")
    return round((taken / len(doses)) * 100.0, 1)


def update_wellness_log(user_id: int, water_delta_ml: int = None, sleep_hours: float = None, activity_minutes: int = None, steps: int = None, mood: str = None, notes: str = None) -> tuple[dict, int]:
    """Updates today's wellness habits and recalculates the explainable score."""
    log = get_or_create_today_wellness(user_id)

    if water_delta_ml is not None:
        log.water_intake_ml = max(0, log.water_intake_ml + water_delta_ml)
    if sleep_hours is not None:
        log.sleep_hours = max(0.0, min(16.0, float(sleep_hours)))
    if activity_minutes is not None:
        log.activity_minutes = max(0, min(360, int(activity_minutes)))
    if steps is not None:
        log.steps_count = max(0, int(steps))
    if mood:
        log.mood = mood.strip()
    if notes is not None:
        log.notes = notes.strip()

    adherence = calculate_today_adherence(user_id, log.log_date)
    new_score = log.calculate_score(adherence)
    db.session.commit()

    # Breakdown components for transparent explainability
    water_pts = min(25, int((log.water_intake_ml / 2500.0) * 25))
    sleep_pts = 25 if (7.0 <= log.sleep_hours <= 9.0) else (18 if (6.0 <= log.sleep_hours <= 10.0) else 12)
    act_pts = min(25, int((log.activity_minutes / 45.0) * 25))
    adh_pts = int((adherence / 100.0) * 25)

    return {
        "success": True,
        "message": "Wellness habits updated successfully!",
        "wellness": log.to_dict(),
        "score_breakdown": {
            "total_score": new_score,
            "hydration_score": water_pts,
            "sleep_score": sleep_pts,
            "activity_score": act_pts,
            "adherence_score": adh_pts,
            "formula_explanation": "Score is computed as: Water (25 pts max) + Sleep (25 pts max) + Physical Activity (25 pts max) + Medicine Adherence (25 pts max). Fully transparent and non-diagnostic."
        }
    }, 200

# -----------------------------------------------------------------------------
# 2. Preventive Screening Schedule
# -----------------------------------------------------------------------------
def get_user_preventive_screenings(user_id: int) -> list[dict]:
    """Returns patient's preventative screening checklist, auto-seeding defaults if empty."""
    screenings = PreventiveScreening.query.filter_by(user_id=user_id).order_by(PreventiveScreening.next_due.asc()).all()

    if not screenings:
        today = datetime.now().date()
        for s in DEFAULT_SCREENINGS:
            rec = PreventiveScreening(
                user_id=user_id,
                screening_name=s["name"],
                category=s["category"],
                frequency_months=s["frequency_months"],
                next_due=today + timedelta(days=s["due_offset_days"]),
                status="PENDING"
            )
            db.session.add(rec)
        db.session.commit()
        screenings = PreventiveScreening.query.filter_by(user_id=user_id).order_by(PreventiveScreening.next_due.asc()).all()

    return [s.to_dict() for s in screenings]


def mark_screening_completed(user_id: int, screening_id: int) -> tuple[dict, int]:
    """Marks a preventative checkup as completed and schedules the next recurrence."""
    screening = PreventiveScreening.query.filter_by(id=screening_id, user_id=user_id).first()
    if not screening:
        return {"success": False, "message": "Screening not found."}, 404

    today = datetime.now().date()
    screening.last_completed = today
    screening.status = "COMPLETED"
    months = screening.frequency_months or 12
    screening.next_due = today + timedelta(days=months * 30)

    db.session.commit()
    return {
        "success": True,
        "message": f"Marked '{screening.screening_name}' as completed! Next screening scheduled for {screening.next_due.strftime('%d %b %Y')}.",
        "screening": screening.to_dict()
    }, 200
