"""
Clinical Decision Support System - Compact View
"""

import streamlit as st
import json
import os
from datetime import datetime
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from guidelines.antenatal_care import get_appointment_by_week, check_antenatal_red_flags

st.set_page_config(page_title="Clinical Decision Support", page_icon="🏥", layout="wide")

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
HISTORY_FILE = os.path.join(DATA_DIR, "conversation_history.json")
os.makedirs(DATA_DIR, exist_ok=True)

def load_json(fp, default):
    try:
        return json.load(open(fp)) if os.path.exists(fp) else default
    except:
        return default

def save_json(fp, data):
    json.dump(data, open(fp, 'w'), indent=2, default=str)

if "history" not in st.session_state:
    st.session_state.history = load_json(HISTORY_FILE, [])
if "current_patient" not in st.session_state:
    st.session_state.current_patient = None
if "current_recs" not in st.session_state:
    st.session_state.current_recs = None
if "current_patient_name" not in st.session_state:
    st.session_state.current_patient_name = ""
if "current_weeks" not in st.session_state:
    st.session_state.current_weeks = None
if "guideline_responses" not in st.session_state:
    st.session_state.guideline_responses = {}

# Compact patient database
PATIENTS = {
    "P005": {"name": "Emma Davis", "age": 32, "weeks": 16, "parity": "G2P1",
             "risks": ["Previous pre-eclampsia"], "labs": {"Hb": 108, "BP": "125/80"}},
    "P006": {"name": "Lisa Martinez", "age": 35, "weeks": 12, "parity": "G3P2",
             "risks": ["BMI 38.5", "Previous GDM"], "labs": {"Hb": 125, "BP": "130/85"}},
    "P007": {"name": "Rachel Green", "age": 30, "weeks": 20, "parity": "G1P0",
             "risks": ["DCDA twins", "Rh negative"], "labs": {"Hb": 105, "BP": "115/70"}},
    "P008": {"name": "Priya Patel", "age": 34, "weeks": 30, "parity": "G2P1",
             "risks": ["GDM diagnosed"], "labs": {"Hb": 118, "BP": "122/78"}},
    "P009": {"name": "Amy Wilson", "age": 27, "weeks": 34, "parity": "G1P0",
             "risks": ["Reduced movements"], "labs": {"Hb": 112, "BP": "118/74"}},
    "P010": {"name": "Fatima Ahmed", "age": 29, "weeks": 28, "parity": "G4P3",
             "risks": ["Anaemia Hb 92"], "labs": {"Hb": 92, "BP": "110/65"}},
    "P011": {"name": "Sophie Brown", "age": 31, "weeks": 41, "parity": "G2P1",
             "risks": ["Postdates"], "labs": {"Hb": 120, "BP": "115/72"}},
    "P012": {"name": "Hannah Clarke", "age": 33, "weeks": 36, "parity": "G1P0",
             "risks": ["Breech"], "labs": {"Hb": 116, "BP": "112/68"}},
}

def parse_input(text):
    text_lower = text.lower()
    result = {"weeks": None, "risks": [], "symptoms": []}

    # Extract weeks
    m = re.search(r'(\d+)\s*weeks?', text_lower)
    if m:
        result["weeks"] = int(m.group(1))

    # Extract risks
    risk_map = {
        "pre-eclampsia": "Previous pre-eclampsia", "preeclampsia": "Previous pre-eclampsia",
        "gdm": "GDM risk", "gestational diabetes": "GDM risk", "bmi 3": "High BMI",
        "twins": "Multiple pregnancy", "rh neg": "Rh negative",
        "anaemia": "Anaemia", "anemia": "Anaemia", "hb 9": "Anaemia",
        "reduced movement": "Reduced movements", "breech": "Breech",
        "postdates": "Postdates", "41 week": "Postdates", "42 week": "Postdates"
    }
    for kw, risk in risk_map.items():
        if kw in text_lower and risk not in result["risks"]:
            result["risks"].append(risk)

    # Symptoms
    for s in ["headache", "visual", "bleeding", "pain", "swelling"]:
        if s in text_lower:
            result["symptoms"].append(s)

    return result

