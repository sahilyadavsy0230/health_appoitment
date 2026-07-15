"""
Healthcare Appointment Manager — Main Application
Flask app factory with configuration, blueprint registration, and database initialization.
"""
import os
import sys
import logging
import bcrypt
from datetime import datetime
from dotenv import load_dotenv
from flask import Flask, send_from_directory, jsonify
from flask_cors import CORS

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Allow insecure transport for local dev (Google OAuth)
os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'


def create_app():
    """Flask application factory."""
    app = Flask(
        __name__,
        static_folder='../frontend',
        static_url_path=''
    )

    # --- Configuration ---
    app.config['SECRET_KEY'] = os.environ.get('FLASK_SECRET_KEY', 'dev-secret-key-change-in-production')
    app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///healthcare.db')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        'connect_args': {'timeout': 30}  # WAL mode timeout for concurrent access
    }

    # --- Extensions ---
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    # Database
    from models import db
    db.init_app(app)

    # Email
    from email_service import init_mail
    init_mail(app)

    # --- Register Blueprints ---
    from auth import auth_bp
    from routes_admin import admin_bp
    from routes_patient import patient_bp
    from routes_doctor import doctor_bp
    from routes_calendar import calendar_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(patient_bp)
    app.register_blueprint(doctor_bp)
    app.register_blueprint(calendar_bp)

    # --- Static File Routes (Frontend) ---
    @app.route('/')
    def serve_index():
        return send_from_directory(app.static_folder, 'index.html')

    @app.route('/<path:path>')
    def serve_static(path):
        # Try to serve the file from frontend directory
        try:
            return send_from_directory(app.static_folder, path)
        except Exception:
            # For SPA-like routing, return index.html
            return send_from_directory(app.static_folder, 'index.html')

    # --- Error Handlers ---
    @app.errorhandler(404)
    def not_found(e):
        return jsonify({'error': 'Resource not found'}), 404

    @app.errorhandler(500)
    def internal_error(e):
        return jsonify({'error': 'Internal server error'}), 500

    @app.errorhandler(405)
    def method_not_allowed(e):
        return jsonify({'error': 'Method not allowed'}), 405

    # --- Database Initialization ---
    with app.app_context():
        # Enable WAL mode for SQLite (better concurrent access)
        from sqlalchemy import text
        db.create_all()
        
        try:
            db.session.execute(text("PRAGMA journal_mode=WAL"))
            db.session.execute(text("PRAGMA busy_timeout=5000"))
            db.session.commit()
        except Exception as e:
            logger.warning(f"Could not set SQLite WAL mode: {e}")
        
        # Create default admin if not exists
        from models import User, DoctorProfile
        admin_email = os.environ.get('ADMIN_EMAIL', 'admin@healthcare.com')
        admin = User.query.filter_by(email=admin_email).first()
        if not admin:
            admin_password = os.environ.get('ADMIN_PASSWORD', 'admin123')
            password_hash = bcrypt.hashpw(
                admin_password.encode('utf-8'),
                bcrypt.gensalt()
            ).decode('utf-8')
            
            admin = User(
                email=admin_email,
                password_hash=password_hash,
                role='admin',
                name='System Admin',
                phone=''
            )
            db.session.add(admin)
            db.session.commit()
            logger.info(f"Default admin created: {admin_email}")

        # Create default doctor if not exists
        doc_email = 'doctor@healthcare.com'
        doctor = User.query.filter_by(email=doc_email).first()
        if not doctor:
            password_hash = bcrypt.hashpw(
                b'doctor123',
                bcrypt.gensalt()
            ).decode('utf-8')
            
            doctor_user = User(
                email=doc_email,
                password_hash=password_hash,
                role='doctor',
                name='Dr. Sahil Yadav',
                phone='+91 99999 99999'
            )
            db.session.add(doctor_user)
            db.session.flush()

            doctor_profile = DoctorProfile(
                user_id=doctor_user.id,
                specialisation='Cardiology',
                qualification='MBBS, MD (Cardiologist)',
                bio='Expert cardiologist with over 10 years of experience in heart-related diagnostic services.',
                slot_duration_min=30,
                working_hours_start='09:00',
                working_hours_end='17:00',
                max_patients_per_slot=1,
                consultation_fee=750.0
            )
            db.session.add(doctor_profile)
            db.session.commit()
            logger.info("Default doctor created: doctor@healthcare.com")

        # Create default patient if not exists
        pat_email = 'patient@healthcare.com'
        patient = User.query.filter_by(email=pat_email).first()
        if not patient:
            password_hash = bcrypt.hashpw(
                b'patient123',
                bcrypt.gensalt()
            ).decode('utf-8')
            
            patient_user = User(
                email=pat_email,
                password_hash=password_hash,
                role='patient',
                name='John Doe',
                phone='+91 88888 88888'
            )
            db.session.add(patient_user)
            db.session.commit()
            logger.info("Default patient created: patient@healthcare.com")


    # --- Background Scheduler ---
    try:
        from scheduler import init_scheduler
        init_scheduler(app)
    except Exception as e:
        logger.warning(f"Scheduler initialization failed: {e}")

    return app


# --- Run ---
if __name__ == '__main__':
    app = create_app()
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', 'True').lower() == 'true'
    
    logger.info(f"🏥 Healthcare Appointment Manager starting on port {port}")
    logger.info(f"📍 Open http://localhost:{port} in your browser")
    
    app.run(
        host='0.0.0.0',
        port=port,
        debug=debug,
        use_reloader=False  # Avoid duplicate scheduler initialization
    )
