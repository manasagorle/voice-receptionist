"""
Maps each raw scraped doctor (raw_doctors.json, from scrape_doctors.py) to one
of our SUPPORTED_DEPARTMENTS, and attaches a realistic OPD schedule override.

WHY THIS IS A SEPARATE, MANUAL-ISH STEP:
The hospital's site lists 80+ doctors across many specialities (see the
"Select a Speciality" dropdown on the doctors page). Building a fully
automatic department classifier from free-text job titles ("Senior
Consultant - Cardiology (Electrophysiology)" vs "Director - Orthopaedics")
is itself a small NLP problem, and getting it wrong silently would mean the
voice agent confidently sends a patient to the wrong department. For a
demo of this scope we deliberately scope down to a curated set of
departments/doctors with an EXPLICIT, AUDITABLE mapping table below, rather
than trusting a regex to get clinical routing right. If you want to extend
this to more departments, add entries to DOCTOR_DEPARTMENT_MAP and
SUPPORTED_DEPARTMENTS below -- the point is that every mapping decision is
visible in source control, not buried in a heuristic.

USAGE:
    python scrape_doctors.py --out raw_doctors.json
    python map_departments.py --in raw_doctors.json --out ../data/clinic_doctors.json
"""

import argparse
import json

SUPPORTED_DEPARTMENTS = [
    "Cardiology",
    "Orthopaedics",
    "Pulmonology",
    "Gastroenterology",
    "ENT and Head Neck Surgery",
    "Internal Medicine",
    "Dentistry",
    "Neurosurgery",
]

# name (as scraped) -> department, sub_specialty, schedule_override | None
# Schedule overrides model realistic OPD timing conventions (seniority ->
# fewer/longer slots; junior -> more/shorter slots); see seed.py for how
# these are consumed. Times are "HH:MM" strings (24h).
DOCTOR_DEPARTMENT_MAP: dict[str, dict] = {
    "Dr. Adil Sadiq": {
        "department": "Cardiology",
        "sub_specialty": "Cardiothoracic & Vascular Surgery",
        "schedule_override": {
            "consult_duration_minutes": 20,
            "working_days": [0, 2, 4],
            "opd_start": "10:00",
            "opd_end": "13:00",
        },
    },
    "Dr. Bharatraj Banavalikar": {
        "department": "Cardiology",
        "sub_specialty": "Electrophysiology",
        "schedule_override": {
            "consult_duration_minutes": 20,
            "working_days": [1, 3],
            "opd_start": "16:00",
            "opd_end": "19:00",
        },
    },
    "Dr. Deepak Gowda": {
        "department": "Cardiology",
        "sub_specialty": "Cardiothoracic & Vascular Surgery",
        "schedule_override": None,
    },
    "Dr. Chandrashekar P": {
        "department": "Orthopaedics",
        "sub_specialty": "General Orthopaedics",
        "schedule_override": {
            "consult_duration_minutes": 20,
            "working_days": [0, 2, 4],
            "opd_start": "10:00",
            "opd_end": "13:00",
        },
    },
    "Dr. Banarji B.H": {
        "department": "Orthopaedics",
        "sub_specialty": "Shoulder Conditions",
        "schedule_override": {
            "consult_duration_minutes": 15,
            "working_days": [1, 3, 5],
            "opd_start": "09:30",
            "opd_end": "13:30",
        },
    },
    "Dr. Adarsh Babu K": {
        "department": "Orthopaedics",
        "sub_specialty": "General Orthopaedics",
        "schedule_override": {
            "consult_duration_minutes": 15,
            "working_days": [0, 1, 2, 3, 4, 5],
            "opd_start": "09:00",
            "opd_end": "14:00",
        },
    },
    "Dr. Ajay Handa": {
        "department": "Pulmonology",
        "sub_specialty": "Pulmonology & Critical Care",
        "schedule_override": {
            "consult_duration_minutes": 15,
            "working_days": [0, 1, 2, 3, 4],
            "opd_start": "09:30",
            "opd_end": "13:00",
            "opd_start_evening": "17:00",
            "opd_end_evening": "19:00",
        },
    },
    "Dr. Arjunsa H Satapute": {
        "department": "Pulmonology",
        "sub_specialty": "General Pulmonology",
        "schedule_override": None,
    },
    "Dr. Akshay Deshpande": {
        "department": "Gastroenterology",
        "sub_specialty": "Gastroenterology & Hepatology",
        "schedule_override": {
            "consult_duration_minutes": 15,
            "working_days": [0, 1, 2, 3, 4, 5],
            "opd_start": "09:30",
            "opd_end": "13:30",
        },
    },
    "Dr. Amruthesh T.M": {
        "department": "Gastroenterology",
        "sub_specialty": "Gastroenterology & Hepatology",
        "schedule_override": {
            "consult_duration_minutes": 20,
            "working_days": [0, 2, 4],
            "opd_start": "10:00",
            "opd_end": "13:00",
        },
    },
    "Dr. Dali Chandran": {
        "department": "ENT and Head Neck Surgery",
        "sub_specialty": "ENT & Allergy",
        "schedule_override": {
            "consult_duration_minutes": 15,
            "working_days": [0, 1, 2, 3, 4, 5],
            "opd_start": "09:00",
            "opd_end": "13:00",
        },
    },
    "Dr. Botlagunta Bhargavi": {
        "department": "Internal Medicine",
        "sub_specialty": "General Internal Medicine",
        "schedule_override": {
            "consult_duration_minutes": 15,
            "working_days": [0, 1, 2, 3, 4, 5],
            "opd_start": "09:00",
            "opd_end": "14:00",
        },
    },
    "Dr. Balasubramanya K.V": {
        "department": "Dentistry",
        "sub_specialty": "General Dentistry",
        "schedule_override": {
            "consult_duration_minutes": 20,
            "working_days": [0, 1, 2, 3, 4, 5],
            "opd_start": "10:00",
            "opd_end": "13:00",
            "opd_start_evening": "17:00",
            "opd_end_evening": "19:30",
        },
    },
    "Dr. Arjun Srivatsa": {
        "department": "Neurosurgery",
        "sub_specialty": "Brain & Spine Surgery",
        "schedule_override": {
            "consult_duration_minutes": 20,
            "working_days": [1, 3],
            "opd_start": "10:00",
            "opd_end": "13:00",
        },
    },
}


