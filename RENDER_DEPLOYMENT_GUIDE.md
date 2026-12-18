# Deploy to Render (Free Tier) - Step by Step

## Prerequisites
1. GitHub account
2. Render account (free at render.com)
3. NVIDIA API key (from integrate.api.nvidia.com)

---

## Step 1: Push to GitHub

```bash
cd C:\Users\aashish\Downloads\AI-Tool-Stack

# Initialize git if not already
git init

# Add all files
git add .

# Commit
git commit -m "Initial commit for Render deployment"

# Create GitHub repo (via GitHub web UI or CLI)
# Then push:
git remote add origin https://github.com/YOUR_USERNAME/AI-Tool-Stack.git
git branch -M main
git push -u origin main
```

---

## Step 2: Deploy on Render

### Option A: Using render.yaml (Blueprint) - Recommended

1. Go to https://dashboard.render.com
2. Click **"New +"** → **"Blueprint"**
3. Connect your GitHub repo
4. Render will detect `render.yaml` and show two services:
   - `pip-backend` (FastAPI)
   - `pip-frontend` (Streamlit)
5. Click **"Apply"**

### Option B: Manual Service Creation

#### Backend Service:
1. **"New +"** → **"Web Service"**
2. Connect GitHub repo
3. Settings:
   - **Name**: `pip-backend`
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r pip-platform/apps/api/requirements.txt`
   - **Start Command**: `cd pip-platform/apps/api && python -m uvicorn pip_api.main:app --host 0.0.0.0 --port $PORT`
   - **Plan**: `Free`
   - **Region**: `Oregon (US West)`

#### Frontend Service:
1. **"New +"** → **"Web Service"**
2. Connect same GitHub repo
3. Settings:
   - **Name**: `pip-frontend`
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r protocol_extractor_v2/requirements.txt && pip install -e pip-platform/apps/api`
   - **Start Command**: `cd protocol_extractor_v2 && streamlit run protocol_extractor.py --server.port=$PORT --server.address=0.0.0.0 --server.headless=true --server.fileWatcherType=none --server.maxUploadSize=2048`
   - **Plan**: `Free`
   - **Region**: `Oregon (US West)`

---

## Step 3: Set Environment Variables

In Render Dashboard, for **each service** (backend AND frontend):

1. Go to service → **Environment** tab
2. Add these variables (copy from `.env.render.example`):

| Key | Value | Secret? |
|-----|-------|---------|
| `NVIDIA_API_KEY` | `nvapi-your-actual-key` | ✅ **YES** |
| `CSR_LLM_PROVIDER` | `nvidia` | No |
| `CSR_LLM_ROUTING` | `hosted` | No |
| `NVIDIA_MODEL` | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | No |
| `OLLAMA_LOCAL_URL` | *(leave empty)* | No |
| `OLLAMA_EMBED_MODEL` | `nomic-embed-text` | No |
| `CSR_JSON_CACHE` | `1` | No |
| `CSR_DB_PATH` | `/tmp/pip.db` | No |
| `CSR_STORAGE_ROOT` | `/tmp/storage` | No |
| `PIP_API_URL` | `https://pip-backend.onrender.com` | No (frontend only) |

**Plus all the performance tuning vars from `.env.render.example`**

---

## Step 4: Deploy & Test

1. Render will build and deploy (5-10 minutes first time)
2. Backend URL: `https://pip-backend.onrender.com`
3. Frontend URL: `https://pip-frontend.onrender.com`
4. Test backend health: `https://pip-backend.onrender.com/health`
5. Open frontend URL in browser

---

## Free Tier Limitations

| Limitation | Impact |
|------------|--------|
| **Spins down after 15 min inactivity** | First request after idle takes 30-60s (cold start) |
| **Ephemeral filesystem (/tmp)** | SQLite DB resets on every deploy/restart |
| **No persistent disk** | Uploaded files, generated CSRs lost on restart |
| **512 MB RAM** | May limit large PDF processing |
| **No GPU** | Ollama embeddings won't work (uses fallback) |
| **100 GB bandwidth/month** | Sufficient for team use |

---

## For Production (Persistent Data)

Upgrade to **Starter Plan ($7/month per service)**:
1. Add **Persistent Disk** (1 GB minimum) in service settings
2. Mount at `/var/data`
3. Update env vars:
   - `CSR_DB_PATH=/var/data/pip.db`
   - `CSR_STORAGE_ROOT=/var/data/storage`
4. Services run 24/7, no spin-down

---

## Troubleshooting

### Build Fails
- Check build logs in Render dashboard
- Common: missing system deps (add to Dockerfile if needed)
- Python version: ensure 3.12 in `runtime.txt` or `render.yaml`

### Backend Not Accessible from Frontend
- Verify `PIP_API_URL` in frontend env vars matches backend URL
- Check CORS settings in `pip_api/main.py`

### NVIDIA API Errors
- Verify `NVIDIA_API_KEY` is set correctly (as Secret)
- Check free tier rate limits (429 errors = too many requests)

### Streamlit Issues
- Ensure `--server.fileWatcherType=none` in start command
- Check `--server.maxUploadSize=2048` for large PDFs

---

## Quick Commands

```bash
# Local test before deploy
cd C:\Users\aashish\Downloads\AI-Tool-Stack
docker build -t pip-app .
docker run -p 8000:8000 -p 8501:8501 --env-file .env.render.example pip-app

# View logs on Render
# Dashboard > Service > Logs

# Force rebuild
# Dashboard > Service > Manual Deploy > Clear build cache & deploy
```

---

## URLs After Deploy

- **Frontend (Team Access)**: `https://pip-frontend.onrender.com`
- **Backend API**: `https://pip-backend.onrender.com`
- **API Docs**: `https://pip-backend.onrender.com/docs`

Share the **frontend URL** with your team - no installation needed!