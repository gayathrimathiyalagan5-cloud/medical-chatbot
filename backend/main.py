"""MedAssist backend (FastAPI + SQLite + Voice Translation)."""
import math, re, sqlite3
from pathlib import Path
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    from deep_translator import GoogleTranslator
    HAS_TRANSLATOR = True
except ImportError:
    HAS_TRANSLATOR = False

DB = Path(__file__).parent / "medassist.db"
FRONT = Path(__file__).parent.parent / "frontend"

CITY_COORDS = {
    "chennai": (13.0827, 80.2707),
    "vellore": (12.9165, 79.1325),
    "coimbatore": (11.0168, 76.9558),
    "madurai": (9.9252, 78.1198),
    "salem": (11.6643, 78.1460),
    "bengaluru": (12.9716, 77.5946),
    "delhi": (28.6139, 77.2090),
}

app = FastAPI(title="MedAssist API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def translate_text(text: str, source: str, target: str) -> str:
    if not HAS_TRANSLATOR or not text or source == target:
        return text
    try:
        return GoogleTranslator(source=source, target=target).translate(text)
    except Exception:
        return text

def init_db():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS hospitals(id INTEGER PRIMARY KEY, name TEXT, city TEXT, kind TEXT, lat REAL, lon REAL, emergency INTEGER, phone TEXT);
    CREATE TABLE IF NOT EXISTS schemes(id INTEGER PRIMARY KEY, name TEXT, covers TEXT, who TEXT, apply TEXT);
    CREATE TABLE IF NOT EXISTS conditions(id INTEGER PRIMARY KEY, keywords TEXT, title TEXT, advice TEXT, see_doctor TEXT);
    CREATE TABLE IF NOT EXISTS chat_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, mode TEXT, message TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    if not c.execute("SELECT 1 FROM hospitals").fetchone():
        c.executemany("INSERT INTO hospitals(name,city,kind,lat,lon,emergency,phone) VALUES(?,?,?,?,?,?,?)", [
            ("AIIMS New Delhi", "Delhi", "Government", 28.5672, 77.2100, 1, "011-26588500"),
            ("Apollo Hospitals, Greams Road", "Chennai", "Private", 13.0604, 80.2496, 1, "044-28290200"),
            ("Rajiv Gandhi Govt. General Hospital", "Chennai", "Government", 13.0810, 80.2760, 1, "044-25305000"),
            ("Christian Medical College", "Vellore", "Private (trust)", 12.9249, 79.1353, 1, "0416-2281000"),
            ("Govt. Mohan Kumaramangalam Medical College Hospital", "Salem", "Government", 11.6650, 78.1480, 1, "0427-2446202"),
            ("Govt. Rajaji Hospital", "Madurai", "Government", 9.9300, 78.1370, 1, "0452-2532535"),
            ("Coimbatore Medical College Hospital", "Coimbatore", "Government", 11.0010, 76.9660, 1, "0422-2301393"),
            ("Victoria Hospital (BMCRI)", "Bengaluru", "Government", 12.9634, 77.5753, 1, "080-26701150"),
        ])
        c.executemany("INSERT INTO schemes(name,covers,who,apply) VALUES(?,?,?,?)", [
            ("Ayushman Bharat PM-JAY", "Cashless inpatient cover up to Rs 5 lakh per family per year", "Eligible low-income families", "pmjay.gov.in or Ayushman Mitra desk"),
            ("CMCHIS (Tamil Nadu)", "Cashless treatment for listed procedures at empanelled hospitals", "TN families under annual income limit", "Hospital insurance desk with family card and ID"),
            ("Jan Aushadhi Kendra", "Affordable generic medicines", "Everyone", "Nearest Jan Aushadhi pharmacy"),
            ("Relief Funds (CM / PMNRF)", "One-time financial aid for serious illness", "Case-by-case low-income patients", "Hospital estimate and income proof"),
        ])
        c.executemany("INSERT INTO conditions(keywords,title,advice,see_doctor) VALUES(?,?,?,?)", [
            ("fever,temperature,chills", "Fever", "Rest, hydrate well, and monitor temperature every 4-6 hours.", "Above 39 C, >3 days, rash, stiff neck, or confusion."),
            ("cold,cough,sore throat,runny nose", "Cold / cough", "Warm fluids, steam, and rest; avoid self-prescribed antibiotics.", "Cough >2 weeks, blood in sputum, or breathlessness."),
            ("headache,migraine", "Headache", "Hydrate, rest in a quiet dark room, and limit screens.", "Sudden severe pain, post-injury, or vision changes."),
            ("stomach,vomit,diarrhea,loose motion", "Stomach upset", "Take ORS in small sips and eat light food such as rice, curd, or banana.", "Blood in stool, dehydration signs, or symptoms >2 days."),
            ("sugar,diabetes,glucose", "Diabetes care", "Balanced meals, daily walking, and timely medication.", "Blood sugar >300 mg/dL, extreme thirst, or confusion."),
        ])
    c.commit(); c.close()

init_db()

EMERGENCY = re.compile(
    r"chest pain|heart attack|can'?t breathe|breathless|breathing difficulty|unconscious|faint|stroke|"
    r"paraly|slurred|severe bleeding|bleeding|accident|snake|poison|overdose|seizure|fits|burn|suicid|choking|emergency",
    re.I,
)

class Chat(BaseModel):
    message: str
    lang: str = "en"  # "en" or "ta"

@app.post("/api/chat")
def chat(body: Chat):
    original_msg = body.message.strip()
    target_lang = "ta" if body.lang == "ta" else "en"

    # Translate user message to English for keyword/emergency triage
    en_msg = translate_text(original_msg, "auto", "en") if target_lang == "ta" else original_msg

    c = db()
    c.execute("INSERT INTO chat_logs(role,mode,message) VALUES('user','input',?)", (original_msg,))

    if EMERGENCY.search(en_msg):
        reply_en = "Emergency alert: Call 108 or 112 immediately. Share GPS or select your city in the Care Path panel to locate nearest emergency hospitals."
        reply_out = translate_text(reply_en, "en", "ta") if target_lang == "ta" else reply_en
        c.execute("INSERT INTO chat_logs(role,mode,message) VALUES('bot','emergency',?)", (reply_out,))
        c.commit()
        return {"mode": "emergency", "ask_location": True, "reply": reply_out, "lang": target_lang}

    low = en_msg.lower()
    for r in c.execute("SELECT * FROM conditions"):
        if any(k in low for k in r["keywords"].split(",")):
            reply_en = f"{r['title']}: {r['advice']}\nSee a doctor if: {r['see_doctor']}\nGeneral information only, not a medical diagnosis."
            reply_out = translate_text(reply_en, "en", "ta") if target_lang == "ta" else reply_en
            c.execute("INSERT INTO chat_logs(role,mode,message) VALUES('bot','medical',?)", (reply_out,))
            c.commit()
            return {"mode": "medical", "ask_location": False, "reply": reply_out, "lang": target_lang}

    reply_en = "Ask about fever, cold, headache, stomach upset, or diabetes care. For urgent symptoms, say 'emergency' to locate hospitals and schemes."
    reply_out = translate_text(reply_en, "en", "ta") if target_lang == "ta" else reply_en
    c.execute("INSERT INTO chat_logs(role,mode,message) VALUES('bot','medical',?)", (reply_out,))
    c.commit()
    return {"mode": "medical", "ask_location": False, "reply": reply_out, "lang": target_lang}

@app.get("/api/history")
def history(limit: int = Query(20, le=100)):
    rows = db().execute("SELECT id,role,mode,message,created_at FROM chat_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in reversed(rows)]

@app.delete("/api/history")
def clear_history():
    c = db(); c.execute("DELETE FROM chat_logs"); c.commit()
    return {"cleared": True}

def km(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))

@app.get("/api/hospitals")
def hospitals(
    lat: float | None = None,
    lon: float | None = None,
    city: str | None = None,
    kind: str = "all",
    q: str = "",
    limit: int = Query(6, le=20),
):
    if (lat is None or lon is None) and city and city.lower() in CITY_COORDS:
        lat, lon = CITY_COORDS[city.lower()]
    rows = [dict(r) for r in db().execute("SELECT * FROM hospitals WHERE emergency=1")]
    if kind != "all":
        rows = [r for r in rows if kind.lower() in r["kind"].lower()]
    if q.strip():
        ql = q.strip().lower()
        rows = [r for r in rows if ql in r["name"].lower() or ql in r["city"].lower()]
    if lat is not None and lon is not None:
        for r in rows:
            r["distance_km"] = round(km(lat, lon, r["lat"], r["lon"]), 1)
            r["eta_min"] = max(1, round(r["distance_km"] / 35 * 60))
        rows.sort(key=lambda r: r["distance_km"])
    return rows[:limit]

class Plan(BaseModel):
    estimated_cost: float
    savings: float = 0
    has_insurance: bool = False

@app.post("/api/finance")
def finance(p: Plan):
    gap = max(p.estimated_cost - p.savings, 0)
    tips = []
    if not p.has_insurance:
        tips.append("Check CMCHIS or PM-JAY desk eligibility before paying an advance deposit.")
    if gap > 0:
        tips.append("Request an itemised estimate and compare government hospital charges.")
    if gap > 100000:
        tips.append("Prepare income proof and a doctor estimate early for relief fund applications.")
    return {"shortfall": gap, "covered_by_savings": min(p.savings, p.estimated_cost), "tips": tips}

@app.get("/api/schemes")
def schemes():
    return [dict(r) for r in db().execute("SELECT * FROM schemes")]

app.mount("/", StaticFiles(directory=FRONT, html=True), name="frontend")