def build_clinic_dataset(raw_doctors: list[dict]) -> dict:
    raw_by_name = {d["name"]: d for d in raw_doctors}
    doctors_out = []

    for name, mapping in DOCTOR_DEPARTMENT_MAP.items():
        raw = raw_by_name.get(name)
        if raw is None:
            print(f"WARNING: '{name}' is in DOCTOR_DEPARTMENT_MAP but was not found "
                  f"in the scraped data. Skipping -- check spelling or re-scrape.")
            continue
        doctors_out.append(
            {
                "name": name,
                "title": raw["raw_title"],
                "department": mapping["department"],
                "sub_specialty": mapping["sub_specialty"],
                "source_profile": raw["profile_url"],
                "schedule_override": mapping["schedule_override"],
            }
        )

    return {
        "clinic": {
            "name": "Sakra World Hospital",
            "address": "SY NO 52/2 & 52/3, Devarabeesanahalli, Varthur Hobli, Bangalore - 560103",
            "phone_primary": "080 4969 4969",
            "phone_tollfree": "1800 202 4969",
            "phone_emergency": "080 4962 4962",
            "source_url": "https://www.sakraworldhospital.com/doctors",
            "notes": (
                "Real multispecialty hospital in Bangalore, India. Doctor names, "
                "titles, and departments are scraped from the public doctors "
                "directory via scraper/scrape_doctors.py. The hospital's actual "
                "booking system (patient.sakraworldhospital.com) is a third-party "
                "JS SPA backed by a private API we do not have access to and "
                "should not reverse-engineer for a live demo. We therefore built "
                "our own scheduling backend with realistic OPD slot conventions "
                "(see backend/app/database/seed.py) rather than depending on or "
                "spoofing their live booking system. Doctor identities, "
                "designations, and department mappings are real and sourced; "
                "only the slot calendar is synthetic-but-realistic."
            ),
        },
        "departments_supported": SUPPORTED_DEPARTMENTS,
        "doctors": doctors_out,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--in", dest="infile", default="raw_doctors.json")
    parser.add_argument("--out", dest="outfile", default="../data/clinic_doctors.json")
    args = parser.parse_args()

    with open(args.infile) as f:
        raw_doctors = json.load(f)

    dataset = build_clinic_dataset(raw_doctors)

    with open(args.outfile, "w") as f:
        json.dump(dataset, f, indent=2)

    print(f"Mapped {len(dataset['doctors'])} doctors across {len(SUPPORTED_DEPARTMENTS)} departments.")
    print(f"Wrote {args.outfile}")


if __name__ == "__main__":
    main()