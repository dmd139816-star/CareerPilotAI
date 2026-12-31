# CareerPilot AI — Web + Mobile MVP

CareerPilot AI helps students understand their resumes, compare them with job descriptions, identify skill gaps, prepare for interviews, and create a simple resume.

## Included in this MVP
- Email/password registration and login (JWT authentication)
- PDF/DOCX resume upload and text extraction
- Heuristic resume feedback and ATS-style keyword match (not a real employer ATS score)
- Job description matching and missing-skill suggestions
- Role-based interview question practice
- Basic resume builder with downloadable text file
- SQLite database for users and saved analyses
- Responsive installable PWA (Android/desktop browser)

## Architecture
- `frontend/`: React + Vite + Tailwind CSS + PWA manifest
- `backend/`: FastAPI + SQLite + JWT + resume parsing

## Requirements
- Python 3.10+
- Node.js 20+
- npm

## 1. Run the backend
```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env  # Windows; on macOS/Linux use: cp .env.example .env
uvicorn app.main:app --reload
```
Backend: http://127.0.0.1:8000  
API docs: http://127.0.0.1:8000/docs

## 2. Run the frontend
Open a second terminal:
```bash
cd frontend
npm install
copy .env.example .env  # Windows; on macOS/Linux use: cp .env.example .env
npm run dev
```
Frontend: http://localhost:5173

The frontend `.env` should contain:
```env
VITE_API_URL=http://127.0.0.1:8000
```

## 3. First use
1. Register with your name, email and password.
2. Upload a PDF or DOCX resume in Resume Lab.
3. Paste a job description in Match Job and click Analyze.
4. Open Interview Prep, choose a role and generate practice questions.
5. Use Resume Builder to create and download a basic resume.

## Mobile installation
Deploy the frontend over HTTPS, open it in Chrome on Android, then choose **Install app** or **Add to Home screen**. The PWA provides an app-like mobile experience. This MVP does not include a native Android APK.

## Deployment outline
- Backend: Render, Railway, Fly.io or another Python host.
- Frontend: Vercel or Netlify.
- Set `VITE_API_URL` to the deployed backend URL.
- Set backend `CORS_ORIGINS` to the deployed frontend origin.
- Set a long random `SECRET_KEY`.
- For production, use managed PostgreSQL, private object storage for resumes, HTTPS, rate limiting, backups, and a proper secrets manager.

## Security and product limitations
- The ATS-style score is a transparent keyword overlap estimate, not a prediction of hiring outcomes and not a score from any employer's ATS.
- Resume files are parsed in memory and are not stored by this MVP. Analysis text and results are stored in SQLite.
- The included authentication is suitable for a learning MVP. Before public production use, add email verification, password reset, rate limiting, stronger abuse protection, security review, and managed database hosting.
- Do not upload highly sensitive personal documents to an untrusted deployment.
- AI provider integration is intentionally not required. The first version uses deterministic local logic so it works without paid API keys. The interview questions are starter templates.

## Project structure
```text
CareerPilotAI/
├── backend/
│   ├── app/main.py
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── src/App.jsx
    ├── src/main.jsx
    ├── src/index.css
    ├── index.html
    ├── public/manifest.webmanifest
    ├── public/sw.js
    └── package.json
```
