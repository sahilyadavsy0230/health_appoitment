"""
Healthcare Appointment Manager — Doctor Routes
Doctor portal API endpoints for managing appointments and post-visit notes.
"""
import json
import logging
from datetime import datetime, date, timedelta
from flask import Blueprint, request, jsonify, g

from models import db, User, DoctorProfile, Appointment, MedicationReminder, Notification
from auth import token_required, role_required
from llm_service import generate_post_visit_summary, parse_prescription_medications
from email_service import send_email
from utils import parse_frequency_to_hours

logger = logging.getLogger(__name__)

doctor_bp = Blueprint('doctor', __name__, url_prefix='/api/doctor')


@doctor_bp.route('/profile', methods=['GET'])
@token_required
@role_required('doctor')
def get_profile():
    """Get current doctor's profile."""
    user = g.current_user
    return jsonify({'doctor': user.to_dict()}), 200


@doctor_bp.route('/profile', methods=['PUT'])
@token_required
@role_required('doctor')
def update_profile():
    """Update doctor's own profile."""
    data = request.get_json()
    user = g.current_user
    profile = user.doctor_profile
    
    if not profile:
        return jsonify({'error': 'Doctor profile not found'}), 404
    
    if data.get('bio') is not None:
        profile.bio = data['bio'].strip()
    if data.get('phone'):
        user.phone = data['phone'].strip()
    if data.get('consultation_fee') is not None:
        profile.consultation_fee = data['consultation_fee']
    
    db.session.commit()
    return jsonify({'message': 'Profile updated', 'doctor': user.to_dict()}), 200


@doctor_bp.route('/appointments', methods=['GET'])
@token_required
@role_required('doctor')
def list_appointments():
    """List appointments for the current doctor."""
    status = request.args.get('status')
    date_str = request.args.get('date')
    
    profile = g.current_user.doctor_profile
    if not profile:
        return jsonify({'error': 'Doctor profile not found'}), 404
    
    query = Appointment.query.filter(
        Appointment.doctor_id == profile.id,
        Appointment.status != 'held'
    )
    
    if status:
        query = query.filter_by(status=status)
    if date_str:
        try:
            target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            query = query.filter_by(appointment_date=target_date)
        except ValueError:
            pass
    
    appointments = query.order_by(
        Appointment.appointment_date.asc(),
        Appointment.start_time.asc()
    ).all()
    
    results = []
    for appt in appointments:
        appt_dict = appt.to_dict()
        # Parse pre-visit summary JSON for doctors
        if appt.pre_visit_summary:
            try:
                appt_dict['pre_visit_data'] = json.loads(appt.pre_visit_summary)
            except json.JSONDecodeError:
                appt_dict['pre_visit_data'] = {'summary': appt.pre_visit_summary}
        results.append(appt_dict)
    
    return jsonify({'appointments': results}), 200


@doctor_bp.route('/appointments/<int:appointment_id>', methods=['GET'])
@token_required
@role_required('doctor')
def get_appointment(appointment_id):
    """Get detailed appointment info with pre-visit summary."""
    profile = g.current_user.doctor_profile
    if not profile:
        return jsonify({'error': 'Doctor profile not found'}), 404
    
    appt = Appointment.query.filter_by(
        id=appointment_id,
        doctor_id=profile.id
    ).first()
    
    if not appt:
        return jsonify({'error': 'Appointment not found'}), 404
    
    result = appt.to_dict()
    
    # Parse JSON summaries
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
    
    return jsonify({'appointment': result}), 200


