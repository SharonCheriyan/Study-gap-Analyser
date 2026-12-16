# Deployment & Operations Guide

## 1. Cloud Architecture
- **Frontend**: **Vercel** (`frontend/`, SPA rewrites configured via `frontend/vercel.json`)
- **Backend API**: **Render** (`render.yaml`, Docker runtime via `backend/Dockerfile` or root `Dockerfile` with Tesseract OCR preinstalled)
- **Database**: **Supabase PostgreSQL** (with `pgvector` enabled automatically by migration `0008_phase8_embeddings`)
- **Uploaded Document Storage**: **Private Supabase Storage bucket** (`studygap-documents`, never publicly readable)
- **AI Provider**: **Google Gemini API** (`LLM_PROVIDER=gemini`, key sent strictly via `x-goog-api-key` header)

## 2. Step-by-Step Deployment

### Step 1: Supabase (PostgreSQL + Private Storage)
1. Create a free Supabase project at https://supabase.com.
2. In **Project Settings -> Database -> Connect**, copy the **Session Pooler** URI (port `5432`) and append `?sslmode=require`. (`postgres://` and `postgresql://` prefixes are normalized to `postgresql+psycopg://` automatically.)
3. In **Storage**, create a **Private** bucket named `studygap-documents` (leave "Public bucket" unchecked).
4. In **Project Settings -> API**, copy:
   - `SUPABASE_URL` (Project URL, e.g. `https://<project-ref>.supabase.co`)
   - `SUPABASE_SERVICE_ROLE_KEY` (`service_role` secret key — server-side only, never exposed to frontend)

### Step 2: Render (FastAPI Backend)
1. Push this repository to GitHub (`.gitignore` excludes `.env`, `backend/.env`, `storage/`, and `*.db`).
2. In Render, choose **New -> Blueprint** (referencing `render.yaml`), **or** **New -> Web Service** with Docker runtime:
   - With default Root Directory (`.`): uses root `./Dockerfile` automatically.
   - With Root Directory set to `backend`: uses `./backend/Dockerfile` automatically.
3. Set these Render environment variables:
   - `APP_ENV=production`
   - `DEBUG=false`
   - `DATABASE_URL=<Supabase Session Pooler URL with ?sslmode=require>`
   - `JWT_SECRET_KEY=<generated or 64-char random hex secret>`
   - `CORS_ORIGINS=["https://<your-vercel-domain>.vercel.app"]`
   - `STORAGE_BACKEND=supabase`
   - `SUPABASE_URL=<your Supabase Project URL>`
   - `SUPABASE_SERVICE_ROLE_KEY=<your Supabase service_role key>`
   - `SUPABASE_STORAGE_BUCKET=studygap-documents`
   - `LLM_PROVIDER=gemini`
   - `LLM_API_KEY=<your Gemini API key>`
   - `LLM_MODEL=gemini-2.5-flash`
   - `EMBEDDING_MODEL=text-embedding-004`
   - `EMBEDDING_DIM=768`
   - `RATE_LIMIT_ENABLED=true`
4. Deploy and verify `https://<your-render-service>.onrender.com/health` returns `{"status":"ok","environment":"production"}`.

### Step 3: Vercel (React Frontend)
1. In Vercel, import the same GitHub repository.
2. Set **Root Directory** to `frontend` (Framework Preset: **Vite**).
3. Add Environment Variable:
   - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api/v1`
4. Deploy and copy your live `https://<your-vercel-domain>.vercel.app` URL.
5. Update `CORS_ORIGINS` on Render to include that exact Vercel HTTPS origin (`["https://<your-vercel-domain>.vercel.app"]`) and redeploy/apply env changes.

## 3. Database Migrations
Automated on container boot (`docker/backend.Dockerfile` `CMD`):
```bash
alembic upgrade head
```
To inspect the active revision:
```bash
alembic current
```

## 4. Error Logging & Security
- Structured logs emit to `stdout` (`app/core/logging.py`), redacting API keys (`x-goog-api-key` header + `_sanitize_text`), JWTs, and credentials.
- Health check endpoint: `GET /health`.
- Uploaded files are stored privately under `<user_id>/<uuid>.<ext>` and accessed only by authenticated owner endpoints.

## 5. Backup & Recovery Strategy
1. Enable Supabase automated backups / snapshots (`pg_dump "$DATABASE_URL" --format=custom --file=backup_$(date +%Y%m%d).dump` before schema upgrades).
2. Back up the private `studygap-documents` Supabase Storage bucket periodically.
