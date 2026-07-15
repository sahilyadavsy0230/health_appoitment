"""
Healthcare Appointment Manager — Email Service
Email notification service with retry support.
"""
import os
import logging
from datetime import datetime
from flask_mail import Mail, Message

logger = logging.getLogger(__name__)

mail = Mail()


def init_mail(app):
    """Initialize Flask-Mail with app config."""
    app.config.setdefault('MAIL_SERVER', os.environ.get('MAIL_SERVER', 'smtp.gmail.com'))
    app.config.setdefault('MAIL_PORT', int(os.environ.get('MAIL_PORT', 587)))
    app.config.setdefault('MAIL_USE_TLS', os.environ.get('MAIL_USE_TLS', 'True').lower() == 'true')
    app.config.setdefault('MAIL_USERNAME', os.environ.get('MAIL_USERNAME', ''))
    app.config.setdefault('MAIL_PASSWORD', os.environ.get('MAIL_PASSWORD', ''))
    app.config.setdefault('MAIL_DEFAULT_SENDER', os.environ.get('MAIL_DEFAULT_SENDER', ''))
    mail.init_app(app)


def send_email(to_email, subject, html_body, notification_record=None):
    """
    Send an email and update notification record.
    
    Args:
        to_email: str — recipient email
        subject: str — email subject
        html_body: str — HTML email body
        notification_record: Notification model instance (optional)
    
    Returns:
        bool: True if sent successfully
    """
    try:
        if not os.environ.get('MAIL_USERNAME'):
            logger.warning("Email not configured. Skipping send.")
            if notification_record:
                notification_record.status = 'failed'
                notification_record.last_attempt = datetime.utcnow()
            return False

        msg = Message(
            subject=subject,
            recipients=[to_email],
            html=html_body
        )
        mail.send(msg)
        
        if notification_record:
            notification_record.status = 'sent'
            notification_record.last_attempt = datetime.utcnow()
        
        logger.info(f"Email sent to {to_email}: {subject}")
        return True

    except Exception as e:
        logger.error(f"Failed to send email to {to_email}: {e}")
        if notification_record:
            notification_record.status = 'failed'
            notification_record.retry_count += 1
            notification_record.last_attempt = datetime.utcnow()
        return False