# Guideline URLs
GUIDELINES = {
    "NG201": ("NICE NG201 - Antenatal Care", "https://www.nice.org.uk/guidance/ng201"),
    "NG133": ("NICE NG133 - Hypertension in Pregnancy", "https://www.nice.org.uk/guidance/ng133"),
    "NG3": ("NICE NG3 - Diabetes in Pregnancy", "https://www.nice.org.uk/guidance/ng3"),
    "NG137": ("NICE NG137 - Twin/Triplet Pregnancy", "https://www.nice.org.uk/guidance/ng137"),
    "NG207": ("NICE NG207 - Inducing Labour", "https://www.nice.org.uk/guidance/ng207"),
    "GTG57": ("RCOG GTG 57 - Reduced Fetal Movements", "https://www.rcog.org.uk/guidance/browse-all-guidance/green-top-guidelines/reduced-fetal-movements-green-top-guideline-no-57/"),
    "GTG20a": ("RCOG GTG 20a - ECV", "https://www.rcog.org.uk/guidance/browse-all-guidance/green-top-guidelines/external-cephalic-version-and-reducing-the-incidence-of-term-breech-presentation-green-top-guideline-no-20a/"),
    "GTG20b": ("RCOG GTG 20b - Breech Birth", "https://www.rcog.org.uk/guidance/browse-all-guidance/green-top-guidelines/management-of-breech-presentation-green-top-guideline-no-20b/"),
}

def get_guideline_link(ref):
    """Convert ref code to markdown link"""
    code = ref.split()[0] if ref else ""
    for key, (name, url) in GUIDELINES.items():
        if key in code:
            return f"[{ref}]({url})"
    return ref

