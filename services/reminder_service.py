"""
MediNear AI 5.0 — Smart Medicine Reminder Service (services/reminder_service.py)
Manages medicine schedules, daily dose tracking, refill reminders, and APScheduler background jobs.
Supports morning, afternoon, and night timing slots, prescription-to-schedule conversion,
and adherence logging with safe server restart handling.
"""

import logging
from datetime import datetime, date, timedelta
from apscheduler.schedulers.background import BackgroundScheduler

from models import (
    db, User, MedicineSchedule, MedicineDoseLog, Notification,
    Prescription, get_utc_now
)
from services.notification_service import (
    dispatch_notification_event,
    check_appointment_reminders_job,
    retry_failed_notifications_job,
)

logger = logging.getLogger("medinear.reminders")

# Global BackgroundScheduler instance
scheduler = None

# -----------------------------------------------------------------------------
# 1. Daily Dose Synchronizer
# -----------------------------------------------------------------------------
def sync_daily_doses_for_user(user_id: int, target_date: date = None) -> list[MedicineDoseLog]:
    """
    Ensures dose logs exist for all active medicine schedules belonging to the user
    or user's family members for the target date.
    """
    check_date = target_date or date.today()
    active_schedules = MedicineSchedule.query.filter(
        MedicineSchedule.user_id == user_id,
        MedicineSchedule.is_active == True,
        MedicineSchedule.start_date <= check_date
    ).all()

    generated_doses = []
    for sched in active_schedules:
        # Check if schedule hasn't expired
        if sched.end_date and sched.end_date < check_date:
            sched.is_active = False
            continue

        # Morning slot
        if sched.schedule_morning:
            _get_or_create_dose(sched, check_date, "morning", sched.morning_time or "08:00", generated_doses)

        # Afternoon slot
        if sched.schedule_afternoon:
            _get_or_create_dose(sched, check_date, "afternoon", sched.afternoon_time or "13:00", generated_doses)

        # Night slot
        if sched.schedule_night:
            _get_or_create_dose(sched, check_date, "night", sched.night_time or "20:30", generated_doses)

    try:
        db.session.commit()
    except Exception as e:
        logger.error("Failed to commit daily doses sync: %s", e)
        db.session.rollback()

    # Return all doses for today
    schedule_ids = [s.id for s in active_schedules]
    return MedicineDoseLog.query.filter(
        MedicineDoseLog.schedule_id.in_(schedule_ids),
        MedicineDoseLog.dose_date == check_date
    ).order_by(MedicineDoseLog.scheduled_time.asc()).all()

def _get_or_create_dose(sched, dose_date, time_of_day, scheduled_time, accumulator):
    """Helper to atomically look up or create a dose log."""
    existing = MedicineDoseLog.query.filter_by(
        schedule_id=sched.id,
        dose_date=dose_date,
        time_of_day=time_of_day
    ).first()
    if not existing:
        new_dose = MedicineDoseLog(
            schedule_id=sched.id,
            dose_date=dose_date,
            time_of_day=time_of_day,
            scheduled_time=scheduled_time,
            status="PENDING"
        )
        db.session.add(new_dose)
        accumulator.append(new_dose)
    else:
        accumulator.append(existing)

