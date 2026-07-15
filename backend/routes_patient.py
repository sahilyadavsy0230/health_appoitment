"""
Healthcare Appointment Manager — Patient Routes
Patient portal API endpoints for searching doctors, booking, and managing appointments.
"""
import json
import logging
from datetime import datetime, timedelta, date
from flask import Blueprint, request, jsonify, g

from models import db, User, DoctorProfile, LeaveDay, Appointment, Notification, MedicationReminder
from auth import token_required, role_required
from utils import get_available_slots, check_slot_available, is_valid_date, is_future_date, generate_time_slots
from llm_service import generate_pre_visit_summary
from email_service import send_email, create_booking_confirmation_email, create_cancellation_email
from calendar_service import create_calendar_event, update_calendar_event, delete_calendar_event

logger = logging.getLogger(__name__)

patient_bp = Blueprint('patient', __name__, url_prefix='/api/patient')


@patient_bp.route('/doctors', methods=['GET'])
@token_required
@role_required('patient')
def search_doctors():
    """Search doctors by specialisation or name."""
    specialisation = request.args.get('specialisation', '').strip()
    name = request.args.get('name', '').strip()
    
    query = DoctorProfile.query.join(User).filter(User.is_active == True)
    
    if specialisation:
        query = query.filter(DoctorProfile.specialisation.ilike(f'%{specialisation}%'))
    if name:
        query = query.filter(User.name.ilike(f'%{name}%'))
    
    doctors = query.all()
    return jsonify({
        'doctors': [d.to_dict() for d in doctors]
    }), 200


@patient_bp.route('/doctors/<int:doctor_profile_id>/slots', methods=['GET'])
@token_required
@role_required('patient')
def get_slots(doctor_profile_id):
    """Get available slots for a doctor on a given date."""
    date_str = request.args.get('date')
    if not date_str:
        return jsonify({'error': 'date parameter is required (YYYY-MM-DD)'}), 400
    
    target_date = is_valid_date(date_str)
    if not target_date:
        return jsonify({'error': 'Invalid date format. Use YYYY-MM-DD'}), 400
    
    if not is_future_date(target_date):
        return jsonify({'error': 'Cannot book appointments in the past'}), 400
    
    doctor = DoctorProfile.query.get(doctor_profile_id)
    if not doctor:
        return jsonify({'error': 'Doctor not found'}), 404
    
    # Check if doctor is on leave
    is_leave = LeaveDay.query.filter_by(
        doctor_id=doctor.id,
        leave_date=target_date
    ).first()
    if is_leave:
        return jsonify({
            'slots': [],
            'is_leave': True,
            'message': 'Doctor is on leave this date'
        }), 200
    
    # Get existing appointments for this date
    existing = Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.appointment_date == target_date,
        Appointment.status.in_(['booked', 'held'])
    ).all()
    
    slots = get_available_slots(doctor, target_date, existing)
    
    return jsonify({
        'slots': slots,
        'is_leave': False,
        'doctor': doctor.to_dict()
    }), 200