def create_booking_confirmation_email(appointment, for_role='patient'):
    """Generate booking confirmation email HTML."""
    if for_role == 'patient':
        subject = f"Appointment Confirmed — Dr. {appointment.doctor_profile_rel.user.name}"
        html = f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: linear-gradient(135deg, #0a0a1a 0%, #1a1a3e 100%); color: #e0e0e0; border-radius: 16px; overflow: hidden;">
            <div style="background: linear-gradient(135deg, #00d4aa 0%, #7c3aed 100%); padding: 30px; text-align: center;">
                <h1 style="color: white; margin: 0; font-size: 24px;">✅ Appointment Confirmed</h1>
            </div>
            <div style="padding: 30px;">
                <p style="font-size: 16px;">Hi <strong>{appointment.patient.name}</strong>,</p>
                <p>Your appointment has been successfully booked!</p>
                <div style="background: rgba(255,255,255,0.05); border-radius: 12px; padding: 20px; margin: 20px 0; border: 1px solid rgba(255,255,255,0.1);">
                    <p><strong>🩺 Doctor:</strong> Dr. {appointment.doctor_profile_rel.user.name}</p>
                    <p><strong>🏥 Specialisation:</strong> {appointment.doctor_profile_rel.specialisation}</p>
                    <p><strong>📅 Date:</strong> {appointment.appointment_date}</p>
                    <p><strong>⏰ Time:</strong> {appointment.start_time} - {appointment.end_time}</p>
                </div>
                <p style="color: #00d4aa;">Please arrive 10 minutes before your scheduled time.</p>
            </div>
            <div style="background: rgba(0,0,0,0.3); padding: 15px; text-align: center; font-size: 12px; color: #888;">
                Healthcare Appointment Manager — Automated Notification
            </div>
        </div>
        """
    else:
        subject = f"New Appointment — {appointment.patient.name}"
        html = f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: linear-gradient(135deg, #0a0a1a 0%, #1a1a3e 100%); color: #e0e0e0; border-radius: 16px; overflow: hidden;">
            <div style="background: linear-gradient(135deg, #7c3aed 0%, #00d4aa 100%); padding: 30px; text-align: center;">
                <h1 style="color: white; margin: 0; font-size: 24px;">📋 New Appointment</h1>
            </div>
            <div style="padding: 30px;">
                <p style="font-size: 16px;">Hi <strong>Dr. {appointment.doctor_profile_rel.user.name}</strong>,</p>
                <p>A new appointment has been booked with you.</p>
                <div style="background: rgba(255,255,255,0.05); border-radius: 12px; padding: 20px; margin: 20px 0; border: 1px solid rgba(255,255,255,0.1);">
                    <p><strong>👤 Patient:</strong> {appointment.patient.name}</p>
                    <p><strong>📅 Date:</strong> {appointment.appointment_date}</p>
                    <p><strong>⏰ Time:</strong> {appointment.start_time} - {appointment.end_time}</p>
                    <p><strong>🔴 Urgency:</strong> {appointment.urgency_level or 'Not assessed'}</p>
                </div>
                <p style="color: #7c3aed;">Pre-visit summary will be available in your dashboard.</p>
            </div>
            <div style="background: rgba(0,0,0,0.3); padding: 15px; text-align: center; font-size: 12px; color: #888;">
                Healthcare Appointment Manager — Automated Notification
            </div>
        </div>
        """
    return subject, html


def create_cancellation_email(appointment, for_role='patient', reason=''):
    """Generate cancellation notification email HTML."""
    recipient_name = appointment.patient.name if for_role == 'patient' else f"Dr. {appointment.doctor_profile_rel.user.name}"
    subject = f"Appointment Cancelled — {appointment.appointment_date}"
    html = f"""
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: linear-gradient(135deg, #0a0a1a 0%, #1a1a3e 100%); color: #e0e0e0; border-radius: 16px; overflow: hidden;">
        <div style="background: linear-gradient(135deg, #ff6b6b 0%, #ee5a24 100%); padding: 30px; text-align: center;">
            <h1 style="color: white; margin: 0; font-size: 24px;">❌ Appointment Cancelled</h1>
        </div>
        <div style="padding: 30px;">
            <p style="font-size: 16px;">Hi <strong>{recipient_name}</strong>,</p>
            <p>Your appointment on <strong>{appointment.appointment_date}</strong> at <strong>{appointment.start_time}</strong> has been cancelled.</p>
            {'<p><strong>Reason:</strong> ' + reason + '</p>' if reason else ''}
            <p style="color: #ff6b6b;">Please book a new appointment if needed.</p>
        </div>
        <div style="background: rgba(0,0,0,0.3); padding: 15px; text-align: center; font-size: 12px; color: #888;">
            Healthcare Appointment Manager — Automated Notification
        </div>
    </div>
    """
    return subject, html


def create_reminder_email(appointment):
    """Generate appointment reminder email HTML."""
    subject = f"Reminder: Appointment Tomorrow with Dr. {appointment.doctor_profile_rel.user.name}"
    html = f"""
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: linear-gradient(135deg, #0a0a1a 0%, #1a1a3e 100%); color: #e0e0e0; border-radius: 16px; overflow: hidden;">
        <div style="background: linear-gradient(135deg, #f39c12 0%, #e67e22 100%); padding: 30px; text-align: center;">
            <h1 style="color: white; margin: 0; font-size: 24px;">🔔 Appointment Reminder</h1>
        </div>
        <div style="padding: 30px;">
            <p style="font-size: 16px;">Hi <strong>{appointment.patient.name}</strong>,</p>
            <p>This is a reminder for your upcoming appointment:</p>
            <div style="background: rgba(255,255,255,0.05); border-radius: 12px; padding: 20px; margin: 20px 0; border: 1px solid rgba(255,255,255,0.1);">
                <p><strong>🩺 Doctor:</strong> Dr. {appointment.doctor_profile_rel.user.name}</p>
                <p><strong>📅 Date:</strong> {appointment.appointment_date}</p>
                <p><strong>⏰ Time:</strong> {appointment.start_time} - {appointment.end_time}</p>
            </div>
            <p style="color: #f39c12;">Please arrive 10 minutes early. Don't forget any medical records.</p>
        </div>
        <div style="background: rgba(0,0,0,0.3); padding: 15px; text-align: center; font-size: 12px; color: #888;">
            Healthcare Appointment Manager — Automated Notification
        </div>
    </div>
    """
    return subject, html


def create_leave_notification_email(appointment, leave_date, reason=''):
    """Generate leave notification email for affected patients."""
    subject = f"Doctor Leave Notice — Your appointment on {leave_date} is affected"
    html = f"""
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: linear-gradient(135deg, #0a0a1a 0%, #1a1a3e 100%); color: #e0e0e0; border-radius: 16px; overflow: hidden;">
        <div style="background: linear-gradient(135deg, #e74c3c 0%, #c0392b 100%); padding: 30px; text-align: center;">
            <h1 style="color: white; margin: 0; font-size: 24px;">⚠️ Doctor on Leave</h1>
        </div>
        <div style="padding: 30px;">
            <p style="font-size: 16px;">Hi <strong>{appointment.patient.name}</strong>,</p>
            <p>We regret to inform you that <strong>Dr. {appointment.doctor_profile_rel.user.name}</strong> will be on leave on <strong>{leave_date}</strong>.</p>
            {'<p><strong>Reason:</strong> ' + reason + '</p>' if reason else ''}
            <p>Your appointment at <strong>{appointment.start_time}</strong> has been cancelled.</p>
            <p style="color: #e74c3c;">Please reschedule your appointment at your earliest convenience.</p>
        </div>
        <div style="background: rgba(0,0,0,0.3); padding: 15px; text-align: center; font-size: 12px; color: #888;">
            Healthcare Appointment Manager — Automated Notification
        </div>
    </div>
    """
    return subject, html


def create_medication_reminder_email(patient_name, medication_name, dosage, to_email):
    """Generate medication reminder email HTML."""
    subject = f"💊 Medication Reminder: {medication_name}"
    html = f"""
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: linear-gradient(135deg, #0a0a1a 0%, #1a1a3e 100%); color: #e0e0e0; border-radius: 16px; overflow: hidden;">
        <div style="background: linear-gradient(135deg, #00d4aa 0%, #2ecc71 100%); padding: 30px; text-align: center;">
            <h1 style="color: white; margin: 0; font-size: 24px;">💊 Medication Reminder</h1>
        </div>
        <div style="padding: 30px;">
            <p style="font-size: 16px;">Hi <strong>{patient_name}</strong>,</p>
            <p>It's time to take your medication:</p>
            <div style="background: rgba(255,255,255,0.05); border-radius: 12px; padding: 20px; margin: 20px 0; border: 1px solid rgba(255,255,255,0.1);">
                <p><strong>💊 Medication:</strong> {medication_name}</p>
                <p><strong>📏 Dosage:</strong> {dosage}</p>
            </div>
            <p style="color: #00d4aa;">Stay healthy! Take your medication as prescribed.</p>
        </div>
        <div style="background: rgba(0,0,0,0.3); padding: 15px; text-align: center; font-size: 12px; color: #888;">
            Healthcare Appointment Manager — Automated Notification
        </div>
    </div>
    """
    return subject, html
