"""
Healthcare Appointment Manager — Admin Routes
Admin portal API endpoints for managing doctors, leaves, and system stats.
"""
import bcrypt
import logging
from datetime import datetime, date
from flask import Blueprint, request, jsonify, g

from models import db, User, DoctorProfile, LeaveDay, Appointment, Notification
from auth import token_required, role_required
from email_service import send_email, create_leave_notification_email, create_cancellation_email
from calendar_service import delete_calendar_event

logger = logging.getLogger(__name__)

admin_bp = Blueprint('admin', __name__, url_prefix='/api/admin')


@admin_bp.route('/doctors', methods=['POST'])
@token_required
@role_required('admin')
def create_doctor():
    """Create a new doctor profile."""
    data = request.get_json()
    
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    required = ['email', 'password', 'name', 'specialisation', 'qualification']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} is required'}), 400
    
    # Check if email already exists
    existing = User.query.filter_by(email=data['email'].lower().strip()).first()
    if existing:
        return jsonify({'error': 'Email already registered'}), 409
    
    # Create user with doctor role
    password_hash = bcrypt.hashpw(
        data['password'].encode('utf-8'),
        bcrypt.gensalt()
    ).decode('utf-8')
    
    user = User(
        email=data['email'].lower().strip(),
        password_hash=password_hash,
        role='doctor',
        name=data['name'].strip(),
        phone=data.get('phone', '').strip()
    )
    db.session.add(user)
    db.session.flush()  # Get user.id
    
    # Create doctor profile
    profile = DoctorProfile(
        user_id=user.id,
        specialisation=data['specialisation'].strip(),
        qualification=data['qualification'].strip(),
        bio=data.get('bio', '').strip(),
        slot_duration_min=data.get('slot_duration_min', 30),
        working_hours_start=data.get('working_hours_start', '09:00'),
        working_hours_end=data.get('working_hours_end', '17:00'),
        max_patients_per_slot=data.get('max_patients_per_slot', 1),
        consultation_fee=data.get('consultation_fee', 0.0)
    )
    db.session.add(profile)
    db.session.commit()
    
    return jsonify({
        'message': 'Doctor created successfully',
        'doctor': user.to_dict()
    }), 201


@admin_bp.route('/doctors', methods=['GET'])
@token_required
@role_required('admin')
def list_doctors():
    """List all doctors with their profiles."""
    doctors = User.query.filter_by(role='doctor').all()
    return jsonify({
        'doctors': [d.to_dict() for d in doctors]
    }), 200


@admin_bp.route('/doctors/<int:doctor_id>', methods=['GET'])
@token_required
@role_required('admin')
def get_doctor(doctor_id):
    """Get a specific doctor's details."""
    user = User.query.filter_by(id=doctor_id, role='doctor').first()
    if not user:
        return jsonify({'error': 'Doctor not found'}), 404
    return jsonify({'doctor': user.to_dict()}), 200


@admin_bp.route('/doctors/<int:doctor_id>', methods=['PUT'])
@token_required
@role_required('admin')
def update_doctor(doctor_id):
    """Update a doctor's profile."""
    data = request.get_json()
    user = User.query.filter_by(id=doctor_id, role='doctor').first()
    
    if not user:
        return jsonify({'error': 'Doctor not found'}), 404
    
    # Update user fields
    if data.get('name'):
        user.name = data['name'].strip()
    if data.get('phone'):
        user.phone = data['phone'].strip()
    if data.get('email'):
        user.email = data['email'].lower().strip()
    if data.get('is_active') is not None:
        user.is_active = data['is_active']
    
    # Update profile fields
    profile = user.doctor_profile
    if profile:
        if data.get('specialisation'):
            profile.specialisation = data['specialisation'].strip()
        if data.get('qualification'):
            profile.qualification = data['qualification'].strip()
        if data.get('bio') is not None:
            profile.bio = data['bio'].strip()
        if data.get('slot_duration_min'):
            profile.slot_duration_min = data['slot_duration_min']
        if data.get('working_hours_start'):
            profile.working_hours_start = data['working_hours_start']
        if data.get('working_hours_end'):
            profile.working_hours_end = data['working_hours_end']
        if data.get('max_patients_per_slot'):
            profile.max_patients_per_slot = data['max_patients_per_slot']
        if data.get('consultation_fee') is not None:
            profile.consultation_fee = data['consultation_fee']
    
    db.session.commit()
    return jsonify({'message': 'Doctor updated', 'doctor': user.to_dict()}), 200


@admin_bp.route('/doctors/<int:doctor_id>', methods=['DELETE'])
@token_required
@role_required('admin')
def delete_doctor(doctor_id):
    """Deactivate a doctor (soft delete)."""
    user = User.query.filter_by(id=doctor_id, role='doctor').first()
    if not user:
        return jsonify({'error': 'Doctor not found'}), 404
    
    user.is_active = False
    db.session.commit()
    return jsonify({'message': 'Doctor deactivated'}), 200


