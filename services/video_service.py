"""
MediNear AI 5.0 — Video Consultation Service (services/video_service.py)
Orchestrates secure doctor-patient telehealth sessions, WebRTC peer signaling,
room access control, STUN configuration, and post-consultation digital prescriptions.
"""

import os
import uuid
import json
import logging
from datetime import datetime, timedelta

from flask import request, session
from flask_socketio import emit, join_room, leave_room

from models import (
    db, User, Doctor, Appointment, ConsultationSession,
    ConsultationParticipant, Prescription, Notification, get_utc_now
)

logger = logging.getLogger("medinear.video")

# Public STUN Server Configuration for WebRTC ICE traversal
DEFAULT_ICE_SERVERS = [
    {"urls": "stun:stun.l.google.com:19302"},
    {"urls": "stun:stun1.l.google.com:19302"},
    {"urls": "stun:stun2.l.google.com:19302"},
    {"urls": "stun:stun3.l.google.com:19302"},
    {"urls": "stun:stun4.l.google.com:19302"}
]

# Fallback in-memory HTTP signaling queue: room_id -> list of signal messages
HTTP_SIGNALING_BUFFER = {}

# -----------------------------------------------------------------------------
# 1. Session Creation & Access Verification
# -----------------------------------------------------------------------------
def create_consultation_session(
    doctor_id: int,
    patient_user_id: int,
    appointment_id: int = None,
    family_member_id: int = None,
    scheduled_time: datetime = None,
    title: str = None
) -> ConsultationSession:
    """Creates a new telehealth consultation session with unique room token."""
    doctor = db.session.get(Doctor, doctor_id)
    patient = db.session.get(User, patient_user_id)
    if not doctor or not patient:
        raise ValueError("Invalid doctor or patient user ID.")

    unique_room_id = f"mn-tele-{uuid.uuid4().hex[:12]}"
    session_title = title or f"Teleconsultation with {doctor.name} ({doctor.specialty})"

    cons_session = ConsultationSession(
        room_id=unique_room_id,
        appointment_id=appointment_id,
        doctor_id=doctor_id,
        patient_user_id=patient_user_id,
        family_member_id=family_member_id,
        title=session_title,
        scheduled_time=scheduled_time or (datetime.now() + timedelta(minutes=15)),
        status="SCHEDULED",
        created_at=get_utc_now()
    )
    db.session.add(cons_session)

    # Link with appointment if provided
    if appointment_id:
        apt = db.session.get(Appointment, appointment_id)
        if apt:
            apt.mode = "Online Video Consultation"

    # Send Notification to patient
    notif = Notification(
        user_id=patient_user_id,
        title="Video Consultation Scheduled",
        message=f"Your online video session with {doctor.name} is scheduled. Room ID: {unique_room_id}",
        category="appointment",
        link_url=f"/video/room/{unique_room_id}"
    )
    db.session.add(notif)

    db.session.commit()
    return cons_session

def verify_room_access(room_id: str, user_id: int) -> tuple[bool, str, ConsultationSession]:
    """
    Strict authorization gatekeeper:
    Verifies if user_id is the authorized patient, assigned doctor, or administrator.
    Returns: (is_authorized, role, session_model)
    """
    cons_session = ConsultationSession.query.filter_by(room_id=room_id).first()
    if not cons_session:
        return False, "unauthorized", None

    user = db.session.get(User, user_id)
    if not user:
        return False, "unauthorized", None

    # 1. Administrator
    if user.role == "admin":
        return True, "admin", cons_session

    # 2. Patient
    if cons_session.patient_user_id == user_id:
        return True, "patient", cons_session

    # 3. Doctor (matching by linked doctor_id or provider email)
    if user.doctor_id == cons_session.doctor_id:
        return True, "doctor", cons_session

    doctor = db.session.get(Doctor, cons_session.doctor_id)
    if doctor and user.email == doctor.email:
        return True, "doctor", cons_session

    # If provider role without exact ID link, check doctor email/phone
    if user.role == "healthcare_provider" and doctor and (user.phone == doctor.phone):
        return True, "doctor", cons_session

    return False, "unauthorized", cons_session

# -----------------------------------------------------------------------------
# 2. Session Lifecycle & Digital Prescriptions
# -----------------------------------------------------------------------------
def record_participant_presence(session_id: int, user_id: int, role: str, socket_id: str = None):
    """Logs room entry and moves session status to IN_PROGRESS."""
    cons_session = db.session.get(ConsultationSession, session_id)
    if not cons_session:
        return

    participant = ConsultationParticipant.query.filter_by(
        session_id=session_id,
        user_id=user_id
    ).first()

    if not participant:
        participant = ConsultationParticipant(
            session_id=session_id,
            user_id=user_id,
            role=role,
            socket_id=socket_id,
            joined_at=get_utc_now()
        )
        db.session.add(participant)
    else:
        participant.socket_id = socket_id
        participant.left_at = None

    if cons_session.status in ["SCHEDULED", "WAITING"]:
        cons_session.status = "IN_PROGRESS"
        if not cons_session.started_at:
            cons_session.started_at = get_utc_now()

    db.session.commit()

