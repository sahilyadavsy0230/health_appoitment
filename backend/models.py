"""
Healthcare Appointment Manager — Database Models
All SQLAlchemy models for the application.
"""
from datetime import datetime, date, time
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """User model with role-based access (patient, doctor, admin)."""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='patient')  # patient, doctor, admin
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    google_calendar_token = db.Column(db.Text, nullable=True)  # JSON string of OAuth tokens
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    doctor_profile = db.relationship('DoctorProfile', backref='user', uselist=False, cascade='all, delete-orphan')
    patient_appointments = db.relationship('Appointment', foreign_keys='Appointment.patient_id', backref='patient', lazy='dynamic')
    notifications = db.relationship('Notification', backref='user', lazy='dynamic', cascade='all, delete-orphan')

    def to_dict(self):
        data = {
            'id': self.id,
            'email': self.email,
            'role': self.role,
            'name': self.name,
            'phone': self.phone,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
        if self.role == 'doctor' and self.doctor_profile:
            data['doctor_profile'] = self.doctor_profile.to_dict()
        return data


class DoctorProfile(db.Model):
    """Extended profile for doctors with scheduling information."""
    __tablename__ = 'doctor_profiles'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    specialisation = db.Column(db.String(100), nullable=False, index=True)
    qualification = db.Column(db.String(200), nullable=False)
    bio = db.Column(db.Text, nullable=True)
    slot_duration_min = db.Column(db.Integer, default=30)  # minutes per slot
    working_hours_start = db.Column(db.String(5), default='09:00')  # HH:MM
    working_hours_end = db.Column(db.String(5), default='17:00')    # HH:MM
    max_patients_per_slot = db.Column(db.Integer, default=1)
    consultation_fee = db.Column(db.Float, default=0.0)

    # Relationships
    appointments = db.relationship('Appointment', backref='doctor_profile_rel', lazy='dynamic')
    leave_days = db.relationship('LeaveDay', backref='doctor_profile', lazy='dynamic', cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'doctor_name': self.user.name if self.user else None,
            'doctor_email': self.user.email if self.user else None,
            'specialisation': self.specialisation,
            'qualification': self.qualification,
            'bio': self.bio,
            'slot_duration_min': self.slot_duration_min,
            'working_hours_start': self.working_hours_start,
            'working_hours_end': self.working_hours_end,
            'max_patients_per_slot': self.max_patients_per_slot,
            'consultation_fee': self.consultation_fee
        }


class LeaveDay(db.Model):
    """Doctor leave days — prevents booking on these dates."""
    __tablename__ = 'leave_days'

    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctor_profiles.id'), nullable=False)
    leave_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Unique constraint: one leave entry per doctor per date
    __table_args__ = (
        db.UniqueConstraint('doctor_id', 'leave_date', name='uq_doctor_leave_date'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'doctor_id': self.doctor_id,
            'leave_date': self.leave_date.isoformat() if self.leave_date else None,
            'reason': self.reason,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


class Appointment(db.Model):
    """Core appointment table with slot hold mechanism and LLM summaries."""
    __tablename__ = 'appointments'

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctor_profiles.id'), nullable=False)
    appointment_date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.String(5), nullable=False)  # HH:MM
    end_time = db.Column(db.String(5), nullable=False)    # HH:MM

    # Status: held -> booked -> completed | cancelled | rescheduled
    status = db.Column(db.String(20), nullable=False, default='held', index=True)
    held_until = db.Column(db.DateTime, nullable=True)  # Slot hold expiry (5 min TTL)

    # Patient symptoms & AI pre-visit summary
    symptoms_text = db.Column(db.Text, nullable=True)
    pre_visit_summary = db.Column(db.Text, nullable=True)
    urgency_level = db.Column(db.String(10), nullable=True)  # Low, Medium, High
    pre_visit_llm_status = db.Column(db.String(20), default='pending')  # pending, success, failed

    # Doctor post-visit notes & AI post-visit summary
    post_visit_notes = db.Column(db.Text, nullable=True)
    prescription = db.Column(db.Text, nullable=True)
    post_visit_summary = db.Column(db.Text, nullable=True)
    post_visit_llm_status = db.Column(db.String(20), default='pending')  # pending, success, failed

    # Google Calendar event IDs
    google_event_id_patient = db.Column(db.String(255), nullable=True)
    google_event_id_doctor = db.Column(db.String(255), nullable=True)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    medication_reminders = db.relationship('MedicationReminder', backref='appointment', lazy='dynamic', cascade='all, delete-orphan')
    notifications = db.relationship('Notification', backref='appointment', lazy='dynamic', cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'patient_id': self.patient_id,
            'patient_name': self.patient.name if self.patient else None,
            'patient_email': self.patient.email if self.patient else None,
            'doctor_id': self.doctor_id,
            'doctor_name': self.doctor_profile_rel.user.name if self.doctor_profile_rel and self.doctor_profile_rel.user else None,
            'doctor_specialisation': self.doctor_profile_rel.specialisation if self.doctor_profile_rel else None,
            'appointment_date': self.appointment_date.isoformat() if self.appointment_date else None,
            'start_time': self.start_time,
            'end_time': self.end_time,
            'status': self.status,
            'symptoms_text': self.symptoms_text,
            'pre_visit_summary': self.pre_visit_summary,
            'urgency_level': self.urgency_level,
            'pre_visit_llm_status': self.pre_visit_llm_status,
            'post_visit_notes': self.post_visit_notes,
            'prescription': self.prescription,
            'post_visit_summary': self.post_visit_summary,
            'post_visit_llm_status': self.post_visit_llm_status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class MedicationReminder(db.Model):
    """Tracks medication reminders parsed from prescriptions."""
    __tablename__ = 'medication_reminders'

    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey('appointments.id'), nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    medication_name = db.Column(db.String(200), nullable=False)
    dosage = db.Column(db.String(100), nullable=False)
    frequency = db.Column(db.String(100), nullable=False)  # e.g., "twice daily", "every 8 hours"
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=True)
    next_reminder_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'appointment_id': self.appointment_id,
            'patient_id': self.patient_id,
            'medication_name': self.medication_name,
            'dosage': self.dosage,
            'frequency': self.frequency,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'next_reminder_at': self.next_reminder_at.isoformat() if self.next_reminder_at else None,
            'is_active': self.is_active
        }


class Notification(db.Model):
    """Tracks all email notifications with retry support."""
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    appointment_id = db.Column(db.Integer, db.ForeignKey('appointments.id'), nullable=True)
    notification_type = db.Column(db.String(30), nullable=False)  # booking, reminder, cancellation, leave, medication
    channel = db.Column(db.String(10), default='email')
    subject = db.Column(db.String(200), nullable=True)
    body = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default='pending')  # pending, sent, failed
    retry_count = db.Column(db.Integer, default=0)
    max_retries = db.Column(db.Integer, default=3)
    last_attempt = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'appointment_id': self.appointment_id,
            'notification_type': self.notification_type,
            'channel': self.channel,
            'subject': self.subject,
            'status': self.status,
            'retry_count': self.retry_count,
            'last_attempt': self.last_attempt.isoformat() if self.last_attempt else None,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
