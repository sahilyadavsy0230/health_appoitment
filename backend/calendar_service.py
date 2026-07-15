"""
Healthcare Appointment Manager — Google Calendar Service
Google Calendar API integration with OAuth 2.0.
"""
import os
import json
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# Google Calendar API scopes
SCOPES = ['https://www.googleapis.com/auth/calendar.events']


def get_google_auth_url(user_id):
    """
    Generate Google OAuth 2.0 authorization URL.
    
    Args:
        user_id: int — user ID to include in state parameter
    
    Returns:
        str: authorization URL or None if not configured
    """
    try:
        from google_auth_oauthlib.flow import Flow
        
        client_id = os.environ.get('GOOGLE_CLIENT_ID')
        client_secret = os.environ.get('GOOGLE_CLIENT_SECRET')
        redirect_uri = os.environ.get('GOOGLE_REDIRECT_URI', 'http://localhost:5000/api/calendar/callback')

        if not client_id or not client_secret:
            logger.warning("Google Calendar not configured. Missing client credentials.")
            return None

        client_config = {
            "web": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [redirect_uri]
            }
        }

        flow = Flow.from_client_config(
            client_config,
            scopes=SCOPES,
            redirect_uri=redirect_uri
        )

        auth_url, state = flow.authorization_url(
            access_type='offline',
            include_granted_scopes='true',
            state=str(user_id),
            prompt='consent'
        )

        return auth_url

    except Exception as e:
        logger.error(f"Failed to generate Google auth URL: {e}")
        return None


def handle_google_callback(authorization_response, state):
    """
    Handle the OAuth 2.0 callback and exchange code for tokens.
    
    Args:
        authorization_response: str — full callback URL with auth code
        state: str — state parameter (user_id)
    
    Returns:
        dict: token data or None on failure
    """
    try:
        from google_auth_oauthlib.flow import Flow

        client_id = os.environ.get('GOOGLE_CLIENT_ID')
        client_secret = os.environ.get('GOOGLE_CLIENT_SECRET')
        redirect_uri = os.environ.get('GOOGLE_REDIRECT_URI', 'http://localhost:5000/api/calendar/callback')

        client_config = {
            "web": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [redirect_uri]
            }
        }

        flow = Flow.from_client_config(
            client_config,
            scopes=SCOPES,
            redirect_uri=redirect_uri
        )

        flow.fetch_token(authorization_response=authorization_response)
        credentials = flow.credentials

        token_data = {
            'token': credentials.token,
            'refresh_token': credentials.refresh_token,
            'token_uri': credentials.token_uri,
            'client_id': credentials.client_id,
            'client_secret': credentials.client_secret,
            'scopes': list(credentials.scopes),
            'expiry': credentials.expiry.isoformat() if credentials.expiry else None
        }

        return token_data

    except Exception as e:
        logger.error(f"Google OAuth callback failed: {e}")
        return None


def get_calendar_service(user):
    """
    Build a Google Calendar service object from stored user tokens.
    
    Args:
        user: User model instance with google_calendar_token
    
    Returns:
        Google Calendar service or None
    """
    try:
        if not user.google_calendar_token:
            return None

        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        token_data = json.loads(user.google_calendar_token)

        credentials = Credentials(
            token=token_data.get('token'),
            refresh_token=token_data.get('refresh_token'),
            token_uri=token_data.get('token_uri', 'https://oauth2.googleapis.com/token'),
            client_id=token_data.get('client_id', os.environ.get('GOOGLE_CLIENT_ID')),
            client_secret=token_data.get('client_secret', os.environ.get('GOOGLE_CLIENT_SECRET')),
            scopes=token_data.get('scopes', SCOPES)
        )

        service = build('calendar', 'v3', credentials=credentials)
        return service

    except Exception as e:
        logger.error(f"Failed to build Calendar service for user {user.id}: {e}")
        return None


def create_calendar_event(user, appointment):
    """
    Create a Google Calendar event for an appointment.
    
    Args:
        user: User model instance
        appointment: Appointment model instance
    
    Returns:
        str: event ID or None on failure
    """
    try:
        service = get_calendar_service(user)
        if not service:
            logger.info(f"Calendar not connected for user {user.id}. Skipping event creation.")
            return None

        doctor_name = appointment.doctor_profile_rel.user.name if appointment.doctor_profile_rel else 'Doctor'
        patient_name = appointment.patient.name if appointment.patient else 'Patient'

        # Build datetime strings
        appt_date = appointment.appointment_date.isoformat()
        start_dt = f"{appt_date}T{appointment.start_time}:00"
        end_dt = f"{appt_date}T{appointment.end_time}:00"

        if user.role == 'patient':
            summary = f"Doctor Appointment — Dr. {doctor_name}"
            description = f"Appointment with Dr. {doctor_name}\nSpecialisation: {appointment.doctor_profile_rel.specialisation if appointment.doctor_profile_rel else 'N/A'}"
        else:
            summary = f"Patient Appointment — {patient_name}"
            description = f"Appointment with {patient_name}\nUrgency: {appointment.urgency_level or 'Not assessed'}"

        event = {
            'summary': summary,
            'description': description,
            'start': {
                'dateTime': start_dt,
                'timeZone': 'Asia/Kolkata',
            },
            'end': {
                'dateTime': end_dt,
                'timeZone': 'Asia/Kolkata',
            },
            'reminders': {
                'useDefault': False,
                'overrides': [
                    {'method': 'popup', 'minutes': 60},
                    {'method': 'email', 'minutes': 1440},
                ],
            },
        }

        created_event = service.events().insert(calendarId='primary', body=event).execute()
        logger.info(f"Calendar event created: {created_event.get('id')} for user {user.id}")
        return created_event.get('id')

    except Exception as e:
        logger.error(f"Failed to create calendar event for user {user.id}: {e}")
        return None


def update_calendar_event(user, event_id, appointment):
    """Update an existing Google Calendar event."""
    try:
        service = get_calendar_service(user)
        if not service or not event_id:
            return False

        doctor_name = appointment.doctor_profile_rel.user.name if appointment.doctor_profile_rel else 'Doctor'
        patient_name = appointment.patient.name if appointment.patient else 'Patient'

        appt_date = appointment.appointment_date.isoformat()
        start_dt = f"{appt_date}T{appointment.start_time}:00"
        end_dt = f"{appt_date}T{appointment.end_time}:00"

        event = service.events().get(calendarId='primary', eventId=event_id).execute()

        event['start'] = {'dateTime': start_dt, 'timeZone': 'Asia/Kolkata'}
        event['end'] = {'dateTime': end_dt, 'timeZone': 'Asia/Kolkata'}

        service.events().update(calendarId='primary', eventId=event_id, body=event).execute()
        logger.info(f"Calendar event updated: {event_id}")
        return True

    except Exception as e:
        logger.error(f"Failed to update calendar event {event_id}: {e}")
        return False


def delete_calendar_event(user, event_id):
    """Delete a Google Calendar event."""
    try:
        service = get_calendar_service(user)
        if not service or not event_id:
            return False

        service.events().delete(calendarId='primary', eventId=event_id).execute()
        logger.info(f"Calendar event deleted: {event_id}")
        return True

    except Exception as e:
        logger.error(f"Failed to delete calendar event {event_id}: {e}")
        return False