def end_consultation_session(
    room_id: str,
    user_id: int,
    notes: str = None,
    prescription_text: str = None
) -> tuple[dict, int]:
    """
    Finalizes telehealth visit:
    - Sets status to COMPLETED
    - Records clinical notes
    - Saves digital prescription and creates a linked Prescription record for patient
    """
    is_auth, role, cons_session = verify_room_access(room_id, user_id)
    if not is_auth or not cons_session:
        return {"success": False, "message": "Unauthorized or room not found."}, 403

    cons_session.status = "COMPLETED"
    cons_session.ended_at = get_utc_now()
    if notes:
        cons_session.consultation_notes = notes.strip()

    # Handle digital prescription
    if prescription_text and prescription_text.strip():
        clean_rx = prescription_text.strip()
        cons_session.digital_prescription_text = clean_rx

        # Also store into main Prescriptions table for patient visibility
        doctor = cons_session.doctor
        doc_name = doctor.name if doctor else "Consulting Doctor"
        rx_code = f"RX-TELE-{uuid.uuid4().hex[:8].upper()}"

        new_presc = Prescription(
            prescription_code=rx_code,
            user_id=cons_session.patient_user_id,
            family_member_id=cons_session.family_member_id,
            patient_name=cons_session.patient_display_name,
            doctor_name=doc_name,
            file_path="digital_prescription_notes",
            original_filename=f"Prescription_{doc_name.replace(' ', '_')}.txt",
            file_type="digital_rx",
            status="APPROVED",
            extracted_text=clean_rx,
            reviewer_notes="Digitally issued following teleconsultation session."
        )
        db.session.add(new_presc)

        # Notify patient
        rx_notif = Notification(
            user_id=cons_session.patient_user_id,
            title="Digital Prescription Issued",
            message=f"{doc_name} issued a digital prescription for your consultation. View in Prescriptions.",
            category="prescription",
            link_url="/prescriptions"
        )
        db.session.add(rx_notif)

    # If linked to appointment, mark completed
    if cons_session.appointment_id:
        apt = db.session.get(Appointment, cons_session.appointment_id)
        if apt:
            apt.status = "Completed"

    db.session.commit()
    return {
        "success": True,
        "message": "Consultation concluded successfully. Digital records saved.",
        "session": cons_session.to_dict()
    }, 200

# -----------------------------------------------------------------------------
# 3. HTTP Fallback Signaling Buffer
# -----------------------------------------------------------------------------
def push_http_signal(room_id: str, sender_id: int, payload: dict):
    """Buffers an SDP offer, answer, or ICE candidate for HTTP polling fallback."""
    if room_id not in HTTP_SIGNALING_BUFFER:
        HTTP_SIGNALING_BUFFER[room_id] = []
    
    msg = {
        "id": uuid.uuid4().hex[:8],
        "sender_id": sender_id,
        "payload": payload,
        "timestamp": datetime.now().timestamp()
    }
    HTTP_SIGNALING_BUFFER[room_id].append(msg)

    # Keep last 50 signals
    if len(HTTP_SIGNALING_BUFFER[room_id]) > 50:
        HTTP_SIGNALING_BUFFER[room_id] = HTTP_SIGNALING_BUFFER[room_id][-50:]

def poll_http_signals(room_id: str, user_id: int, since_timestamp: float = 0.0) -> list[dict]:
    """Retrieves all pending signals for room since specified timestamp not sent by self."""
    signals = HTTP_SIGNALING_BUFFER.get(room_id, [])
    filtered = [
        s for s in signals
        if s["timestamp"] > since_timestamp and s["sender_id"] != user_id
    ]
    return filtered

# -----------------------------------------------------------------------------
# 4. Flask-SocketIO Real-Time WebRTC Event Registry
# -----------------------------------------------------------------------------
def register_socketio_events(socketio):
    """Hooks WebSocket signaling events for real-time video/audio calling."""
    if not socketio:
        return

    @socketio.on("join_room")
    def on_join(data):
        room_id = data.get("room_id")
        user_id = session.get("user_id") or data.get("user_id")
        if not room_id or not user_id:
            return

        is_auth, role, cons_session = verify_room_access(room_id, int(user_id))
        if not is_auth:
            emit("error", {"message": "Unauthorized access to video room."})
            return

        join_room(room_id)
        record_participant_presence(cons_session.id, int(user_id), role, request.sid)

        # Notify peers in the room
        emit("peer_joined", {
            "user_id": user_id,
            "role": role,
            "socket_id": request.sid,
            "timestamp": datetime.now().isoformat()
        }, room=room_id, include_self=False)

    @socketio.on("webrtc_offer")
    def on_offer(data):
        room_id = data.get("room_id")
        offer = data.get("offer")
        emit("webrtc_offer", {
            "offer": offer,
            "sender_sid": request.sid,
            "sender_id": session.get("user_id")
        }, room=room_id, include_self=False)

    @socketio.on("webrtc_answer")
    def on_answer(data):
        room_id = data.get("room_id")
        answer = data.get("answer")
        emit("webrtc_answer", {
            "answer": answer,
            "sender_sid": request.sid,
            "sender_id": session.get("user_id")
        }, room=room_id, include_self=False)

    @socketio.on("webrtc_ice_candidate")
    def on_ice(data):
        room_id = data.get("room_id")
        candidate = data.get("candidate")
        emit("webrtc_ice_candidate", {
            "candidate": candidate,
            "sender_sid": request.sid
        }, room=room_id, include_self=False)

    @socketio.on("room_chat_message")
    def on_chat(data):
        room_id = data.get("room_id")
        text = data.get("text", "").strip()
        user = db.session.get(User, session.get("user_id")) if session.get("user_id") else None
        sender_name = user.name if user else "Participant"

        if text:
            emit("room_chat_message", {
                "sender_name": sender_name,
                "text": text,
                "time": datetime.now().strftime("%I:%M %p")
            }, room=room_id)

    @socketio.on("leave_room")
    def on_leave(data):
        room_id = data.get("room_id")
        if room_id:
            leave_room(room_id)
            emit("peer_left", {"socket_id": request.sid}, room=room_id, include_self=False)

