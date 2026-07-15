"""
Healthcare Appointment Manager — LLM Service
LangChain + Groq integration for pre-visit and post-visit summaries.
"""
import os
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


def get_llm():
    """Initialize the Groq LLM via LangChain."""
    try:
        from langchain_groq import ChatGroq
        
        api_key = os.environ.get('GROQ_API_KEY')
        if not api_key:
            logger.warning("GROQ_API_KEY not set. LLM features will be unavailable.")
            return None
        
        llm = ChatGroq(
            model="llama-3.3-70b-versatile",
            temperature=0.3,
            max_tokens=1024,
            api_key=api_key
        )
        return llm
    except Exception as e:
        logger.error(f"Failed to initialize Groq LLM: {e}")
        return None


def generate_pre_visit_summary(symptoms_text):
    """
    Generate a pre-visit summary from patient symptoms using LLM.
    
    Args:
        symptoms_text: str — patient's symptom description
    
    Returns:
        dict: {
            'urgency_level': 'Low'|'Medium'|'High',
            'chief_complaint': str,
            'suggested_questions': [str, str, str],
            'summary': str,
            'status': 'success'|'failed',
            'error': str|None
        }
    """
    fallback = {
        'urgency_level': 'Medium',
        'chief_complaint': symptoms_text[:100] if symptoms_text else 'Not specified',
        'suggested_questions': [
            'How long have you been experiencing these symptoms?',
            'Have you taken any medication for these symptoms?',
            'Do you have any known allergies or pre-existing conditions?'
        ],
        'summary': f'Patient reports: {symptoms_text}. Please review during consultation.',
        'status': 'failed',
        'error': None
    }

    llm = get_llm()
    if not llm:
        fallback['error'] = 'LLM service unavailable'
        return fallback

    prompt = f"""You are a medical triage assistant. Analyse the following patient symptoms and return a JSON object with exactly these fields:
- "urgency_level": one of "Low", "Medium", or "High"
- "chief_complaint": a single-line summary of the main complaint
- "suggested_questions": an array of exactly 3 relevant questions for the doctor to ask during the visit
- "summary": a 2-3 sentence clinical summary suitable for a doctor to review before the appointment

Respond ONLY with valid JSON, no additional text or markdown formatting.

Patient Symptoms: {symptoms_text}"""

    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = llm.invoke(prompt)
            content = response.content.strip()
            
            # Clean up response — remove markdown code blocks if present
            if content.startswith('```'):
                content = content.split('\n', 1)[1] if '\n' in content else content[3:]
                if content.endswith('```'):
                    content = content[:-3]
                content = content.strip()
            
            result = json.loads(content)
            
            # Validate required fields
            required_fields = ['urgency_level', 'chief_complaint', 'suggested_questions', 'summary']
            for field in required_fields:
                if field not in result:
                    raise ValueError(f"Missing field: {field}")
            
            # Validate urgency level
            if result['urgency_level'] not in ('Low', 'Medium', 'High'):
                result['urgency_level'] = 'Medium'
            
            # Ensure exactly 3 questions
            if not isinstance(result['suggested_questions'], list):
                result['suggested_questions'] = fallback['suggested_questions']
            while len(result['suggested_questions']) < 3:
                result['suggested_questions'].append('Any other concerns you would like to discuss?')
            result['suggested_questions'] = result['suggested_questions'][:3]
            
            result['status'] = 'success'
            result['error'] = None
            return result

        except json.JSONDecodeError as e:
            logger.warning(f"LLM response JSON parse error (attempt {attempt+1}): {e}")
            if attempt == max_retries - 1:
                fallback['error'] = f'Failed to parse LLM response after {max_retries} attempts'
                return fallback
        except Exception as e:
            logger.error(f"LLM pre-visit summary error (attempt {attempt+1}): {e}")
            if attempt == max_retries - 1:
                fallback['error'] = str(e)
                return fallback

    return fallback


