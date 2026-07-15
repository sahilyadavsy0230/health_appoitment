# System Design Write-Up — Healthcare Appointment & Follow-up Manager

This document details the architectural solutions implemented to solve concurrent scheduling, doctor leave conflicts, temporary slot reservations, and notification delivery guarantees.

---

```mermaid
graph TD
    A[Patient Client] -->|Hold Slot request| B(Flask REST API)
    B -->|Check constraints & write held| C[(SQLite DB)]
    A -->|Submit symptoms| D(Confirm Booking API)
    D -->|Update status, trigger LLM| E(LangChain + Groq LLM)
    D -->|Post calendar event| F(Google Calendar OAuth)
    D -->|Queue notifications| G(Background Scheduler)
    G -->|SMTP SMTP server| H[SMTP Server]
    G -->|Clean expired holds| C
```

---

## 1. Double-Booking Prevention

To guarantee that no slot receives multiple simultaneous bookings under heavy concurrent access, a three-layer transactional validation system is used:

1. **SQLite WAL Mode**: We initialize the database with Write-Ahead Logging (`PRAGMA journal_mode=WAL;`). This decouples database readers from writers, ensuring that lock contentions do not block API threads during read operations, while writing locks serialize updates safely.
2. **Atomic Hold Verification**: All slot check and hold insertion logic is wrapped in atomic transactions with busy timeouts set to 5000ms. The system checks if any existing active appointments (`status` is `'booked'` or `'held'` where `held_until` has not expired) occupy the slot. If slot capacity matches or exceeds the doctor's `max_patients_per_slot` limit, the request is rejected immediately before committing.
3. **Database Unique Constraints**: To act as a final fallback safeguard, database schema rules apply a composite unique constraint index: `db.UniqueConstraint('doctor_id', 'appointment_date', 'start_time', name='uq_doctor_schedule')`. This ensures that even in rare multi-threaded race conditions where check operations bypass concurrent transactions, the database engine enforces integrity by throwing an index collision error, which is caught and handled cleanly.

---

## 2. Slot Hold Mechanism (Temporary Lock)

To prevent another patient from stealing a slot while the current user fills out their symptoms form, a temporary lock mechanism is established:

* **Lifecycle**: When a slot is selected, the client requests a hold via `/api/patient/appointments/hold`. A database record is inserted with `status = 'held'` and `held_until` set to `datetime.utcnow() + timedelta(minutes=5)`.
* **Lock Verification**: While this record exists and its `held_until` timestamp is in the future, the slot is treated as booked for checking routines, blocking others from selecting it.
* **Auto-Expiration Cleaners**: A background daemon job powered by `APScheduler` runs every 60 seconds (`release_expired_holds`). It queries the database for records matching:
  $$\text{status} = \text{'held'} \quad \text{AND} \quad \text{held\_until} < \text{datetime.utcnow()}$$
  Any matching holds are deleted, releasing the slot back into the availability pool without human intervention.
* **Client Handshakes**: If the patient clicks book within 5 minutes, `/api/patient/appointments/book` updates `status = 'booked'` and nullifies `held_until`.

---

## 3. Doctor Leave Conflict Handling

When an administrative operator marks a doctor on leave for a specific date:

1. **Absence Validation**: A `LeaveDay` record is added, blocking slots for the target date immediately.
2. **Identification of Conflicting Bookings**: The transaction queries all appointments matching:
   $$\text{doctor\_id} = \text{target\_id} \quad \text{AND} \quad \text{appointment\_date} = \text{leave\_date} \quad \text{AND} \quad \text{status} = \text{'booked'}$$
3. **Cancellation & Cleanup**:
   * The status of affected bookings is updated to `'cancelled'`.
   * Google Calendar sync events for both patient and doctor are deleted via the Google Calendar API.
   * Any active medication reminders related to those bookings are marked inactive.
4. **Patient Cascade Alerts**: For each cancelled appointment, a custom HTML notification message is compiled and queued in the `Notification` table with `status = 'pending'`, which triggers immediate SMTP delivery.

---

## 4. Notification Failure & Reliability Handlers

To prevent lost emails during SMTP timeouts or transient network drops, the application separates email scheduling from delivery:

* **Transactional Outbox Pattern**: Emails are never sent synchronously inside the HTTP request. Instead, they are written to a `Notification` table:
  * `status`: `'pending'` / `'sent'` / `'failed'`
  * `retry_count`: Incremented on failure.
  * `subject` and `body`: Holds HTML payloads.
* **SMTP Send Loop**: An immediate delivery attempt is made. If it fails, the record status shifts to `'failed'` with `retry_count = 1`.
* **Background Scheduler Re-Queue**: A background retry manager runs every 5 minutes:
  * Queries failed entries: `status = 'failed'` and `retry_count < max_retries` (default 3).
  * Re-attempts SMTP delivery with exponential backoff logic (increasing retry delay).
  * If the count reaches 3, the notification is marked `'failed'` permanently and flagged for admin logs.