def get_recommendations(weeks, risks, symptoms):
    """Generate recommendations structured per hackathon template"""
    recs = {
        "summary": "",
        "guidelines": [],      # List of {name, description, actions: [{prompt, ref}]}
        "investigations": [],  # List of {test, timing, ref}
        "management": [],      # List of {action, details, ref}
        "timeline": [],        # List of {timing, appointment, notes}
        "alerts": [],          # Urgent items
    }

    risk_list = [r.lower() for r in risks]

    # RED FLAGS - Always check first
    if symptoms:
        if "bleeding" in symptoms:
            recs["alerts"].append({"alert": "Vaginal bleeding - urgent assessment required", "ref": "NG201"})
        if "headache" in symptoms or "visual" in symptoms:
            recs["alerts"].append({"alert": "Possible pre-eclampsia - check BP urgently", "ref": "NG133"})

    # ANAEMIA PATHWAY (from Antenatal Care Schedule)
    # Thresholds: 1st trimester <110g/l, 2nd/3rd trimester <105g/l
    if any("anaemia" in r or "anemia" in r or "hb 9" in r or "hb 8" in r or "hb 7" in r for r in risk_list):
        recs["summary"] = "Patient has anaemia. Guidelines recommend iron supplementation and monitoring."
        recs["guidelines"].append({
            "name": "Anaemia in Pregnancy",
            "description": "Your patient is anaemic. The guideline recommends iron treatment with follow-up.",
            "actions": [
                {"prompt": "Start oral iron (unless known haemoglobinopathy - check ferritin first)?", "ref": "NG201"},
                {"prompt": "Order haematinics (serum ferritin) if not already done?", "ref": "NG201"},
                {"prompt": "Refer to ANC if Hb <70g/l or symptomatic?", "ref": "Local Guidelines"},
            ]
        })
        recs["investigations"].extend([
            {"test": "FBC", "timing": "Booking, 28 weeks, 34 weeks", "ref": "NG201"},
            {"test": "Serum ferritin and haematinics", "timing": "If indicated, check haemoglobinopathies from booking", "ref": "NG201"},
            {"test": "Repeat FBC", "timing": "2-4 weeks post-treatment initiation", "ref": "NG201"},
        ])
        recs["management"].extend([
            {"action": "Oral iron BD", "details": "Unless known haemoglobinopathy then measure ferritin first, start only if <30ug/l", "ref": "NG201"},
            {"action": "Ferinject IV iron", "details": "If not tolerating oral iron", "ref": "Local Guidelines"},
            {"action": "Dietary advice", "details": "Iron-rich foods, vitamin C with meals", "ref": "NG201"},
        ])
        recs["timeline"].extend([
            {"timing": "In 2-4 weeks", "appointment": "Repeat haematinics", "notes": "Check treatment response"},
            {"timing": "If Hb <80g/l", "appointment": "Growth scans 4-weekly until birth", "notes": "Monitor fetal growth"},
        ])

    # GDM / HIGH BMI PATHWAY (from Antenatal Care Schedule)
    if any("gdm" in r or "diabetes" in r for r in risk_list):
        recs["summary"] = "Patient has risk factors for or diagnosed gestational diabetes. Joint diabetes care recommended."
        recs["guidelines"].append({
            "name": "Gestational Diabetes",
            "description": "GDM requires glucose monitoring and possible treatment escalation.",
            "actions": [
                {"prompt": "Arrange OGTT if previous GDM (at booking) or at 24-28 weeks if risk factors?", "ref": "NG3"},
                {"prompt": "Commence home glucose monitoring (HGM)?", "ref": "NG3"},
                {"prompt": "Refer to joint diabetes clinic if GDM confirmed?", "ref": "NG3"},
            ]
        })
        recs["investigations"].extend([
            {"test": "OGTT 75g", "timing": "At booking if previous GDM; 24-28 weeks if BMI>=30 or other risk factors", "ref": "NG3"},
            {"test": "HbA1c", "timing": "If diagnosis in 1st/2nd trimester and RBS >=7", "ref": "Local Guidelines"},
        ])
        recs["management"].extend([
            {"action": "Home glucose monitoring", "details": "Targets: fasting <5.3 mmol/L, 1hr post-meal <7.8 mmol/L", "ref": "NG3"},
            {"action": "Dietitian referral", "details": "First trimester ideally", "ref": "NG3"},
            {"action": "Metformin", "details": "If targets not met with diet alone", "ref": "NG3"},
        ])
        recs["timeline"].extend([
            {"timing": "2-3 weekly", "appointment": "Remote diabetes review", "notes": "Until delivery"},
            {"timing": "31-33 weeks", "appointment": "Birth preparation class", "notes": "DSM preparation"},
            {"timing": "36 weeks", "appointment": "Obstetric review", "notes": "Mode of birth and IOL discussion"},
            {"timing": "39-40+6 weeks", "appointment": "IOL", "notes": "GDM on treatment: 39-40+0; GDM on diet: 40+0-40+6"},
        ])
        # Add growth scans
        if weeks and weeks >= 28:
            recs["timeline"].append({"timing": "4-weekly from 28 weeks", "appointment": "Growth scan", "notes": "Until birth"})

    if any("bmi" in r for r in risk_list):
        bmi_high = any("bmi 4" in r or "bmi>40" in r or "bmi 38" in r or "bmi 35" in r for r in risk_list)
        recs["guidelines"].append({
            "name": "Raised BMI in Pregnancy",
            "description": "High BMI requires additional monitoring and VTE assessment.",
            "actions": [
                {"prompt": "Complete VTE and FGR risk assessment at booking?", "ref": "NG201"},
                {"prompt": "Offer Vitamin D 25mcg or 1000IU?", "ref": "NG201"},
                {"prompt": "Refer to dietician?", "ref": "Local Guidelines"},
                {"prompt": "Consider LMWH prophylaxis from 28 weeks?", "ref": "NG201"},
            ]
        })
        recs["investigations"].append({"test": "OGTT", "timing": "24-28 weeks", "ref": "NG3"})
        recs["management"].append({"action": "Anaesthetic review", "details": "32 weeks for BMI >40", "ref": "Local Guidelines"})
        recs["timeline"].extend([
            {"timing": "16 weeks", "appointment": "Obstetrician ANC", "notes": "Counselling +/- dietician referral"},
            {"timing": "28 weeks", "appointment": "Review", "notes": "+/- commence LMWH"},
            {"timing": "32 and 36 weeks", "appointment": "Obstetrician ANC", "notes": "Discuss postpartum prophylaxis"},
            {"timing": "4-weekly from 32 weeks", "appointment": "Growth scan", "notes": "Until birth"},
        ])

    # PRE-ECLAMPSIA PATHWAY (Previous PET from Antenatal Care Schedule)
    if any("pre-eclampsia" in r or "preeclampsia" in r or "pet" in r for r in risk_list):
        recs["summary"] = "Patient has history of pre-eclampsia. Aspirin prophylaxis and enhanced monitoring required."
        recs["guidelines"].append({
            "name": "Previous Pre-eclampsia",
            "description": "History of PET requires aspirin prophylaxis and individualised surveillance.",
            "actions": [
                {"prompt": "Start Aspirin 150mg nocte from 12 weeks?", "ref": "NG133"},
                {"prompt": "Arrange Obstetrician ANC within 2 weeks of booking?", "ref": "NG133"},
                {"prompt": "Use digital BP at all appointments?", "ref": "Local Guidelines"},
            ]
        })
        recs["investigations"].extend([
            {"test": "Anomaly scan + uterine artery doppler", "timing": "20 weeks", "ref": "NG133"},
            {"test": "BP and urine", "timing": "Each visit, 2-4 weekly intervals", "ref": "NG133"},
        ])
        recs["management"].extend([
            {"action": "Aspirin 150mg nocte", "details": "Start at 12 weeks, continue to 36 weeks", "ref": "NG133"},
            {"action": "Consultant-led care", "details": "Individualised plan based on previous severity", "ref": "NG133"},
        ])
        recs["timeline"].extend([
            {"timing": "If Normal UA PI + EFW >10th", "appointment": "Serial scan from 32 weeks", "notes": ""},
            {"timing": "If Abnormal UA PI + EFW >10th", "appointment": "Serial scan from 28 weeks", "notes": "Every 2-4 weeks"},
            {"timing": "If EFW <10th at anomaly", "appointment": "FMU referral", "notes": ""},
        ])

    # TWINS PATHWAY (from Antenatal Care Schedule)
    if any("twin" in r or "dcda" in r or "mcda" in r or "multiple" in r for r in risk_list):
        is_dcda = any("dcda" in r for r in risk_list)
        is_mcda = any("mcda" in r for r in risk_list)

        recs["summary"] = f"{'DCDA' if is_dcda else 'MCDA' if is_mcda else 'Twin'} pregnancy requires specialist monitoring and earlier delivery planning."

        if is_dcda:
            recs["guidelines"].append({
                "name": "DCDA Twin Pregnancy",
                "description": "Dichorionic diamniotic twins - 4-weekly scans, aim delivery at 37 weeks.",
                "actions": [
                    {"prompt": "Aspirin 150mg if another risk factor present?", "ref": "NG137"},
                    {"prompt": "Folic acid 5mg throughout pregnancy?", "ref": "NG137"},
                    {"prompt": "Consider Vitamin D supplementation?", "ref": "NG137"},
                    {"prompt": "Refer to infant feeding and anaesthetist at 28 weeks?", "ref": "NG137"},
                ]
            })
            recs["timeline"].extend([
                {"timing": "16 weeks", "appointment": "Obstetric ANC", "notes": "Counselling, risk assessment"},
                {"timing": "20 weeks", "appointment": "Anomaly scan + cervical length", "notes": ""},
                {"timing": "4-weekly from 24 weeks", "appointment": "Growth scan", "notes": "Until birth"},
                {"timing": "34 weeks", "appointment": "Mode of birth discussion", "notes": ""},
                {"timing": "37+0-37+6 weeks", "appointment": "Delivery", "notes": "Aim delivery"},
            ])
        elif is_mcda:
            recs["guidelines"].append({
                "name": "MCDA Twin Pregnancy",
                "description": "Monochorionic diamniotic twins - 2-weekly scans for TTTS, aim delivery at 36 weeks.",
                "actions": [
                    {"prompt": "Refer to FMU?", "ref": "NG137"},
                    {"prompt": "Aspirin 150mg if another risk factor present?", "ref": "NG137"},
                    {"prompt": "Folic acid 5mg throughout pregnancy?", "ref": "NG137"},
                ]
            })
            recs["timeline"].extend([
                {"timing": "16 weeks", "appointment": "Obstetric ANC + FMU referral", "notes": ""},
                {"timing": "16-20 weeks", "appointment": "Cervical length scan", "notes": ""},
                {"timing": "2-weekly from 16 weeks", "appointment": "TTTS surveillance scan", "notes": "Check every scan"},
                {"timing": "20-22 weeks", "appointment": "Anomaly + fetal ECHO", "notes": ""},
                {"timing": "32 weeks", "appointment": "Mode of birth discussion", "notes": ""},
                {"timing": "36+0-36+6 weeks", "appointment": "Delivery", "notes": "Aim delivery"},
            ])

        recs["investigations"].extend([
            {"test": "Dating scan including chorionicity, NT, aneuploidy", "timing": "11-14 weeks", "ref": "NG137"},
            {"test": "BP and urine", "timing": "20, 24, 28 weeks then 2-weekly", "ref": "NG137"},
            {"test": "FBC", "timing": "24, 28 and 34 weeks", "ref": "NG137"},
        ])

    # RH NEGATIVE (Maternal antibodies from Antenatal Care Schedule)
    if any("rh neg" in r or "rh-neg" in r for r in risk_list):
        recs["guidelines"].append({
            "name": "Rh Negative Status",
            "description": "Rh negative requires Anti-D prophylaxis and antibody monitoring.",
            "actions": [
                {"prompt": "Arrange Anti-D 1500 IU at 28 weeks?", "ref": "NG201"},
                {"prompt": "Order fetal cell-free DNA if Rh negative?", "ref": "NG201"},
            ]
        })
        recs["investigations"].extend([
            {"test": "G&S - check for antibodies", "timing": "Booking", "ref": "NG201"},
            {"test": "Antibody screen", "timing": "Repeat at 28 weeks if no clinically significant Ab", "ref": "NG201"},
        ])
        recs["management"].append({"action": "Anti-D 1500 IU", "details": "At 28 weeks routine prophylaxis", "ref": "NG201"})

    # REDUCED FETAL MOVEMENTS (from Antenatal Care Schedule)
    if any("movement" in r or "rfm" in r for r in risk_list):
        recs["alerts"].append({"alert": "Reduced fetal movements - same day assessment required", "ref": "RCOG GTG57"})
        recs["summary"] = "Reduced fetal movements requires urgent assessment based on gestation."

        if weeks and weeks < 24:
            recs["guidelines"].append({
                "name": "Reduced Fetal Movements <24 weeks",
                "description": "Check FHR with sonicaid. No routine CTG or ultrasound indicated.",
                "actions": [
                    {"prompt": "Check FHR with sonicaid?", "ref": "GTG57"},
                    {"prompt": "FMU referral if never felt movements?", "ref": "GTG57"},
                ]
            })
        elif weeks and weeks >= 28:
            recs["guidelines"].append({
                "name": "Reduced Fetal Movements >28 weeks",
                "description": "Requires SFH measurement and CTG. Ultrasound if risk factors or recurrent RFM.",
                "actions": [
                    {"prompt": "Perform SFH measurement?", "ref": "GTG57"},
                    {"prompt": "Perform CTG (minimum 20 minutes)?", "ref": "GTG57"},
                    {"prompt": "Arrange growth scan if risk factors for stillbirth/FGR or recurrent RFM?", "ref": "GTG57"},
                ]
            })
            recs["investigations"].append({"test": "Growth scan", "timing": "Within 24 hours if persistent RFM or high-risk", "ref": "GTG57"})

        recs["management"].append({"action": "CTG monitoring", "details": "Minimum 20 minutes, senior review if abnormal", "ref": "GTG57"})

    # POSTDATES (from routine care guidelines)
    if any("postdates" in r or "41 week" in r or "42 week" in r for r in risk_list) or (weeks and weeks >= 41):
        recs["summary"] = "Post-dates pregnancy. Offer membrane sweep and discuss IOL options."
        recs["guidelines"].append({
            "name": "Post-dates Pregnancy",
            "description": "Offer membrane sweep and IOL discussion.",
            "actions": [
                {"prompt": "Offer membrane sweep?", "ref": "NG207"},
                {"prompt": "Discuss and book IOL for 41+0 to 42+0?", "ref": "NG207"},
            ]
        })
        recs["management"].extend([
            {"action": "Membrane sweep", "details": "40w (nulliparous) / 41w (all women)", "ref": "NG207"},
            {"action": "IOL discussion", "details": "Book IOL between 41+0 and 42+0 if accepted", "ref": "NG207"},
        ])
        recs["timeline"].append({"timing": "If IOL declined", "appointment": "Twice-weekly CTG + AFI from 42 weeks", "notes": "Daily movement monitoring"})

    # BREECH (from Antenatal Care Schedule)
    if any("breech" in r for r in risk_list):
        recs["summary"] = "Breech presentation confirmed. Discuss ECV options."
        recs["guidelines"].append({
            "name": "Breech Presentation",
            "description": "Offer ECV at 36-37 weeks or discuss alternative birth options.",
            "actions": [
                {"prompt": "Confirm presentation with ultrasound?", "ref": "GTG20a"},
                {"prompt": "Offer ECV at 36-37 weeks?", "ref": "GTG20a"},
                {"prompt": "If ECV declined, discuss vaginal breech vs caesarean?", "ref": "GTG20b"},
            ]
        })
        recs["investigations"].append({"test": "FBC + G&S", "timing": "Before ECV", "ref": "GTG20a"})
        recs["management"].append({"action": "Anti-D", "details": "If Rh negative, give after ECV", "ref": "GTG20a"})

    # Default routine care timeline if no specific risks
    if not recs["timeline"] and weeks:
        recs["summary"] = recs["summary"] or "Routine antenatal care pathway."
        # Routine care from Antenatal Care Schedule
        routine_timeline = [
            {"timing": "Booking (1st trimester)", "appointment": "SGA and VTE risk assessment, vaccine info", "notes": ""},
            {"timing": "11+2 - 14+1 weeks", "appointment": "Dating scan + NT (and bloods)", "notes": ""},
            {"timing": "16 weeks (14-18)", "appointment": "Mode of birth discussion", "notes": ""},
            {"timing": "18+0 - 20+6 weeks", "appointment": "Anomaly scan + placental location", "notes": ""},
            {"timing": "25 weeks", "appointment": "Primiparous only", "notes": ""},
            {"timing": "28 weeks", "appointment": "FBC, G&S, Anti-D if Rh-ve, SFH", "notes": ""},
            {"timing": "31 weeks", "appointment": "Primiparous only", "notes": ""},
            {"timing": "34 weeks", "appointment": "FBC, OASI discussion", "notes": ""},
            {"timing": "36 weeks", "appointment": "Routine review", "notes": ""},
            {"timing": "38 weeks", "appointment": "Routine review", "notes": ""},
            {"timing": "39 weeks", "appointment": "Offer sweep", "notes": ""},
            {"timing": "40 weeks", "appointment": "Primiparous only", "notes": ""},
            {"timing": "41 weeks", "appointment": "Offer IOL", "notes": ""},
        ]
        # Filter to show relevant appointments based on current gestation
        recs["timeline"] = [t for t in routine_timeline if not weeks or _parse_week_from_timing(t["timing"]) >= weeks - 2]

    return recs