# -----------------------------------------------------------------------------
# 2. Dose Status Updater & Refill Tracking
# -----------------------------------------------------------------------------
def record_dose_action(dose_id: int, user_id: int, action: str, notes: str = None) -> tuple[dict, int]:
    """
    Updates dose status (TAKEN, SKIPPED).
    When TAKEN, decrements remaining pills and evaluates refill threshold.
    """
    dose = db.session.get(MedicineDoseLog, dose_id)
    if not dose:
        return {"success": False, "message": "Dose record not found."}, 404

    schedule = dose.schedule
    if not schedule or schedule.user_id != user_id:
        return {"success": False, "message": "Unauthorized access to medication schedule."}, 403

    valid_actions = {"TAKEN", "SKIPPED", "PENDING"}
    act_upper = (action or "").upper()
    if act_upper not in valid_actions:
        return {"success": False, "message": f"Invalid action '{action}'. Must be TAKEN, SKIPPED, or PENDING."}, 400

    previous_status = dose.status
    dose.status = act_upper
    if act_upper == "TAKEN":
        dose.taken_at = get_utc_now()
        # Decrement remaining quantity if previously pending or skipped
        if previous_status != "TAKEN" and schedule.remaining_quantity and schedule.remaining_quantity > 0:
            schedule.remaining_quantity -= 1

            # Check refill threshold
            if schedule.remaining_quantity <= schedule.refill_threshold and not schedule.refill_reminder_sent:
                schedule.refill_reminder_sent = True
                db.session.flush()
                dispatch_notification_event(
                    event_type="MEDICINE_REFILL_REMINDER",
                    user_id=user_id,
                    event_key=f"REFILL:{schedule.id}:{date.today().isoformat()}",
                    variables={
                        "medicine_name": schedule.medicine_name,
                        "remaining_qty": schedule.remaining_quantity,
                    },
                    entity_type="MedicineSchedule",
                    entity_id=str(schedule.id),
                    link_url="/health-hub?tab=reminders",
                )

    elif act_upper in ["SKIPPED", "PENDING"]:
        dose.taken_at = None
        # Restore quantity if transitioning back from TAKEN
        if previous_status == "TAKEN":
            schedule.remaining_quantity = (schedule.remaining_quantity or 0) + 1

    if notes:
        dose.notes = notes.strip()

    db.session.commit()
    return {
        "success": True,
        "message": f"Dose marked as {act_upper}.",
        "dose": dose.to_dict(),
        "remaining_quantity": schedule.remaining_quantity,
        "is_refill_needed": schedule.is_refill_needed
    }, 200

# -----------------------------------------------------------------------------
# 3. Create Schedule from Prescription
# -----------------------------------------------------------------------------
def convert_prescription_to_schedule(
    user_id: int,
    prescription_id: int,
    medicine_name: str,
    dosage: str = "1 Tablet",
    instructions: str = "Take as prescribed",
    frequency_slots: list = None,
    total_quantity: int = 30,
    family_member_id: int = None
) -> tuple[dict, int]:
    """
    Seamlessly creates an active MedicineSchedule derived from an authorized prescription.
    """
    presc = db.session.get(Prescription, prescription_id)
    if not presc or presc.user_id != user_id:
        return {"success": False, "message": "Authorized prescription record not found."}, 404

    slots = frequency_slots or ["morning", "night"]
    morning = "morning" in slots
    afternoon = "afternoon" in slots
    night = "night" in slots

    new_sched = MedicineSchedule(
        user_id=user_id,
        family_member_id=family_member_id or presc.family_member_id,
        prescription_id=presc.id,
        medicine_name=medicine_name.strip(),
        dosage=dosage.strip(),
        instructions=instructions.strip(),
        start_date=date.today(),
        end_date=date.today() + timedelta(days=30),
        schedule_morning=morning,
        schedule_afternoon=afternoon,
        schedule_night=night,
        total_quantity=total_quantity,
        remaining_quantity=total_quantity,
        refill_threshold=max(5, int(total_quantity * 0.2)),
        is_active=True
    )
    db.session.add(new_sched)
    db.session.commit()

    # Generate doses immediately for today
    sync_daily_doses_for_user(user_id)

    return {
        "success": True,
        "message": f"Medication schedule for '{medicine_name}' created from prescription.",
        "schedule": new_sched.to_dict()
    }, 201

