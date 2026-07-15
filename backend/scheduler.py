"""
Healthcare Appointment Manager — Background Scheduler
APScheduler jobs for reminders, retries, and slot cleanup.
"""
import logging
from datetime import datetime, timedelta, date
from apscheduler.schedulers.background import BackgroundScheduler

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()


def init_scheduler(app):
    """Initialize APScheduler with all background jobs."""
    
    # Job 1: Release expired slot holds (every 1 minute)
    @scheduler.scheduled_job('interval', minutes=1, id='release_holds')
    def release_expired_holds():
        with app.app_context():
            from models import db, Appointment
            try:
                expired = Appointment.query.filter(
                    Appointment.status == 'held',
                    Appointment.held_until < datetime.utcnow()
                ).all()
                
                for appt in expired:
                    db.session.delete(appt)
                    logger.info(f"Released expired hold: appointment {appt.id}")
                
                if expired:
                    db.session.commit()
            except Exception as e:
                logger.error(f"Error releasing holds: {e}")
                db.session.rollback()

    # Job 2: Send appointment reminders (every 15 minutes)
    @scheduler.scheduled_job('interval', minutes=15, id='send_reminders')
    def send_appointment_reminders():
        with app.app_context():
            from models import db, Appointment, Notification
            from email_service import send_email, create_reminder_email
            try:
                tomorrow = date.today() + timedelta(days=1)
                upcoming = Appointment.query.filter(
                    Appointment.appointment_date == tomorrow,
                    Appointment.status == 'booked'
                ).all()
                
                for appt in upcoming:
                    # Check if reminder already sent
                    existing = Notification.query.filter_by(
                        appointment_id=appt.id,
                        notification_type='reminder',
                        status='sent'
                    ).first()
                    
                    if not existing:
                        subject, html = create_reminder_email(appt)
                        notif = Notification(
                            user_id=appt.patient_id,
                            appointment_id=appt.id,
                            notification_type='reminder',
                            subject=subject,
                            body=html,
                            status='pending'
                        )
                        db.session.add(notif)
                        db.session.commit()
                        
                        send_email(appt.patient.email, subject, html, notif)
                        db.session.commit()
                        
            except Exception as e:
                logger.error(f"Error sending reminders: {e}")
                db.session.rollback()

    # Job 3: Retry failed notifications (every 5 minutes)
    @scheduler.scheduled_job('interval', minutes=5, id='retry_notifications')
    def retry_failed_notifications():
        with app.app_context():
            from models import db, Notification
            from email_service import send_email
            try:
                failed = Notification.query.filter(
                    Notification.status == 'failed',
                    Notification.retry_count < Notification.max_retries
                ).all()
                
                for notif in failed:
                    user = notif.user
                    if user:
                        send_email(user.email, notif.subject, notif.body, notif)
                
                db.session.commit()
            except Exception as e:
                logger.error(f"Error retrying notifications: {e}")
                db.session.rollback()

    # Job 4: Retry failed LLM summaries (every 5 minutes)
    @scheduler.scheduled_job('interval', minutes=5, id='retry_llm')
    def retry_failed_llm_summaries():
        with app.app_context():
            from models import db, Appointment
            from llm_service import generate_pre_visit_summary, generate_post_visit_summary
            try:
                # Retry pre-visit summaries
                failed_pre = Appointment.query.filter(
                    Appointment.pre_visit_llm_status == 'failed',
                    Appointment.symptoms_text.isnot(None),
                    Appointment.status == 'booked'
                ).limit(5).all()
                
                for appt in failed_pre:
                    result = generate_pre_visit_summary(appt.symptoms_text)
                    if result['status'] == 'success':
                        appt.pre_visit_summary = result['summary']
                        appt.urgency_level = result['urgency_level']
                        appt.pre_visit_llm_status = 'success'
                        # Store full result as JSON in summary
                        import json
                        appt.pre_visit_summary = json.dumps(result)
                        logger.info(f"LLM retry success: pre-visit for appointment {appt.id}")
                
                # Retry post-visit summaries
                failed_post = Appointment.query.filter(
                    Appointment.post_visit_llm_status == 'failed',
                    Appointment.post_visit_notes.isnot(None),
                    Appointment.status == 'completed'
                ).limit(5).all()
                
                for appt in failed_post:
                    result = generate_post_visit_summary(appt.post_visit_notes, appt.prescription)
                    if result['status'] == 'success':
                        import json
                        appt.post_visit_summary = json.dumps(result)
                        appt.post_visit_llm_status = 'success'
                        logger.info(f"LLM retry success: post-visit for appointment {appt.id}")
                
                db.session.commit()
            except Exception as e:
                logger.error(f"Error retrying LLM summaries: {e}")
                db.session.rollback()

    # Job 5: Send medication reminders (every 30 minutes)
    @scheduler.scheduled_job('interval', minutes=30, id='medication_reminders')
    def send_medication_reminders():
        with app.app_context():
            from models import db, MedicationReminder, User
            from email_service import send_email, create_medication_reminder_email
            from utils import parse_frequency_to_hours
            try:
                now = datetime.utcnow()
                due_reminders = MedicationReminder.query.filter(
                    MedicationReminder.is_active == True,
                    MedicationReminder.next_reminder_at <= now
                ).all()
                
                for reminder in due_reminders:
                    patient = User.query.get(reminder.patient_id)
                    if not patient:
                        continue
                    
                    # Check if end date passed
                    if reminder.end_date and reminder.end_date < date.today():
                        reminder.is_active = False
                        continue
                    
                    subject, html = create_medication_reminder_email(
                        patient.name, 
                        reminder.medication_name, 
                        reminder.dosage,
                        patient.email
                    )
                    send_email(patient.email, subject, html)
                    
                    # Calculate next reminder
                    hours = parse_frequency_to_hours(reminder.frequency)
                    reminder.next_reminder_at = now + timedelta(hours=hours)
                
                db.session.commit()
            except Exception as e:
                logger.error(f"Error sending medication reminders: {e}")
                db.session.rollback()

    # Start the scheduler
    if not scheduler.running:
        scheduler.start()
        logger.info("Background scheduler started with 5 jobs")
