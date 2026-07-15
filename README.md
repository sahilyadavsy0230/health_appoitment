# MedVibe — AI-Powered Healthcare Appointment & Follow-up Manager

MedVibe is a premium healthcare management platform that goes beyond booking forms. It provides separate portals for patients, doctors, and administrators with key features including:
- Pre-visit patient symptoms triage using **LangChain & Groq LLMs**.
- Post-visit clinical notes parsing to patient-friendly summaries.
- Dynamic slot booking with concurrency safety and **5-minute lock holds**.
- Cascading doctor leave management.
- Background jobs for **medication reminders** and email retries.
- Full OAuth 2.0 integration with **Google Calendar** for automated event scheduling.

---

## 🛠️ Tech Stack
- **Backend API:** Python Flask, SQLAlchemy, SQLite (WAL mode).
- **Frontend Portal:** HTML5, CSS3 (Premium dark glassmorphic styling), Vanilla JavaScript.
- **AI Integrations:** LangChain with Groq (`llama-3.3-70b-versatile`).
- **Notification Services:** Flask-Mail (SMTP wrapper).
- **OAuth Sync:** Google Calendar API Client.
- **Background Runner:** APScheduler.

---

## 🚀 Step-by-Step Installation Guide

### Prerequisites
- Python 3.10 to 3.14 installed on your host.

### 1. Set Up Virtual Environment & Dependencies
Open your command terminal, navigate to the project directory, and run:

```bash
# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows Powershell:
.\venv\Scripts\Activate.ps1
# macOS/Linux:
source venv/bin/activate

# Install required library bundles
pip install -r backend/requirements.txt
```

### 2. Configure Environment Secrets
Create a `.env` file in the `backend/` folder. Use the template below or copy `backend/.env.example`:

```ini
# Flask configuration
FLASK_SECRET_KEY=generate-a-secure-random-key-here
FLASK_DEBUG=True

# Database URI (SQLite WAL mode is enabled automatically)
DATABASE_URL=sqlite:///healthcare.db

# Groq LLM Credential
GROQ_API_KEY=gsk_your_groq_api_key_here

# SMTP Email Configuration (e.g., Gmail)
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USERNAME=your-sender-email@gmail.com
MAIL_PASSWORD=your-gmail-app-password
MAIL_DEFAULT_SENDER=your-sender-email@gmail.com

# Google Cloud OAuth 2.0 Credentials
GOOGLE_CLIENT_ID=your-google-oauth-client-id
GOOGLE_CLIENT_SECRET=your-google-oauth-client-secret
GOOGLE_REDIRECT_URI=http://localhost:5000/api/calendar/callback
```

### 3. Launch Web Server
Ensure your virtual environment is active, then execute:

```bash
# Navigate to backend and run app
cd backend
python app.py
```
Open **`http://localhost:5000`** in your web browser.

---

## 📅 Google Calendar API Integration Setup Steps

To connect the Google Calendar synchronizer:
1. Open the [Google Cloud Console](https://console.cloud.google.com/).
2. Create a new Cloud Project (e.g. `MedVibe-App`).
3. Search for **Google Calendar API** and click **Enable**.
4. Configure the **OAuth Consent Screen**:
   - Set user type to **External**.
   - Fill in app details (App Name, email address).
   - Under **Scopes**, add `.../auth/calendar.events` (events management).
   - Add test user email addresses (only test users can authenticate in testing status).
5. Generate OAuth Credentials:
   - Navigate to **Credentials** -> **Create Credentials** -> **OAuth Client ID**.
   - Select **Web Application** as application type.
   - Under **Authorized redirect URIs**, add `http://localhost:5000/api/calendar/callback`.
   - Copy the Client ID and Client Secret into your `backend/.env` file.

---

## 🗄️ Database Schema Details

SQLite database tables designed with SQLAlchemy models:
- **`users`**: Contains credential hashes, names, phones, roles (`patient`/`doctor`/`admin`), and Google Calendar authorization tokens.
- **`doctor_profiles`**: Linked to users (1:1). Stores specialization details, shift start/end hours, slot duration, and booking capacities.
- **`appointments`**: Central ledger storing dates, times, statuses (`held`/`booked`/`completed`/`cancelled`), symptom descriptions, clinical notes, prescriptions, and AI summaries.
- **`leave_days`**: Absence calendar dates blocked by administrators.
- **`medication_reminders`**: Tracks patient medications, intake dosages, daily frequencies, and next delivery times.
- **`notifications`**: Outbox register tracking SMTP delivery states, subjects, body bodies, and retry increments.

---

## 🤖 LLM Summarization Prompts

### Pre-Visit Urgency Summaries:
```text
You are a medical triage assistant. Analyse the following patient symptoms and return a JSON object with exactly these fields:
- "urgency_level": one of "Low", "Medium", or "High"
- "chief_complaint": a single-line summary of the main complaint
- "suggested_questions": an array of exactly 3 relevant questions for the doctor to ask during the visit
- "summary": a 2-3 sentence clinical summary suitable for a doctor to review before the appointment

Respond ONLY with valid JSON, no additional text or markdown formatting.

Patient Symptoms: <symptoms>
```

### Post-Visit Patient summaries:
```text
You are a patient communication assistant. Convert the following clinical notes and prescription into a patient-friendly summary. Return a JSON object with exactly these fields:
- "summary": A clear, easy-to-understand explanation of the diagnosis and visit outcome (2-3 paragraphs, avoid medical jargon)
- "medication_schedule": A formatted list of medications with dosage, timing, and duration (use bullet points within the string)
- "follow_up_steps": Numbered steps for what the patient should do next (follow-up appointments, lifestyle changes, warning signs to watch for)
- "lifestyle_advice": Any relevant lifestyle recommendations based on the diagnosis

Respond ONLY with valid JSON, no additional text or markdown formatting.

Clinical Notes: <clinical_notes>
Prescription: <prescription>
```

---

## 📡 API Reference endpoints

### Authentication
- `POST /api/auth/register` - Create patient profile.
- `POST /api/auth/login` - Authenticate users; returns JWT.
- `GET /api/auth/me` - Profile inspector.

### Patient Workflows
- `GET /api/patient/doctors` - Find doctors matching specialization or query criteria.
- `GET /api/patient/doctors/<id>/slots` - Fetch free time slots for a specific date.
- `POST /api/patient/appointments/hold` - Request 5-minute safety lock slot holds.
- `POST /api/patient/appointments/book` - Complete booking with symptom notes.
- `GET /api/patient/appointments` - List patient appointments.
- `PUT /api/patient/appointments/<id>/cancel` - Cancel booked appointments.
- `PUT /api/patient/appointments/<id>/reschedule` - Shift time slot.

### Doctor Workflows
- `GET /api/doctor/appointments` - Fetch doctor appointments list.
- `PUT /api/doctor/appointments/<id>/complete` - Close visit with clinical notes and prescriptions.

### Administrative Workflows
- `POST /api/admin/doctors` - Register new doctor account.
- `POST /api/admin/doctors/<id>/leave` - Mark leave calendar date; cancels conflicts.
- `GET /api/admin/stats` - Total system statistics counts.