@doctor_bp.route('/appointments/<int:appointment_id>/complete', methods=['PUT'])
@token_required
@role_required('doctor')
def complete_appointment(appointment_id):
    """
    Mark appointment as completed with post-visit notes and prescription.
    Triggers LLM post-visit summary generation and medication reminder setup.
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    profile = g.current_user.doctor_profile
    if not profile:
        return jsonify({'error': 'Doctor profile not found'}), 404
    
    appt = Appointment.query.filter_by(
        id=appointment_id,
        doctor_id=profile.id,
        status='booked'
    ).first()
    
    if not appt:
        return jsonify({'error': 'Booked appointment not found'}), 404
    
    notes = data.get('notes', '').strip()
    prescription = data.get('prescription', '').strip()
    
    if not notes:
        return jsonify({'error': 'Post-visit notes are required'}), 400
    
    appt.status = 'completed'
    appt.post_visit_notes = notes
    appt.prescription = prescription
    
    # Generate post-visit summary via LLM
    try:
        result = generate_post_visit_summary(notes, prescription)
        if result['status'] == 'success':
            appt.post_visit_summary = json.dumps(result)
            appt.post_visit_llm_status = 'success'
        else:
            appt.post_visit_llm_status = 'failed'
    except Exception as e:
        logger.error(f"LLM post-visit generation failed: {e}")
        appt.post_visit_llm_status = 'failed'
    
    db.session.commit()
    
    # Parse prescription and create medication reminders
    if prescription:
        try:
            medications = parse_prescription_medications(prescription)
            for med in medications:
                hours = parse_frequency_to_hours(med.get('frequency', 'twice daily'))
                duration = med.get('duration_days', 7)
                
                reminder = MedicationReminder(
                    appointment_id=appt.id,
                    patient_id=appt.patient_id,
                    medication_name=med.get('name', 'Medication'),
                    dosage=med.get('dosage', 'As prescribed'),
                    frequency=med.get('frequency', 'twice daily'),
                    start_date=date.today(),
                    end_date=date.today() + timedelta(days=duration),
                    next_reminder_at=datetime.utcnow() + timedelta(hours=hours),
                    is_active=True
                )
                db.session.add(reminder)
            
            db.session.commit()
        except Exception as e:
            logger.error(f"Medication reminder setup failed: {e}")
    
    # Send post-visit summary email to patient
    try:
        summary_text = ''
        if appt.post_visit_summary:
            try:
                summary_data = json.loads(appt.post_visit_summary)
                summary_text = summary_data.get('summary', notes)
            except json.JSONDecodeError:
                summary_text = notes
        else:
            summary_text = notes

        subject = f"Visit Summary — Dr. {g.current_user.name}"
        html = f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: linear-gradient(135deg, #0a0a1a 0%, #1a1a3e 100%); color: #e0e0e0; border-radius: 16px; overflow: hidden;">
            <div style="background: linear-gradient(135deg, #00d4aa 0%, #7c3aed 100%); padding: 30px; text-align: center;">
                <h1 style="color: white; margin: 0; font-size: 24px;">📋 Visit Summary</h1>
            </div>
            <div style="padding: 30px;">
                <p>Hi <strong>{appt.patient.name}</strong>,</p>
                <p>Your visit with <strong>Dr. {g.current_user.name}</strong> on <strong>{appt.appointment_date}</strong> has been completed.</p>
                <div style="background: rgba(255,255,255,0.05); border-radius: 12px; padding: 20px; margin: 20px 0; border: 1px solid rgba(255,255,255,0.1);">
                    <h3 style="color: #00d4aa;">Summary</h3>
                    <p>{summary_text}</p>
                    {f'<h3 style="color: #7c3aed;">Prescription</h3><p>{prescription}</p>' if prescription else ''}
                </div>
                <p>View the full summary in your patient dashboard.</p>
            </div>
            <div style="background: rgba(0,0,0,0.3); padding: 15px; text-align: center; font-size: 12px; color: #888;">
                Healthcare Appointment Manager — Automated Notification
            </div>
        </div>
        """
        notif = Notification(
            user_id=appt.patient_id,
            appointment_id=appt.id,
            notification_type='post_visit',
            subject=subject,
            body=html,
            status='pending'
        )
        db.session.add(notif)
        db.session.flush()
        send_email(appt.patient.email, subject, html, notif)
        db.session.commit()
    except Exception as e:
        logger.error(f"Post-visit email failed: {e}")
    
    return jsonify({
        'message': 'Appointment completed',
        'appointment': appt.to_dict()
    }), 200


@doctor_bp.route('/stats', methods=['GET'])
@token_required
@role_required('doctor')
def get_stats():
    """Get doctor dashboard statistics."""
    profile = g.current_user.doctor_profile
    if not profile:
        return jsonify({'error': 'Doctor profile not found'}), 404
    
    today = date.today()
    
    today_appointments = Appointment.query.filter(
        Appointment.doctor_id == profile.id,
        Appointment.appointment_date == today,
        Appointment.status == 'booked'
    ).count()
    
    upcoming = Appointment.query.filter(
        Appointment.doctor_id == profile.id,
        Appointment.appointment_date >= today,
        Appointment.status == 'booked'
    ).count()
    
    total_completed = Appointment.query.filter(
        Appointment.doctor_id == profile.id,
        Appointment.status == 'completed'
    ).count()
    
    total_cancelled = Appointment.query.filter(
        Appointment.doctor_id == profile.id,
        Appointment.status == 'cancelled'
    ).count()
    
    # Count urgent cases (upcoming with High urgency)
    urgent = Appointment.query.filter(
        Appointment.doctor_id == profile.id,
        Appointment.appointment_date >= today,
        Appointment.status == 'booked',
        Appointment.urgency_level == 'High'
    ).count()
    
    return jsonify({
        'stats': {
            'today_appointments': today_appointments,
            'upcoming_appointments': upcoming,
            'total_completed': total_completed,
            'total_cancelled': total_cancelled,
            'urgent_cases': urgent
        }
    }), 200