@patient_bp.route('/appointments/hold', methods=['POST'])
@token_required
@role_required('patient')
def hold_slot():
    """
    Hold a slot for 5 minutes while patient fills symptom form.
    Prevents double-booking during symptom entry.
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    required = ['doctor_id', 'date', 'start_time']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} is required'}), 400
    
    doctor = DoctorProfile.query.get(data['doctor_id'])
    if not doctor:
        return jsonify({'error': 'Doctor not found'}), 404
    
    target_date = is_valid_date(data['date'])
    if not target_date or not is_future_date(target_date):
        return jsonify({'error': 'Invalid or past date'}), 400
    
    # Check leave
    is_leave = LeaveDay.query.filter_by(
        doctor_id=doctor.id,
        leave_date=target_date
    ).first()
    if is_leave:
        return jsonify({'error': 'Doctor is on leave this date'}), 400
    
    # Check slot validity
    all_slots = generate_time_slots(doctor.working_hours_start, doctor.working_hours_end, doctor.slot_duration_min)
    slot_times = {s[0]: s[1] for s in all_slots}
    
    start_time = data['start_time']
    if start_time not in slot_times:
        return jsonify({'error': 'Invalid time slot'}), 400
    
    end_time = slot_times[start_time]
    
    # Check if already holding a slot
    existing_hold = Appointment.query.filter(
        Appointment.patient_id == g.current_user.id,
        Appointment.status == 'held'
    ).first()
    if existing_hold:
        db.session.delete(existing_hold)
    
    # Check availability (with row-level locking via BEGIN IMMEDIATE)
    existing = Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.appointment_date == target_date,
        Appointment.start_time == start_time,
        Appointment.status.in_(['booked', 'held'])
    ).all()
    
    # Filter out expired holds
    active_count = 0
    for appt in existing:
        if appt.status == 'held' and appt.held_until and appt.held_until < datetime.utcnow():
            db.session.delete(appt)
            continue
        active_count += 1
    
    if active_count >= doctor.max_patients_per_slot:
        db.session.commit()
        return jsonify({'error': 'Slot is no longer available'}), 409
    
    # Create held appointment
    held_appt = Appointment(
        patient_id=g.current_user.id,
        doctor_id=doctor.id,
        appointment_date=target_date,
        start_time=start_time,
        end_time=end_time,
        status='held',
        held_until=datetime.utcnow() + timedelta(minutes=5)
    )
    db.session.add(held_appt)
    db.session.commit()
    
    return jsonify({
        'message': 'Slot held for 5 minutes',
        'appointment_id': held_appt.id,
        'held_until': held_appt.held_until.isoformat(),
        'slot': {
            'date': target_date.isoformat(),
            'start_time': start_time,
            'end_time': end_time,
            'doctor': doctor.to_dict()
        }
    }), 201


@patient_bp.route('/appointments/book', methods=['POST'])
@token_required
@role_required('patient')
def book_appointment():
    """
    Confirm booking with symptoms. Converts held slot to booked.
    Triggers LLM pre-visit summary generation.
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    appointment_id = data.get('appointment_id')
    symptoms = data.get('symptoms', '').strip()
    
    if not appointment_id:
        return jsonify({'error': 'appointment_id is required'}), 400
    if not symptoms:
        return jsonify({'error': 'symptoms are required'}), 400
    
    # Find held appointment
    appt = Appointment.query.filter_by(
        id=appointment_id,
        patient_id=g.current_user.id,
        status='held'
    ).first()
    
    if not appt:
        return jsonify({'error': 'No held appointment found. The hold may have expired.'}), 404
    
    # Check if hold has expired
    if appt.held_until and appt.held_until < datetime.utcnow():
        db.session.delete(appt)
        db.session.commit()
        return jsonify({'error': 'Slot hold has expired. Please select a new slot.'}), 410
    
    # Confirm booking
    appt.status = 'booked'
    appt.held_until = None
    appt.symptoms_text = symptoms
    
    # Generate pre-visit summary via LLM (async-friendly)
    try:
        result = generate_pre_visit_summary(symptoms)
        if result['status'] == 'success':
            appt.pre_visit_summary = json.dumps(result)
            appt.urgency_level = result['urgency_level']
            appt.pre_visit_llm_status = 'success'
        else:
            appt.pre_visit_llm_status = 'failed'
            appt.urgency_level = result.get('urgency_level', 'Medium')
    except Exception as e:
        logger.error(f"LLM pre-visit generation failed: {e}")
        appt.pre_visit_llm_status = 'failed'
        appt.urgency_level = 'Medium'
    
    db.session.commit()
    
    # Send confirmation emails
    doctor_user = appt.doctor_profile_rel.user if appt.doctor_profile_rel else None
    
    # Patient email
    try:
        p_subject, p_html = create_booking_confirmation_email(appt, 'patient')
        p_notif = Notification(
            user_id=appt.patient_id,
            appointment_id=appt.id,
            notification_type='booking',
            subject=p_subject,
            body=p_html,
            status='pending'
        )
        db.session.add(p_notif)
        db.session.flush()
        send_email(g.current_user.email, p_subject, p_html, p_notif)
    except Exception as e:
        logger.error(f"Failed to send patient confirmation email: {e}")
    
    # Doctor email
    if doctor_user:
        try:
            d_subject, d_html = create_booking_confirmation_email(appt, 'doctor')
            d_notif = Notification(
                user_id=doctor_user.id,
                appointment_id=appt.id,
                notification_type='booking',
                subject=d_subject,
                body=d_html,
                status='pending'
            )
            db.session.add(d_notif)
            db.session.flush()
            send_email(doctor_user.email, d_subject, d_html, d_notif)
        except Exception as e:
            logger.error(f"Failed to send doctor confirmation email: {e}")
    
    db.session.commit()
    
    # Create Google Calendar events (non-blocking)
    try:
        patient_event_id = create_calendar_event(g.current_user, appt)
        if patient_event_id:
            appt.google_event_id_patient = patient_event_id
        
        if doctor_user:
            doctor_event_id = create_calendar_event(doctor_user, appt)
            if doctor_event_id:
                appt.google_event_id_doctor = doctor_event_id
        
        db.session.commit()
    except Exception as e:
        logger.error(f"Google Calendar event creation failed: {e}")
    
    return jsonify({
        'message': 'Appointment booked successfully',
        'appointment': appt.to_dict()
    }), 201