def _parse_week_from_timing(timing):
    """Extract approximate week number from timing string"""
    import re
    m = re.search(r'(\d+)', timing)
    return int(m.group(1)) if m else 0

def format_summary(recs, patient="", weeks=None):
    """Format summary per hackathon template structure"""
    lines = [f"SUMMARY | {datetime.now().strftime('%d/%m/%Y %H:%M')}"]
    if patient:
        lines.append(f"Patient: {patient}" + (f" | {weeks}w gestation" if weeks else ""))

    if recs["summary"]:
        lines.append(f"\n{recs['summary']}")

    if recs["alerts"]:
        lines.append("\n⚠️ ALERTS:")
        for a in recs["alerts"]:
            lines.append(f"  - {a['alert']} [{a['ref']}]")

    if recs["guidelines"]:
        lines.append("\n📋 GUIDELINES:")
        for g in recs["guidelines"]:
            lines.append(f"  {g['name']}: {g['description']}")

    if recs["investigations"]:
        lines.append("\n🧪 INVESTIGATIONS:")
        for inv in recs["investigations"]:
            lines.append(f"  □ {inv['test']} - {inv['timing']} [{inv['ref']}]")

    if recs["management"]:
        lines.append("\n💊 MANAGEMENT:")
        for m in recs["management"]:
            lines.append(f"  □ {m['action']} - {m['details']} [{m['ref']}]")

    if recs["timeline"]:
        lines.append("\n📅 TIMELINE:")
        for t in recs["timeline"]:
            note = f" ({t['notes']})" if t.get('notes') else ""
            lines.append(f"  {t['timing']}: {t['appointment']}{note}")

    return "\n".join(lines)

