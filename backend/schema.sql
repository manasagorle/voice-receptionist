-- Sakra World Hospital Voice Receptionist — Database Schema
-- Postgres (Supabase)

CREATE TABLE IF NOT EXISTS departments (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS doctors (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    title TEXT NOT NULL,
    department_id INTEGER NOT NULL REFERENCES departments(id),
    sub_specialty TEXT,
    source_profile_url TEXT,
    consult_duration_minutes INTEGER NOT NULL DEFAULT 15,
    -- Days of week the doctor holds OPD, 0=Monday .. 6=Sunday
    working_days INTEGER[] NOT NULL DEFAULT '{0,1,2,3,4,5}',
    opd_start TIME NOT NULL DEFAULT '09:30',
    opd_end TIME NOT NULL DEFAULT '13:00',
    opd_start_evening TIME,            -- some consultants hold a second evening OPD block
    opd_end_evening TIME,
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS patients (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS slots (
    id SERIAL PRIMARY KEY,
    doctor_id INTEGER NOT NULL REFERENCES doctors(id),
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'held', 'booked', 'blocked')),
    UNIQUE(doctor_id, start_time)
);

CREATE INDEX IF NOT EXISTS idx_slots_doctor_status_time ON slots(doctor_id, status, start_time);

CREATE TABLE IF NOT EXISTS appointments (
    id SERIAL PRIMARY KEY,
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    doctor_id INTEGER NOT NULL REFERENCES doctors(id),
    slot_id INTEGER NOT NULL REFERENCES slots(id),
    status TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'cancelled', 'rescheduled', 'completed')),
    reason TEXT,
    confirmation_code TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    cancelled_at TIMESTAMPTZ,
    rescheduled_from_appointment_id INTEGER REFERENCES appointments(id)
);

CREATE INDEX IF NOT EXISTS idx_appointments_patient ON appointments(patient_id);
CREATE INDEX IF NOT EXISTS idx_appointments_confirmation ON appointments(confirmation_code);

-- Call log table — used by the eval harness to pull transcripts/outcomes for scoring
CREATE TABLE IF NOT EXISTS call_logs (
    id SERIAL PRIMARY KEY,
    vapi_call_id TEXT UNIQUE,
    caller_phone TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at TIMESTAMPTZ,
    transcript JSONB,
    tool_calls JSONB,
    outcome TEXT,                 -- booked / rescheduled / cancelled / escalated / abandoned / no_action
    appointment_id INTEGER REFERENCES appointments(id)
);