@patient_bp.route('/appointments', methods=['GET'])
@token_required
@role_required('patient')
def list_appointments():
    """List all appointments for the current patient."""
    status = request.args.get('status')
    
    query = Appointment.query.filter(
        Appointment.patient_id == g.current_user.id,
        Appointment.status != 'held'
    )
    
    if status:
        query = query.filter_by(status=status)
    
    appointments = query.order_by(
        Appointment.appointment_date.desc(),
        Appointment.start_time.desc()
    ).all()
    
    return jsonify({
        'appointments': [a.to_dict() for a in appointments]
    }), 200


@patient_bp.route('/appointments/<int:appointment_id>', methods=['GET'])
@token_required
@role_required('patient')
def get_appointment(appointment_id):
    """Get detailed appointment information including summaries."""
    appt = Appointment.query.filter_by(
        id=appointment_id,
        patient_id=g.current_user.id
    ).first()
    
    if not appt:
        return jsonify({'error': 'Appointment not found'}), 404
    
    result = appt.to_dict()
    
    # Parse JSON summaries for frontend
    if appt.pre_visit_summary:
        try:
            result['pre_visit_data'] = json.loads(appt.pre_visit_summary)
        except json.JSONDecodeError:
            result['pre_visit_data'] = {'summary': appt.pre_visit_summary}
    
    if appt.post_visit_summary:
        try:
            result['post_visit_data'] = json.loads(appt.post_visit_summary)
        except json.JSONDecodeError:
            result['post_visit_data'] = {'summary': appt.post_visit_summary}
    
    # Get medication reminders
    reminders = MedicationReminder.query.filter_by(
        appointment_id=appointment_id,
        is_active=True
    ).all()
    result['medication_reminders'] = [r.to_dict() for r in reminders]
    
    return jsonify({'appointment': result}), 200