def generate_post_visit_summary(clinical_notes, prescription):
    """
    Generate a patient-friendly post-visit summary from doctor's clinical notes.
    
    Args:
        clinical_notes: str — doctor's post-visit notes
        prescription: str — medication prescription
    
    Returns:
        dict: {
            'summary': str — patient-friendly summary,
            'medication_schedule': str — formatted medication schedule,
            'follow_up_steps': str — follow-up instructions,
            'status': 'success'|'failed',
            'error': str|None
        }
    """
    fallback = {
        'summary': f'Your doctor has completed your visit. Clinical notes: {clinical_notes[:200] if clinical_notes else "N/A"}',
        'medication_schedule': prescription if prescription else 'No medications prescribed.',
        'follow_up_steps': 'Please follow your doctor\'s instructions and schedule a follow-up if needed.',
        'status': 'failed',
        'error': None
    }

    llm = get_llm()
    if not llm:
        fallback['error'] = 'LLM service unavailable'
        return fallback

    prompt = f"""You are a patient communication assistant. Convert the following clinical notes and prescription into a patient-friendly summary. Return a JSON object with exactly these fields:
- "summary": A clear, easy-to-understand explanation of the diagnosis and visit outcome (2-3 paragraphs, avoid medical jargon)
- "medication_schedule": A formatted list of medications with dosage, timing, and duration (use bullet points within the string)
- "follow_up_steps": Numbered steps for what the patient should do next (follow-up appointments, lifestyle changes, warning signs to watch for)
- "lifestyle_advice": Any relevant lifestyle recommendations based on the diagnosis

Respond ONLY with valid JSON, no additional text or markdown formatting.

Clinical Notes: {clinical_notes}

Prescription: {prescription if prescription else 'No medications prescribed'}"""

    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = llm.invoke(prompt)
            content = response.content.strip()
            
            # Clean up response
            if content.startswith('```'):
                content = content.split('\n', 1)[1] if '\n' in content else content[3:]
                if content.endswith('```'):
                    content = content[:-3]
                content = content.strip()
            
            result = json.loads(content)
            
            # Validate required fields
            for field in ['summary', 'medication_schedule', 'follow_up_steps']:
                if field not in result:
                    raise ValueError(f"Missing field: {field}")
            
            result['status'] = 'success'
            result['error'] = None
            return result

        except json.JSONDecodeError as e:
            logger.warning(f"LLM response JSON parse error (attempt {attempt+1}): {e}")
            if attempt == max_retries - 1:
                fallback['error'] = f'Failed to parse LLM response after {max_retries} attempts'
                return fallback
        except Exception as e:
            logger.error(f"LLM post-visit summary error (attempt {attempt+1}): {e}")
            if attempt == max_retries - 1:
                fallback['error'] = str(e)
                return fallback

    return fallback


def parse_prescription_medications(prescription_text):
    """
    Use LLM to parse a prescription into structured medication data.
    
    Returns:
        list of dicts: [{'name': str, 'dosage': str, 'frequency': str, 'duration_days': int}, ...]
    """
    fallback = []
    
    if not prescription_text or not prescription_text.strip():
        return fallback

    llm = get_llm()
    if not llm:
        return fallback

    prompt = f"""Parse the following prescription into a JSON array of medication objects. Each object should have:
- "name": medication name
- "dosage": dosage amount (e.g., "500mg", "10ml")
- "frequency": how often to take it (e.g., "twice daily", "every 8 hours", "once daily")
- "duration_days": number of days to take it (integer, default 7 if not specified)

Respond ONLY with a valid JSON array, no additional text.

Prescription: {prescription_text}"""

    try:
        response = llm.invoke(prompt)
        content = response.content.strip()
        
        if content.startswith('```'):
            content = content.split('\n', 1)[1] if '\n' in content else content[3:]
            if content.endswith('```'):
                content = content[:-3]
            content = content.strip()
        
        medications = json.loads(content)
        if isinstance(medications, list):
            return medications
    except Exception as e:
        logger.error(f"Failed to parse prescription: {e}")
    
    return fallback
