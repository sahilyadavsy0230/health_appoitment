"""
Healthcare Appointment Manager — Calendar Routes
Google Calendar OAuth 2.0 endpoints.
"""
import json
import logging
from flask import Blueprint, request, jsonify, redirect, g

from models import db
from auth import token_required
from calendar_service import get_google_auth_url, handle_google_callback

logger = logging.getLogger(__name__)

calendar_bp = Blueprint('calendar', __name__, url_prefix='/api/calendar')


@calendar_bp.route('/connect', methods=['GET'])
@token_required
def connect_calendar():
    """Initiate Google Calendar OAuth flow."""
    auth_url = get_google_auth_url(g.current_user.id)
    
    if not auth_url:
        return jsonify({
            'error': 'Google Calendar is not configured',
            'message': 'Please set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env'
        }), 503
    
    return jsonify({'auth_url': auth_url}), 200


@calendar_bp.route('/callback', methods=['GET'])
def calendar_callback():
    """Handle Google OAuth 2.0 callback."""
    from models import User
    
    state = request.args.get('state')
    error = request.args.get('error')
    
    if error:
        logger.error(f"Google OAuth error: {error}")
        return redirect('/login.html?calendar_error=access_denied')
    
    if not state:
        return redirect('/login.html?calendar_error=invalid_state')
    
    # Exchange auth code for tokens
    authorization_response = request.url
    
    # Handle HTTP vs HTTPS (for local dev)
    if authorization_response.startswith('http://') and 'localhost' not in authorization_response:
        authorization_response = authorization_response.replace('http://', 'https://')
    
    token_data = handle_google_callback(authorization_response, state)
    
    if not token_data:
        return redirect('/login.html?calendar_error=token_exchange_failed')
    
    # Store tokens for user
    try:
        user_id = int(state)
        user = User.query.get(user_id)
        if user:
            user.google_calendar_token = json.dumps(token_data)
            db.session.commit()
            logger.info(f"Google Calendar connected for user {user_id}")
            
            # Redirect based on role
            if user.role == 'patient':
                return redirect('/patient/dashboard.html?calendar_connected=true')
            elif user.role == 'doctor':
                return redirect('/doctor/dashboard.html?calendar_connected=true')
            else:
                return redirect('/admin/dashboard.html?calendar_connected=true')
    except (ValueError, TypeError) as e:
        logger.error(f"Invalid state parameter: {e}")
    
    return redirect('/login.html?calendar_error=unknown')


@calendar_bp.route('/status', methods=['GET'])
@token_required
def calendar_status():
    """Check if current user has connected Google Calendar."""
    is_connected = bool(g.current_user.google_calendar_token)
    return jsonify({
        'connected': is_connected,
        'message': 'Calendar connected' if is_connected else 'Calendar not connected'
    }), 200


@calendar_bp.route('/disconnect', methods=['POST'])
@token_required
def disconnect_calendar():
    """Disconnect Google Calendar."""
    g.current_user.google_calendar_token = None
    db.session.commit()
    return jsonify({'message': 'Calendar disconnected'}), 200