# === UI ===

st.title("Clinical Decision Support")

# Sidebar - compact
with st.sidebar:
    st.subheader("Patient")
    opts = ["None"] + [f"{k}: {v['name']} ({v['weeks']}w)" for k, v in PATIENTS.items()]

    # Get current index for selectbox
    current_idx = 0
    if st.session_state.current_patient:
        for i, opt in enumerate(opts):
            if opt.startswith(st.session_state.current_patient):
                current_idx = i
                break

    sel = st.selectbox("Select", opts, index=current_idx, label_visibility="collapsed")

    if sel != "None":
        pid = sel.split(":")[0]
        st.session_state.current_patient = pid
        p = PATIENTS[pid]
        st.success(f"**{p['name']}** | {p['age']}y | {p['parity']} | {p['weeks']}w")
        if p["risks"]:
            st.warning(" | ".join(p["risks"]))
        st.caption(f"Labs: Hb {p['labs']['Hb']}, BP {p['labs']['BP']}")
    else:
        st.session_state.current_patient = None

# Quick buttons - single row (with patient auto-select)
cols = st.columns(6)
scenarios = [
    ("Pre-eclampsia", "16 weeks with previous pre-eclampsia", "P005"),  # Emma Davis
    ("GDM Risk", "12 weeks, BMI 38, previous GDM", "P006"),  # Lisa Martinez
    ("RFM", "34 weeks reduced movements", "P009"),  # Amy Wilson
    ("Twins", "DCDA twins 20 weeks, Rh negative", "P007"),  # Rachel Green
    ("Anaemia", "28 weeks Hb 92", "P010"),  # Fatima Ahmed
    ("Postdates", "41 weeks, discuss IOL", "P011"),  # Sophie Brown
]
for i, (label, q, patient_id) in enumerate(scenarios):
    if cols[i].button(label, use_container_width=True):
        st.session_state.quick = q
        st.session_state.current_patient = patient_id
        st.session_state.auto_analyze = True
        st.rerun()