# -----------------------------------------------------------------------------
# 4. APScheduler Background Reminder Daemon
# -----------------------------------------------------------------------------
def check_scheduled_reminders_job(app, reference_now: datetime | None = None):
    """
    Background worker invoked periodically by APScheduler:
    - Scans today's pending doses
    - Creates in-app Notification alerts for users when medicine time arrives
    - Marks doses overdue by >2 hours as MISSED
    """
    with app.app_context():
        try:
            now_dt = reference_now or datetime.now()
            today_date = now_dt.date()
            current_time_str = now_dt.strftime("%H:%M")

            # Fetch pending doses for today
            pending_doses = MedicineDoseLog.query.filter_by(
                dose_date=today_date,
                status="PENDING"
            ).all()

            for dose in pending_doses:
                sched = dose.schedule
                if not sched or not sched.is_active:
                    continue

                sched_time = dose.scheduled_time or "08:00"
                try:
                    sched_hour, sched_min = map(int, sched_time.split(":"))
                    dose_dt = datetime(now_dt.year, now_dt.month, now_dt.day, sched_hour, sched_min)
                except Exception:
                    continue

                time_diff = (now_dt - dose_dt).total_seconds() / 60.0

                # 1. Due within current window (0 to 15 mins past schedule)
                slot_key = (dose.time_of_day or "morning").lower()
                event_map = {
                    "morning": "MEDICINE_REMINDER_MORNING",
                    "afternoon": "MEDICINE_REMINDER_AFTERNOON",
                    "night": "MEDICINE_REMINDER_NIGHT",
                }
                if 0 <= time_diff <= 15:
                    dispatch_notification_event(
                        event_type=event_map.get(slot_key, "MEDICINE_REMINDER_MORNING"),
                        user_id=sched.user_id,
                        event_key=f"DOSE_REM:{dose.id}:{today_date.isoformat()}:{slot_key}",
                        variables={
                            "medicine_name": sched.medicine_name,
                            "dosage": sched.dosage,
                            "time_slot": dose.scheduled_time or "08:00",
                        },
                        entity_type="MedicineDoseLog",
                        entity_id=str(dose.id),
                        link_url="/health-hub?tab=reminders",
                    )

                # 2. Overdue by more than 120 minutes: Auto-flag as MISSED & notify
                elif time_diff > 120:
                    dose.status = "MISSED"
                    db.session.commit()
                    dispatch_notification_event(
                        event_type="MEDICINE_REMINDER_MISSED",
                        user_id=sched.user_id,
                        event_key=f"DOSE_MISSED:{dose.id}:{today_date.isoformat()}",
                        variables={
                            "medicine_name": sched.medicine_name,
                            "dosage": sched.dosage,
                            "time_slot": dose.scheduled_time or "08:00",
                        },
                        entity_type="MedicineDoseLog",
                        entity_id=str(dose.id),
                        link_url="/health-hub?tab=reminders",
                    )

        except Exception as e:
            logger.error("Error during scheduled reminders check: %s", e)
            try:
                db.session.rollback()
            except Exception:
                pass

def init_scheduler(app):
    """Initializes and launches APScheduler safely without duplicates."""
    global scheduler
    if scheduler and scheduler.running:
        return scheduler

    try:
        scheduler = BackgroundScheduler(daemon=True)
        scheduler.add_job(
            func=check_scheduled_reminders_job,
            args=[app],
            trigger="interval",
            minutes=2,
            id="medicine_reminders_sync_job",
            replace_existing=True
        )
        scheduler.add_job(
            func=check_appointment_reminders_job,
            args=[app],
            trigger="interval",
            minutes=15,
            id="appointment_reminders_sync_job",
            replace_existing=True
        )
        scheduler.add_job(
            func=retry_failed_notifications_job,
            args=[app],
            trigger="interval",
            minutes=5,
            id="notification_retry_sync_job",
            replace_existing=True
        )
        scheduler.start()
        logger.info("APScheduler initialized: medicine, appointment & notification retry jobs active.")
        return scheduler
    except Exception as e:
        logger.warning("Could not launch APScheduler background job: %s", e)
        return None