@admin_bp.route('/doctors/<int:doctor_id>/leave', methods=['POST'])
@token_required
@role_required('admin')
def add_leave_day(doctor_id):
    """
    Mark a doctor as on leave for a specific date.
    If there are existing bookings, notify affected patients.
    """
    data = request.get_json()
    user = User.query.filter_by(id=doctor_id, role='doctor').first()
    
    if not user or not user.doctor_profile:
        return jsonify({'error': 'Doctor not found'}), 404
    
    leave_date_str = data.get('leave_date')
    if not leave_date_str:
        return jsonify({'error': 'leave_date is required (YYYY-MM-DD)'}), 400
    
    try:
        leave_date = datetime.strptime(leave_date_str, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'error': 'Invalid date format. Use YYYY-MM-DD'}), 400
    
    # Check if leave already exists
    existing = LeaveDay.query.filter_by(
        doctor_id=user.doctor_profile.id,
        leave_date=leave_date
    ).first()
    if existing:
        return jsonify({'error': 'Leave already marked for this date'}), 409
    
    reason = data.get('reason', '')
    
    # Create leave day
    leave = LeaveDay(
        doctor_id=user.doctor_profile.id,
        leave_date=leave_date,
        reason=reason
    )
    db.session.add(leave)
    
    # Find and cancel affected appointments
    affected = Appointment.query.filter(
        Appointment.doctor_id == user.doctor_profile.id,
        Appointment.appointment_date == leave_date,
        Appointment.status == 'booked'
    ).all()
    
    cancelled_count = 0
    for appt in affected:
        appt.status = 'cancelled'
        cancelled_count += 1
        
        # Send email notification to affected patient
        subject, html = create_leave_notification_email(appt, leave_date_str, reason)
        notif = Notification(
            user_id=appt.patient_id,
            appointment_id=appt.id,
            notification_type='leave',
            subject=subject,
            body=html,
            status='pending'
        )
        db.session.add(notif)
        db.session.flush()
        
        # Try to send email
        send_email(appt.patient.email, subject, html, notif)
        
        # Delete calendar events
        if appt.google_event_id_patient:
            delete_calendar_event(appt.patient, appt.google_event_id_patient)
        if appt.google_event_id_doctor:
            delete_calendar_event(user, appt.google_event_id_doctor)
    
    db.session.commit()
    
    return jsonify({
        'message': f'Leave marked. {cancelled_count} appointment(s) cancelled and patients notified.',
        'leave': leave.to_dict(),
        'cancelled_appointments': cancelled_count
    }), 201


@admin_bp.route('/doctors/<int:doctor_id>/leave', methods=['GET'])
@token_required
@role_required('admin')
def get_leave_days(doctor_id):
    """Get all leave days for a doctor."""
    user = User.query.filter_by(id=doctor_id, role='doctor').first()
    if not user or not user.doctor_profile:
        return jsonify({'error': 'Doctor not found'}), 404
    
    leaves = LeaveDay.query.filter_by(
        doctor_id=user.doctor_profile.id
    ).order_by(LeaveDay.leave_date.desc()).all()
    
    return jsonify({
        'leave_days': [l.to_dict() for l in leaves]
    }), 200


@admin_bp.route('/doctors/<int:doctor_id>/leave/<int:leave_id>', methods=['DELETE'])
@token_required
@role_required('admin')
def remove_leave_day(doctor_id, leave_id):
    """Remove a leave day."""
    leave = LeaveDay.query.get(leave_id)
    if not leave:
        return jsonify({'error': 'Leave day not found'}), 404
    
    db.session.delete(leave)
    db.session.commit()
    return jsonify({'message': 'Leave day removed'}), 200


@admin_bp.route('/stats', methods=['GET'])
@token_required
@role_required('admin')
def get_stats():
    """Get dashboard statistics."""
    total_patients = User.query.filter_by(role='patient').count()
    total_doctors = User.query.filter_by(role='doctor').count()
    total_appointments = Appointment.query.filter(Appointment.status != 'held').count()
    today_appointments = Appointment.query.filter(
        Appointment.appointment_date == date.today(),
        Appointment.status == 'booked'
    ).count()
    pending_appointments = Appointment.query.filter_by(status='booked').count()
    completed_appointments = Appointment.query.filter_by(status='completed').count()
    cancelled_appointments = Appointment.query.filter_by(status='cancelled').count()
    
    return jsonify({
        'stats': {
            'total_patients': total_patients,
            'total_doctors': total_doctors,
            'total_appointments': total_appointments,
            'today_appointments': today_appointments,
            'pending_appointments': pending_appointments,
            'completed_appointments': completed_appointments,
            'cancelled_appointments': cancelled_appointments
        }
    }), 200


@admin_bp.route('/appointments', methods=['GET'])
@token_required
@role_required('admin')
def list_all_appointments():
    """List all appointments with optional filters."""
    status = request.args.get('status')
    date_str = request.args.get('date')
    
    query = Appointment.query.filter(Appointment.status != 'held')
    
    if status:
        query = query.filter_by(status=status)
    if date_str:
        try:
            target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            query = query.filter_by(appointment_date=target_date)
        except ValueError:
            pass
    
    appointments = query.order_by(Appointment.appointment_date.desc(), Appointment.start_time.desc()).all()
    
    return jsonify({
        'appointments': [a.to_dict() for a in appointments]
    }), 200