# Input
default = st.session_state.pop("quick", "")
query = st.text_input("Enter clinical query:", value=default,
                       placeholder="e.g., 16 weeks with previous pre-eclampsia, what monitoring?")

# Auto-analyze if triggered by quick button
auto_analyze = st.session_state.pop("auto_analyze", False)
analyze_clicked = st.button("Analyze", type="primary")

if (analyze_clicked or auto_analyze) and (query or default):
    actual_query = query if query else default
    parsed = parse_input(actual_query)

    # Merge patient data
    patient_name = ""
    if st.session_state.current_patient:
        p = PATIENTS[st.session_state.current_patient]
        patient_name = p["name"]
        if not parsed["weeks"]:
            parsed["weeks"] = p["weeks"]
        parsed["risks"].extend([r for r in p["risks"] if r not in parsed["risks"]])

    recs = get_recommendations(parsed["weeks"], parsed["risks"], parsed["symptoms"])

    # Store in session state for persistence
    st.session_state.current_recs = recs
    st.session_state.current_patient_name = patient_name
    st.session_state.current_weeks = parsed["weeks"]
    st.session_state.guideline_responses = {}  # Reset responses for new analysis

    # Save history
    st.session_state.history.append({"ts": datetime.now().isoformat(), "q": actual_query, "risks": parsed["risks"]})
    save_json(HISTORY_FILE, st.session_state.history[-50:])

