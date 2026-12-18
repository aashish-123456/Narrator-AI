# Deploy to Hugging Face Spaces (Free)

## Quick Deploy (3 minutes)

### 1. Create HF Space
1. Go to **https://huggingface.co/new-space**
2. **Owner**: your username or organization
3. **Space name**: `pip-protocol-intelligence` (or your choice)
4. **License**: MIT (or your preference)
5. **SDK**: **Docker**
6. **Hardware**: CPU Basic (Free)
7. Click **Create Space**

### 2. Add Secrets (Critical!)
In your Space → **Settings** → **Repository secrets** → **New secret**:

| Secret Name | Value |
|-------------|-------|
| `NVIDIA_API_KEY` | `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` |

### 3. Push Code
```bash
cd C:\Users\aashish\Downloads\AI-Tool-Stack
git remote add hf https://huggingface.co/spaces/YOUR_USERNAME/pip-protocol-intelligence
git push hf main
```

### 4. Wait for Build (5-10 min)
- HF builds Docker image
- Logs visible in Space → **Logs** tab
- Once "Running" → Visit your Space URL

---

## Your URLs
- **Frontend (Streamlit)**: `https://YOUR_USERNAME-pip-protocol-intelligence.hf.space` (port 7860 proxied)
- **Backend API**: `https://YOUR_USERNAME-pip-protocol-intelligence.hf.space/api` (internal port 7860)
- **API Docs**: `https://YOUR_USERNAME-pip-protocol-intelligence.hf.space/docs`

---

## Free Tier Limits
- **CPU Basic**: 2 vCPU, 16 GB RAM (Free forever)
- **Storage**: 50 GB persistent (survives restarts!)
- **No auto-sleep** (unlike Render)
- **Public by default** (add password in Settings if needed)

---

## Architecture on HF Spaces
```
┌─────────────────────────────────────┐
│        Hugging Face Space           │
│         (Docker + Supervisor)       │
├─────────────────────────────────────┤
│  Port 7860 (exposed)                │
│  ├── FastAPI Backend (internal)     │
│  └── Streamlit Frontend (port 7861) │
│                                     │
│  Persistent Storage:                │
│  /app/pip-platform/var-v2/pip.db    │
│  /app/protocol_extractor_v2/storage │
└─────────────────────────────────────┘
```

---

## Important Notes

### SQLite Persistence ✅
Unlike Render, HF Spaces has **persistent storage** - your SQLite database survives restarts!

### Ollama Embeddings ⚠️
HF Spaces doesn't support Ollama (no systemd). Options:
1. **Use NVIDIA embeddings** (set `OLLAMA_EMBED_MODEL` to empty, use NVIDIA for embeddings too)
2. **Use sentence-transformers locally** (add to requirements, runs in-process)
3. **External Ollama** (run on your machine, expose via ngrok, set `OLLAMA_LOCAL_URL`)

### Multi-user ⚠️
Same limitation as local: single SQLite, shared session state. For team use, consider:
- Each user gets own Space (fork the repo)
- Or upgrade to paid HF Space with more resources

---

## Troubleshooting

### Build Fails
- Check **Logs** tab in HF Space
- Common: missing system deps → add to Dockerfile.hf `apt-get install`

### App Crashes
- Check **Logs** tab
- Memory limit hit? → Optimize or upgrade hardware

### NVIDIA API 429 Errors
- Already configured: `CSR_LLM_CONCURRENCY=6`, `CSR_TABLE_WORKERS=6`
- Add rate limiting in pip_bridge.py if needed

---

## Alternative: Streamlit-only Space (Simpler)

If you only need the frontend and can call external API:

1. Create Space with **Streamlit** SDK (not Docker)
2. Add `requirements.txt` with frontend deps only
3. Set `PIP_API_URL` to your Render/Railway backend URL
4. Much simpler but needs separate backend hosting

---

## Files Created
- `Dockerfile.hf` - Multi-service Dockerfile with Supervisor
- This `README_HF_SPACES.md` - Deployment guide