"""
Healthcare Appointment Manager — Utility Functions
Slot generation, conflict checking, and helper functions.
"""
from datetime import datetime, timedelta, date, time


def generate_time_slots(working_start, working_end, slot_duration_min):
    """
    Generate all possible time slots for a doctor based on working hours.
    
    Args:
        working_start: str "HH:MM" — start of working hours
        working_end: str "HH:MM" — end of working hours
        slot_duration_min: int — duration per slot in minutes
    
    Returns:
        list of tuples: [(start_time_str, end_time_str), ...]
    """
    slots = []
    start_h, start_m = map(int, working_start.split(':'))
    end_h, end_m = map(int, working_end.split(':'))

    current = datetime(2000, 1, 1, start_h, start_m)
    end_time = datetime(2000, 1, 1, end_h, end_m)

    while current + timedelta(minutes=slot_duration_min) <= end_time:
        slot_end = current + timedelta(minutes=slot_duration_min)
        slots.append((
            current.strftime('%H:%M'),
            slot_end.strftime('%H:%M')
        ))
        current = slot_end

    return slots


def get_available_slots(doctor_profile, target_date, existing_appointments):
    """
    Get available slots for a doctor on a given date.
    Excludes already booked/held slots.
    
    Args:
        doctor_profile: DoctorProfile model instance
        target_date: date object
        existing_appointments: list of Appointment objects for this doctor+date
    
    Returns:
        list of dicts: [{'start_time': 'HH:MM', 'end_time': 'HH:MM', 'available': True}, ...]
    """
    all_slots = generate_time_slots(
        doctor_profile.working_hours_start,
        doctor_profile.working_hours_end,
        doctor_profile.slot_duration_min
    )

    # Count bookings per slot
    booked_slots = {}
    for appt in existing_appointments:
        if appt.status in ('booked', 'held'):
            key = appt.start_time
            booked_slots[key] = booked_slots.get(key, 0) + 1

    available = []
    for start, end in all_slots:
        booked_count = booked_slots.get(start, 0)
        is_available = booked_count < doctor_profile.max_patients_per_slot
        available.append({
            'start_time': start,
            'end_time': end,
            'available': is_available,
            'booked_count': booked_count,
            'max_capacity': doctor_profile.max_patients_per_slot
        })

    return available


def check_slot_available(doctor_profile, target_date, start_time, existing_appointments):
    """
    Check if a specific slot is available for booking.
    
    Returns:
        bool: True if slot is available
    """
    booked_count = 0
    for appt in existing_appointments:
        if appt.start_time == start_time and appt.status in ('booked', 'held'):
            # Check if held slots have expired
            if appt.status == 'held' and appt.held_until:
                if appt.held_until < datetime.utcnow():
                    continue  # Expired hold, don't count
            booked_count += 1

    return booked_count < doctor_profile.max_patients_per_slot


def is_valid_date(date_str):
    """Validate date string format YYYY-MM-DD."""
    try:
        return datetime.strptime(date_str, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


def is_valid_time(time_str):
    """Validate time string format HH:MM."""
    try:
        datetime.strptime(time_str, '%H:%M')
        return True
    except (ValueError, TypeError):
        return False


def is_future_date(target_date):
    """Check if a date is today or in the future."""
    if isinstance(target_date, str):
        target_date = is_valid_date(target_date)
    if target_date is None:
        return False
    return target_date >= date.today()


def format_datetime_display(dt):
    """Format datetime for display."""
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except (ValueError, TypeError):
            return dt
    if isinstance(dt, datetime):
        return dt.strftime('%B %d, %Y at %I:%M %p')
    if isinstance(dt, date):
        return dt.strftime('%B %d, %Y')
    return str(dt)


def format_time_display(time_str):
    """Convert 24h time string to 12h format."""
    try:
        dt = datetime.strptime(time_str, '%H:%M')
        return dt.strftime('%I:%M %p')
    except (ValueError, TypeError):
        return time_str


def parse_frequency_to_hours(frequency_str):
    """
    Parse medication frequency string to hours between doses.
    
    Examples:
        "once daily" -> 24
        "twice daily" -> 12
        "three times daily" -> 8
        "every 6 hours" -> 6
        "every 8 hours" -> 8
    """
    freq = frequency_str.lower().strip()
    
    if 'once daily' in freq or 'once a day' in freq:
        return 24
    elif 'twice daily' in freq or 'twice a day' in freq or '2 times' in freq:
        return 12
    elif 'three times' in freq or '3 times' in freq or 'thrice' in freq:
        return 8
    elif 'four times' in freq or '4 times' in freq:
        return 6
    elif 'every' in freq:
        # Try to extract hours from "every X hours"
        import re
        match = re.search(r'every\s+(\d+)\s*h', freq)
        if match:
            return int(match.group(1))
    
    # Default to twice daily
    return 12