# Display results if we have them
if st.session_state.current_recs:
    recs = st.session_state.current_recs
    patient_name = st.session_state.current_patient_name

    st.divider()

    # === STRUCTURED OUTPUT PER HACKATHON TEMPLATE ===

    # Summary section
    if recs["summary"]:
        st.markdown(f"### Summary")
        st.info(recs["summary"])

    # Alerts - always visible at top
    if recs["alerts"]:
        for alert in recs["alerts"]:
            st.error(f"⚠️ **{alert['alert']}** {get_guideline_link(alert['ref'])}")

    # Guidelines section with interactive prompts
    if recs["guidelines"]:
        st.markdown("### Guidelines")
        st.caption("_Select relevant guidelines for this patient (option to exclude if not applicable)_")

        for i, guideline in enumerate(recs["guidelines"]):
            with st.expander(f"📋 **{guideline['name']}**", expanded=True):
                st.markdown(f"_{guideline['description']}_")
                st.markdown("---")
                for j, action in enumerate(guideline["actions"]):
                    response_key = f"response_{i}_{j}"
                    col1, col2, col3 = st.columns([0.7, 0.15, 0.15])
                    with col1:
                        # Show checkmark/cross based on response
                        response = st.session_state.guideline_responses.get(response_key)
                        if response == "yes":
                            st.markdown(f"✅ {action['prompt']} {get_guideline_link(action['ref'])}")
                        elif response == "no":
                            st.markdown(f"❌ ~~{action['prompt']}~~ {get_guideline_link(action['ref'])}")
                        else:
                            st.markdown(f"• {action['prompt']} {get_guideline_link(action['ref'])}")
                    with col2:
                        if st.button("Yes", key=f"yes_{i}_{j}", type="primary" if response != "yes" else "secondary", use_container_width=True):
                            st.session_state.guideline_responses[response_key] = "yes"
                            st.rerun()
                    with col3:
                        if st.button("No", key=f"no_{i}_{j}", use_container_width=True):
                            st.session_state.guideline_responses[response_key] = "no"
                            st.rerun()

    # Investigations section
    if recs["investigations"]:
        st.markdown("### Investigations")
        st.caption("_List of investigations needed and timeline_")
        for inv in recs["investigations"]:
            st.markdown(f"• **{inv['test']}** — _{inv['timing']}_ {get_guideline_link(inv['ref'])}")

    # Management section
    if recs["management"]:
        st.markdown("### Management")
        st.caption("_List of management options_")
        for mgmt in recs["management"]:
            st.markdown(f"• **{mgmt['action']}** — _{mgmt['details']}_ {get_guideline_link(mgmt['ref'])}")

    # Timeline section
    if recs["timeline"]:
        st.markdown("### Timeline")
        st.caption("_Follow-up appointments: regular appointments, blood appointments and monitoring_")
        for t in recs["timeline"]:
            note = f" _({t['notes']})_" if t.get('notes') else ""
            st.markdown(f"• **{t['timing']}**: {t['appointment']}{note}")

    # Copy summary - collapsed
    with st.expander("📋 Copy Summary"):
        st.code(format_summary(recs, patient_name, st.session_state.current_weeks), language=None)

    st.caption("Sources: [NG201 Antenatal](https://www.nice.org.uk/guidance/ng201) | [NG133 Hypertension](https://www.nice.org.uk/guidance/ng133) | [NG3 Diabetes](https://www.nice.org.uk/guidance/ng3) | [NG137 Twins](https://www.nice.org.uk/guidance/ng137) | [GTG57 RFM](https://www.rcog.org.uk/guidance/browse-all-guidance/green-top-guidelines/reduced-fetal-movements-green-top-guideline-no-57/)")

# History - collapsed
with st.expander("📜 History"):
    for h in reversed(st.session_state.history[-5:]):
        ts = h.get('ts', h.get('timestamp', ''))[:16] if h else ''
        q = h.get('q', h.get('query', ''))[:60] if h else ''
        if ts and q:
            st.caption(f"{ts}: {q}...")
    if st.button("Clear"):
        st.session_state.history = []
        save_json(HISTORY_FILE, [])
        st.rerun()

st.caption("⚠️ Decision support only. Verify against current guidelines.")
