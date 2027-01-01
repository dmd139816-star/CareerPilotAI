import os, re, json, sqlite3, hashlib, hmac, secrets, time
from pathlib import Path
from typing import Optional
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Depends, UploadFile, File, Header
from fastapi.middleware.cors import CORSMiddleware
from app.security import SecurityMiddleware
from pydantic import BaseModel, EmailStr
from dotenv import load_dotenv
from pypdf import PdfReader
from docx import Document
import io
import smtplib
from email.message import EmailMessage

load_dotenv()
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
DB_PATH = os.getenv("DATABASE_PATH", "careerpilot.db")
origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if x.strip()]

app = FastAPI(title="CareerPilot AI API", version="1.0.0", description="Career preparation MVP API")
app.add_middleware(SecurityMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS password_reset_tokens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,
        expires_at INTEGER NOT NULL,
        used INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS analyses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        score INTEGER NOT NULL,
        result_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );
    """)
    conn.commit()
    conn.close()

@app.on_event("startup")
def startup():
    init_db()

def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 180_000)
    return salt.hex() + "$" + dk.hex()

def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        return hmac.compare_digest(hash_password(password, bytes.fromhex(salt_hex)).split("$", 1)[1], digest_hex)
    except Exception:
        return False

def make_token(user_id: int, email: str) -> str:
    payload = {"sub": user_id, "email": email, "exp": int(time.time()) + 60 * 60 * 24 * 7}
    raw = json.dumps(payload, separators=(",", ":")).encode().hex()
    sig = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return raw + "." + sig

def read_token(token: str):
    try:
        raw, sig = token.split(".", 1)
        expected = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError("signature")
        payload = json.loads(bytes.fromhex(raw).decode())
        if payload["exp"] < int(time.time()):
            raise ValueError("expired")
        return payload
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired session. Please log in again.")

def current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Please log in.")
    payload = read_token(authorization[7:])
    conn = db()
    user = conn.execute("SELECT id, name, email FROM users WHERE id=?", (payload["sub"],)).fetchone()
    conn.close()
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")
    return dict(user)

class RegisterBody(BaseModel):
    name: str
    email: EmailStr
    password: str

class LoginBody(BaseModel):
    email: EmailStr
    password: str

class MatchBody(BaseModel):
    resume_text: str
    job_description: str
    title: str = "Job match"

class InterviewBody(BaseModel):
    role: str
    level: str = "Beginner"

class ResumeBody(BaseModel):
    name: str
    email: str
    phone: str = ""
    location: str = ""
    summary: str = ""
    skills: str = ""
    education: str = ""
    projects: str = ""
    experience: str = ""

@app.get("/")
def health():
    return {"status": "ok", "service": "CareerPilot AI API", "version": "1.0.0"}

@app.post("/api/auth/register")
def register(body: RegisterBody):
    if len(body.name.strip()) < 2:
        raise HTTPException(400, "Please enter your name.")
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    conn = db()
    try:
        cur = conn.execute(
            "INSERT INTO users(name,email,password_hash,created_at) VALUES(?,?,?,?)",
            (body.name.strip(), body.email.lower(), hash_password(body.password), datetime.now(timezone.utc).isoformat())
        )
        conn.commit()
        user_id = cur.lastrowid
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(409, "An account with this email already exists.")
    conn.close()
    return {"token": make_token(user_id, body.email.lower()), "user": {"id": user_id, "name": body.name.strip(), "email": body.email.lower()}}

@app.post("/api/auth/login")
def login(body: LoginBody):
    conn = db()
    user = conn.execute("SELECT * FROM users WHERE email=?", (body.email.lower(),)).fetchone()
    conn.close()
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Email or password is incorrect.")
    return {"token": make_token(user["id"], user["email"]), "user": {"id": user["id"], "name": user["name"], "email": user["email"]}}


class ForgotPasswordBody(BaseModel):
    email: EmailStr

class ResetPasswordBody(BaseModel):
    token: str
    new_password: str

def send_reset_email(to_email: str, reset_url: str):
    host = os.getenv("SMTP_HOST")
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    sender = os.getenv("SMTP_FROM") or username
    port = int(os.getenv("SMTP_PORT", "587"))
    if not all([host, username, password, sender]):
        raise HTTPException(503, "Password reset email is not configured yet. Please contact the site administrator.")
    msg = EmailMessage()
    msg["Subject"] = "Reset your CareerPilot AI password"
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(f"""We received a request to reset your CareerPilot AI password.

Use this secure link within 30 minutes:
{reset_url}