@patient_bp.route('/appointments/<int:appointment_id>/cancel', methods=['PUT'])
@token_required
@role_required('patient')
def cancel_appointment(appointment_id):
    """Cancel a booked appointment."""
    appt = Appointment.query.filter_by(
        id=appointment_id,
        patient_id=g.current_user.id,
        status='booked'
    ).first()
    
    if not appt:
        return jsonify({'error': 'Active appointment not found'}), 404
    
    appt.status = 'cancelled'
    
    # Send cancellation emails
    try:
        # Patient notification
        p_subject, p_html = create_cancellation_email(appt, 'patient')
        p_notif = Notification(
            user_id=appt.patient_id,
            appointment_id=appt.id,
            notification_type='cancellation',
            subject=p_subject,
            body=p_html,
            status='pending'
        )
        db.session.add(p_notif)
        db.session.flush()
        send_email(g.current_user.email, p_subject, p_html, p_notif)
        
        # Doctor notification
        doctor_user = appt.doctor_profile_rel.user if appt.doctor_profile_rel else None
        if doctor_user:
            d_subject, d_html = create_cancellation_email(appt, 'doctor')
            d_notif = Notification(
                user_id=doctor_user.id,
                appointment_id=appt.id,
                notification_type='cancellation',
                subject=d_subject,
                body=d_html,
                status='pending'
            )
            db.session.add(d_notif)
            db.session.flush()
            send_email(doctor_user.email, d_subject, d_html, d_notif)
    except Exception as e:
        logger.error(f"Cancellation email failed: {e}")
    
    # Delete calendar events
    try:
        if appt.google_event_id_patient:
            delete_calendar_event(g.current_user, appt.google_event_id_patient)
        doctor_user = appt.doctor_profile_rel.user if appt.doctor_profile_rel else None
        if doctor_user and appt.google_event_id_doctor:
            delete_calendar_event(doctor_user, appt.google_event_id_doctor)
    except Exception as e:
        logger.error(f"Calendar event deletion failed: {e}")
    
    # Deactivate medication reminders
    MedicationReminder.query.filter_by(
        appointment_id=appointment_id
    ).update({'is_active': False})
    
    db.session.commit()
    
    return jsonify({
        'message': 'Appointment cancelled',
        'appointment': appt.to_dict()
    }), 200


@patient_bp.route('/appointments/<int:appointment_id>/reschedule', methods=['PUT'])
@token_required
@role_required('patient')
def reschedule_appointment(appointment_id):
    """Reschedule an existing appointment to a new date/time."""
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    required = ['date', 'start_time']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} is required'}), 400
    
    appt = Appointment.query.filter_by(
        id=appointment_id,
        patient_id=g.current_user.id,
        status='booked'
    ).first()
    
    if not appt:
        return jsonify({'error': 'Active appointment not found'}), 404
    
    new_date = is_valid_date(data['date'])
    if not new_date or not is_future_date(new_date):
        return jsonify({'error': 'Invalid or past date'}), 400
    
    doctor = appt.doctor_profile_rel
    if not doctor:
        return jsonify({'error': 'Doctor profile not found'}), 404
    
    # Check leave
    is_leave = LeaveDay.query.filter_by(
        doctor_id=doctor.id,
        leave_date=new_date
    ).first()
    if is_leave:
        return jsonify({'error': 'Doctor is on leave on the selected date'}), 400
    
    # Check slot availability
    all_slots = generate_time_slots(doctor.working_hours_start, doctor.working_hours_end, doctor.slot_duration_min)
    slot_times = {s[0]: s[1] for s in all_slots}
    
    new_start = data['start_time']
    if new_start not in slot_times:
        return jsonify({'error': 'Invalid time slot'}), 400
    
    new_end = slot_times[new_start]
    
    # Check for conflicts (excluding current appointment)
    conflicts = Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.appointment_date == new_date,
        Appointment.start_time == new_start,
        Appointment.status.in_(['booked', 'held']),
        Appointment.id != appointment_id
    ).count()
    
    if conflicts >= doctor.max_patients_per_slot:
        return jsonify({'error': 'Selected slot is not available'}), 409
    
    # Update appointment
    appt.appointment_date = new_date
    appt.start_time = new_start
    appt.end_time = new_end
    appt.status = 'booked'
    
    db.session.commit()
    
    # Update calendar events
    try:
        if appt.google_event_id_patient:
            update_calendar_event(g.current_user, appt.google_event_id_patient, appt)
        doctor_user = doctor.user
        if doctor_user and appt.google_event_id_doctor:
            update_calendar_event(doctor_user, appt.google_event_id_doctor, appt)
    except Exception as e:
        logger.error(f"Calendar update failed during reschedule: {e}")
    
    return jsonify({
        'message': 'Appointment rescheduled',
        'appointment': appt.to_dict()
    }), 200


@patient_bp.route('/specialisations', methods=['GET'])
@token_required
@role_required('patient')
def list_specialisations():
    """Get list of unique specialisations."""
    specs = db.session.query(DoctorProfile.specialisation).distinct().all()
    return jsonify({
        'specialisations': [s[0] for s in specs]
    }), 200