If you did not request this, you can ignore this email.
""")
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=15) as server:
                server.login(username, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                server.starttls()
                server.login(username, password)
                server.send_message(msg)
    except Exception:
        raise HTTPException(503, "Could not send the reset email. Please try again later.")

@app.post("/api/auth/forgot-password")
def forgot_password(body: ForgotPasswordBody):
    conn = db()
    user = conn.execute("SELECT id,email FROM users WHERE email=?", (body.email.lower(),)).fetchone()
    if user:
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        expires_at = int(time.time()) + 1800
        conn.execute("UPDATE password_reset_tokens SET used=1 WHERE user_id=? AND used=0", (user["id"],))
        conn.execute("INSERT INTO password_reset_tokens(user_id,token_hash,expires_at) VALUES(?,?,?)",
                     (user["id"], token_hash, expires_at))
        conn.commit()
        base_url = os.getenv("FRONTEND_URL", "https://career-pilot-ai-sooty.vercel.app").rstrip("/")
        try:
            send_reset_email(user["email"], f"{base_url}/?reset_token={raw_token}")
        except Exception:
            conn.execute("UPDATE password_reset_tokens SET used=1 WHERE token_hash=?", (token_hash,))
            conn.commit()
            conn.close()
            raise
    conn.close()
    return {"message": "If an account exists for that email, a password reset link has been sent."}

@app.post("/api/auth/reset-password")
def reset_password(body: ResetPasswordBody):
    if len(body.new_password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    if len(body.token) < 30:
        raise HTTPException(400, "Invalid or expired reset link.")
    token_hash = hashlib.sha256(body.token.encode()).hexdigest()
    conn = db()
    row = conn.execute("SELECT id,user_id FROM password_reset_tokens WHERE token_hash=? AND used=0 AND expires_at>?",
                       (token_hash, int(time.time()))).fetchone()
    if not row:
        conn.close()
        raise HTTPException(400, "Invalid or expired reset link. Please request a new one.")
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(body.new_password), row["user_id"]))
    conn.execute("UPDATE password_reset_tokens SET used=1 WHERE user_id=?", (row["user_id"],))
    conn.commit()
    conn.close()
    return {"message": "Password updated successfully. Please sign in."}

@app.get("/api/me")
def me(user=Depends(current_user)):
    return {"user": user}

def extract_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(io.BytesIO(content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix == ".docx":
        doc = Document(io.BytesIO(content))
        return "\n".join(p.text for p in doc.paragraphs)
    raise HTTPException(415, "Please upload a PDF or DOCX file.")

SKILL_BANK = [
    "python", "java", "javascript", "typescript", "sql", "mongodb", "react", "node.js",
    "fastapi", "django", "flask", "html", "css", "git", "github", "machine learning",
    "deep learning", "pandas", "numpy", "scikit-learn", "tensorflow", "pytorch",
    "power bi", "tableau", "excel", "statistics", "data analysis", "data visualization",
    "communication", "problem solving", "cloud", "aws", "azure", "docker", "linux",
    "rest api", "data structures", "algorithms", "c++", "c", "generative ai", "nlp"
]

def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower()).strip()

def detect_skills(text: str):
    t = clean_text(text)
    return [skill for skill in SKILL_BANK if re.search(r"(?<![a-z0-9])" + re.escape(skill) + r"(?![a-z0-9])", t)]

def analyze_resume(text: str):
    skills = detect_skills(text)
    sections = {
        "Contact details": bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)),
        "Skills section": any(x in clean_text(text) for x in ["skills", "technical skills", "key skills"]),
        "Education section": "education" in clean_text(text),
        "Projects section": "project" in clean_text(text),
        "Experience section": any(x in clean_text(text) for x in ["experience", "internship", "work history"]),
    }
    suggestions = []
    if not sections["Contact details"]: suggestions.append("Add a professional email address and contact details.")
    if not sections["Skills section"]: suggestions.append("Add a clearly labelled Skills section with relevant technical skills.")
    if not sections["Projects section"]: suggestions.append("Add 2–3 projects with your contribution, tools and measurable outcomes.")
    if not sections["Education section"]: suggestions.append("Add your degree, college, graduation year and relevant coursework.")
    if len(skills) < 5: suggestions.append("Mention relevant tools and technologies you can genuinely use.")
    if len(text.split()) < 120: suggestions.append("Your resume looks brief. Add specific project details and evidence of impact.")
    if not suggestions: suggestions.append("Good structure detected. Improve bullets with action verbs and measurable outcomes.")
    score = min(96, 35 + len(skills) * 5 + sum(10 for v in sections.values() if v) - (12 if len(text.split()) < 120 else 0))
    return {"score": max(20, score), "skills": skills, "sections": sections, "suggestions": suggestions,
            "word_count": len(text.split()), "disclaimer": "This is automated guidance, not an employer ATS score or hiring prediction."}

@app.post("/api/resume/analyze")
async def resume_analyze(file: UploadFile = File(...), user=Depends(current_user)):
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "File is too large. Maximum size is 5 MB.")
    text = extract_text(file.filename or "resume.pdf", content)
    if len(text.strip()) < 30:
        raise HTTPException(422, "Could not read enough text. Try a text-based PDF or DOCX.")
    result = analyze_resume(text)
    save_analysis(user["id"], "Resume analysis", result["score"], result)
    return {"resume_text": text[:30000], "result": result}

def save_analysis(user_id, title, score, result):
    conn = db()
    conn.execute("INSERT INTO analyses(user_id,title,score,result_json,created_at) VALUES(?,?,?,?,?)",
                 (user_id, title, score, json.dumps(result), datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()

@app.post("/api/match")
def match_job(body: MatchBody, user=Depends(current_user)):
    if len(body.resume_text.strip()) < 20 or len(body.job_description.strip()) < 30:
        raise HTTPException(400, "Add your resume text and a complete job description.")
    resume_skills = set(detect_skills(body.resume_text))
    job_skills = set(detect_skills(body.job_description))
    matched = sorted(resume_skills & job_skills)
    missing = sorted(job_skills - resume_skills)
    denominator = max(1, len(job_skills))
    score = round(len(matched) / denominator * 100) if job_skills else 0
    result = {"score": score, "matched_skills": matched, "missing_skills": missing,
              "resume_skills": sorted(resume_skills), "job_skills": sorted(job_skills),
              "suggestions": [f"Build evidence for {x} through a project or course." for x in missing[:8]],
              "disclaimer": "Keyword overlap estimate only. It does not represent an employer ATS score or guarantee selection."}
    save_analysis(user["id"], body.title[:100], score, result)
    return result

QUESTION_BANK = {
    "Data Scientist": ["Explain the difference between supervised and unsupervised learning.", "How would you handle missing values in a dataset?", "What is overfitting and how can you reduce it?", "Explain precision, recall and F1-score.", "Describe a data project you completed and the impact."],
    "AI/ML Engineer": ["Explain the bias–variance trade-off.", "What is the difference between batch and online inference?", "How would you deploy and monitor an ML model?", "What is an embedding and where is it useful?", "How would you debug a model whose production accuracy dropped?"],
    "Python Developer": ["What are lists, tuples and dictionaries?", "Explain mutable and immutable objects.", "What is a Python decorator?", "How do exceptions work in Python?", "How would you structure a maintainable REST API?"],
    "Frontend Developer": ["Explain the virtual DOM.", "What is the difference between state and props in React?", "How do you make a page accessible?", "Explain promises and async/await.", "How would you improve web performance?"],
    "Software Engineer": ["Explain time complexity with an example.", "What is the difference between a process and a thread?", "Explain database indexing.", "How would you design a URL shortener?", "Describe how you debug a difficult issue."]
}

@app.post("/api/interview/questions")
def interview_questions(body: InterviewBody, user=Depends(current_user)):
    role = body.role if body.role in QUESTION_BANK else "Software Engineer"
    qs = QUESTION_BANK[role]
    return {"role": role, "level": body.level, "questions": qs,
            "tip": "Answer using a clear structure: context, approach, result, and what you learned."}

@app.post("/api/resume/build")
def build_resume(body: ResumeBody, user=Depends(current_user)):
    if not body.name.strip() or not body.email.strip():
        raise HTTPException(400, "Name and email are required.")
    content = f"""{body.name}
{body.email} | {body.phone} | {body.location}

PROFESSIONAL SUMMARY
{body.summary}

SKILLS
{body.skills}

EDUCATION
{body.education}

PROJECTS
{body.projects}

EXPERIENCE
{body.experience}
"""
    return {"resume_text": content.strip()}

@app.get("/api/history")
def history(user=Depends(current_user)):
    conn = db()
    rows = conn.execute("SELECT id,title,score,created_at,result_json FROM analyses WHERE user_id=? ORDER BY id DESC LIMIT 20", (user["id"],)).fetchall()
    conn.close()
    return {"items": [{"id": r["id"], "title": r["title"], "score": r["score"], "created_at": r["created_at"], "result": json.loads(r["result_json"])} for r in rows]}
