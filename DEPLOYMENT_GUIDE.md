# Protocol Intelligence Platform - Windows Server Deployment Guide

## Overview
This guide deploys the Protocol Intelligence Platform (PIP) on Windows Server without GitHub or Docker. The platform consists of:
- **Frontend**: Streamlit app (`protocol_extractor_v2/`)
- **Backend**: FastAPI service (`pip-platform/apps/api/`)
- **Database**: SQLite (local file)
- **Storage**: Local filesystem
- **LLM**: NVIDIA Nemotron (free cloud tier)

## Prerequisites

### System Requirements
- **OS**: Windows Server 2019/2022 or Windows 10/11 Pro
- **Python**: 3.12 (recommended)
- **RAM**: Minimum 16 GB (15.7 GB available)
- **Disk**: 10 GB free space
- **Network**: Internet access for NVIDIA API

### Required Software
1. **Python 3.12** - [Download](https://www.python.org/downloads/windows/)
2. **uv** (fast Python package manager) - `pip install uv`
3. **Ollama** (for embeddings) - [Download](https://ollama.com/download/windows)
4. **Git** (optional, for cloning) - [Download](https://git-scm.com/download/win)

### NVIDIA API Key
Get a free API key from [NVIDIA NGC](https://integrate.api.nvidia.com/)

## Quick Start (Automated)

### 1. Clone/Extract Project
```powershell
# If using Git
git clone <your-repo-url> AI-Tool-Stack
cd AI-Tool-Stack

# Or extract ZIP to C:\AI-Tool-Stack
```

### 2. Run Deployment Script
```powershell
# Right-click and "Run as Administrator"
.\deploy_windows_server.ps1
```

### 3. Configure Environment
Edit `.env` file with your NVIDIA API key:
```env
NVIDIA_API_KEY=nvapi-your-actual-key-here
```

### 4. Start Services
```powershell
# Terminal 1: Backend API
.\start_backend.ps1

# Terminal 2: Frontend Streamlit
.\start_frontend.ps1
```

### 5. Access Application
- **Frontend**: http://localhost:8501
- **Backend API**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs

---

## Detailed Manual Deployment

### Step 1: Install Prerequisites

#### Install Python 3.12
```powershell
# Using winget (Windows 10/11)
winget install Python.Python.3.12

# Or download from python.org
# Ensure "Add Python to PATH" is checked during installation
```

#### Install uv
```powershell
pip install uv
```

#### Install Ollama
```powershell
# Download and run installer from https://ollama.com/download/windows
# After installation, start Ollama service:
ollama serve

# In another terminal, pull embedding model:
ollama pull nomic-embed-text
```

### Step 2: Set Up Project Environment

#### Create Virtual Environment
```powershell
cd C:\AI-Tool-Stack
uv venv --python 3.12
```

#### Install Backend Dependencies
```powershell
cd pip-platform\apps\api
uv pip install -r requirements.txt
```

#### Install Frontend Dependencies
```powershell
cd ..\..\..\protocol_extractor_v2
uv pip install -r requirements.txt
```

#### Install Shared Dependencies
```powershell
cd ..\pip-platform
uv pip install -e .
```

### Step 3: Configure Environment Variables

#### Create Root .env File
```powershell
cd C:\AI-Tool-Stack
copy .env.example .env
```

Edit `.env` with your settings:
```env
# NVIDIA Nemotron (Primary LLM)
NVIDIA_API_KEY=nvapi-your-key-here
NVIDIA_MODEL=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning

# Ollama (Embeddings only)
OLLAMA_LOCAL_URL=http://localhost:11434
OLLAMA_EMBED_MODEL=nomic-embed-text

# Database & Storage
DATABASE_URL=sqlite:///pip-platform/var-v2/pip.db
STORAGE_BACKEND=local
STORAGE_ROOT=pip-platform/var-v2/objects

# Queue & Events
QUEUE_BACKEND=inprocess
EVENT_BACKEND=memory

# CSR Build Settings
CSR_LLM_PROVIDER=nvidia
CSR_LLM_ROUTING=hosted
CSR_HIGH_PARALLEL=0
CSR_OPTIMIZED_BUILD=0
CSR_TABLE_WORKERS=6
CSR_FIGURE_WORKERS=6
CSR_LLM_CONCURRENCY=6
CSR_EXPORT_PDF=0
CSR_JSON_CACHE=1
CSR_ALLOW_FOREIGN_POPULATION=1
```

#### Create Frontend .env File
```powershell
cd protocol_extractor_v2
copy .env.example .env
```

Edit `protocol_extractor_v2/.env` (same as root or override specific settings):
```env
# Inherits from root .env, add any frontend-specific overrides here
CSR_LLM_PROVIDER=nvidia
CSR_LLM_ROUTING=hosted
NVIDIA_API_KEY=nvapi-your-key-here
NVIDIA_MODEL=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
```

### Step 4: Initialize Database
```powershell
cd C:\AI-Tool-Stack\pip-platform\apps\api
uv run python -c "
from pip_api.db.base import init_db
from pip_api.services.bootstrap import bootstrap_org
init_db()
email, created = bootstrap_org()
print(f'Admin: {email}')
print(f'Created: {created}')
"
```

### Step 5: Create Startup Scripts

#### Backend Startup Script (`start_backend.ps1`)
```powershell
# Save as C:\AI-Tool-Stack\start_backend.ps1
$env:PYTHONPATH = "C:\AI-Tool-Stack\pip-platform\apps\api;C:\AI-Tool-Stack\protocol_extractor_v2"
$env:UVPY = "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"

cd C:\AI-Tool-Stack\pip-platform\apps\api
& $env:UVPY -m uvicorn pip_api.main:app --host 0.0.0.0 --port 8000 --reload
```

#### Frontend Startup Script (`start_frontend.ps1`)
```powershell
# Save as C:\AI-Tool-Stack\start_frontend.ps1
$env:PYTHONPATH = "C:\AI-Tool-Stack\pip-platform\apps\api;C:\AI-Tool-Stack\protocol_extractor_v2"
$env:UVPY = "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"

cd C:\AI-Tool-Stack\protocol_extractor_v2
& $env:UVPY -m streamlit run protocol_extractor.py `
    --server.port=8501 `
    --server.headless=true `
    --server.enableStaticServing=true `
    --server.fileWatcherType=none `
    --server.runOnSave=false `
    --server.maxUploadSize=2048 `
    --browser.gatherUsageStats=false
```

#### CSR Build Script (`build_csr.ps1`)
```powershell
# Save as C:\AI-Tool-Stack\build_csr.ps1
$env:PYTHONPATH = "C:\AI-Tool-Stack\pip-platform\apps\api;C:\AI-Tool-Stack\protocol_extractor_v2"
$env:UVPY = "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"

cd C:\AI-Tool-Stack\protocol_extractor_v2
& $env:UVPY -m streamlit run protocol_extractor.py `
    --server.port=8501 `
    --server.headless=true `
    --server.enableStaticServing=true `
    --server.fileWatcherType=none `
    --server.runOnSave=false `
    --server.maxUploadSize=2048 `
    --browser.gatherUsageStats=false
```

### Step 6: Run Services

#### Option A: Manual (Two Terminals)
**Terminal 1 - Backend:**
```powershell
cd C:\AI-Tool-Stack
.\start_backend.ps1
```

**Terminal 2 - Frontend:**
```powershell
cd C:\AI-Tool-Stack
.\start_frontend.ps1
```

#### Option B: Windows Services (Production)
Create Windows services using NSSM (Non-Sucking Service Manager):

```powershell
# Install NSSM
# Download from https://nssm.cc/download

# Install Backend Service
nssm install PIP-Backend "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe" "-m uvicorn pip_api.main:app --host 0.0.0.0 --port 8000"
nssm set PIP-Backend AppDirectory "C:\AI-Tool-Stack\pip-platform\apps\api"
nssm set PIP-Backend AppEnvironmentExtra "PYTHONPATH=C:\AI-Tool-Stack\pip-platform\apps\api;C:\AI-Tool-Stack\protocol_extractor_v2"
nssm start PIP-Backend

# Install Frontend Service
nssm install PIP-Frontend "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe" "-m streamlit run protocol_extractor.py --server.port=8501 --server.headless=true --server.enableStaticServing=true --server.fileWatcherType=none --server.runOnSave=false --server.maxUploadSize=2048 --browser.gatherUsageStats=false"
nssm set PIP-Frontend AppDirectory "C:\AI-Tool-Stack\protocol_extractor_v2"
nssm set PIP-Frontend AppEnvironmentExtra "PYTHONPATH=C:\AI-Tool-Stack\pip-platform\apps\api;C:\AI-Tool-Stack\protocol_extractor_v2"
nssm start PIP-Frontend
```

---

## Configuration Reference

### LLM Provider Options

#### NVIDIA Nemotron (Current - Free Cloud)
```env
CSR_LLM_PROVIDER=nvidia
CSR_LLM_ROUTING=hosted
NVIDIA_API_KEY=nvapi-xxx
NVIDIA_MODEL=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
```

#### Ollama Local (Free, Needs RAM)
```env
CSR_LLM_PROVIDER=ollama
CSR_LLM_ROUTING=local
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=gemma3:12b
OLLAMA_VISION_MODEL=gemma3:12b
CSR_TEXT_MODEL=gemma3:12b
OLLAMA_KEEP_ALIVE=-1
```

#### Anthropic Claude (Paid)
```env
CSR_LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-xxx
ANTHROPIC_MODEL=claude-sonnet-5-5
```

#### OpenRouter (Free Tier Available)
```env
CSR_LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=sk-or-xxx
OPENROUTER_MODEL=google/gemma-4-31b-it:free
```

### Performance Tuning

#### Free Tier (Current Settings)
```env
CSR_HIGH_PARALLEL=0
CSR_OPTIMIZED_BUILD=0
CSR_TABLE_WORKERS=6
CSR_FIGURE_WORKERS=6
CSR_BUNDLE_WORKERS=3
CSR_LLM_CONCURRENCY=6
CSR_LLM_RETRY_BASE=1.5
CSR_EXPORT_PDF=0
```

#### Paid Tier (Higher Throughput)
```env
CSR_HIGH_PARALLEL=1
CSR_OPTIMIZED_BUILD=1
CSR_TABLE_WORKERS=24
CSR_FIGURE_WORKERS=10
CSR_BUNDLE_WORKERS=3
CSR_LLM_CONCURRENCY=24
CSR_EXPORT_PDF=0
```

---

## Troubleshooting

### Common Issues

#### 1. "Unable to create process" Error
**Cause**: Windows Store Python alias conflict
**Fix**: Use uv-managed Python (already configured in scripts)

#### 2. Database Locked
**Cause**: Multiple processes accessing SQLite
**Fix**: Each instance uses isolated `var-v2` directory

#### 3. Ollama Model Not Found
**Cause**: Model not pulled
**Fix**: `ollama pull nomic-embed-text` and `ollama pull gemma3:12b`

#### 4. NVIDIA API 429 Rate Limited
**Cause**: Free tier limits
**Fix**: Reduce `CSR_LLM_CONCURRENCY` and `CSR_TABLE_WORKERS`

#### 5. Out of Memory (OOM)
**Cause**: Large model on limited RAM
**Fix**: Use NVIDIA cloud (no local RAM) or smaller local model

#### 6. Port Already in Use
**Cause**: Service already running
**Fix**: `netstat -ano | findstr :8000` then `taskkill /PID <pid> /F`

### Logs Location
- **Backend**: Console output in terminal
- **Frontend**: Console output in terminal
- **LLM Calls**: `pip-platform/var-v2/llm_call_audit.jsonl`
- **JSON Cache**: `pip-platform/var-v2/json_response_cache/`

### Health Checks
```powershell
# Backend health
curl http://localhost:8000/health

# Frontend health
curl http://localhost:8501/_stcore/health
```

---

## Maintenance

### Update Dependencies
```powershell
cd C:\AI-Tool-Stack\pip-platform\apps\api
uv pip install --upgrade -r requirements.txt

cd C:\AI-Tool-Stack\protocol_extractor_v2
uv pip install --upgrade -r requirements.txt
```

### Backup Database
```powershell
copy C:\AI-Tool-Stack\pip-platform\var-v2\pip.db C:\Backups\pip_$(Get-Date -Format "yyyyMMdd").db
```

### Clear Cache
```powershell
Remove-Item -Recurse -Force C:\AI-Tool-Stack\pip-platform\var-v2\json_response_cache
```

### Reset Database
```powershell
Remove-Item C:\AI-Tool-Stack\pip-platform\var-v2\pip.db
cd C:\AI-Tool-Stack\pip-platform\apps\api
uv run python -c "from pip_api.db.base import init_db; from pip_api.services.bootstrap import bootstrap_org; init_db(); bootstrap_org()"
```

---

## Security Considerations

1. **API Keys**: Store in `.env` files (never commit to version control)
2. **Network**: Bind backend to `0.0.0.0` only in trusted networks
3. **Authentication**: Enable JWT auth in production (`pip_api/config.py`)
4. **HTTPS**: Use reverse proxy (nginx/IIS) with SSL certificates
5. **Firewall**: Restrict ports 8000 and 8501 to trusted IPs

---

## Support

For issues:
1. Check logs in terminal output
2. Verify `.env` configuration
3. Ensure Ollama is running (`ollama serve`)
4. Verify NVIDIA API key has credits
5. Check disk space and RAM availability

---

## File Structure After Deployment

```
C:\AI-Tool-Stack\
├── .env                          # Root environment config
├── deploy_windows_server.ps1     # Automated deployment script
├── start_backend.ps1             # Backend startup
├── start_frontend.ps1            # Frontend startup
├── build_csr.ps1                 # CSR build launcher
├── pip-platform/
│   ├── apps/api/
│   │   ├── pip_api/              # Backend source
│   │   ├── requirements.txt      # Backend deps
│   │   └── .env                  # Backend config (optional)
│   └── var-v2/                   # Isolated data directory
│       ├── pip.db                # SQLite database
│       ├── objects/              # File storage
│       ├── llm_call_audit.jsonl  # LLM usage logs
│       └── json_response_cache/  # Response cache
└── protocol_extractor_v2/
    ├── protocol_extractor.py     # Streamlit entry point
    ├── pdf_extractor_ui.py       # UI components
    ├── pip_bridge.py             # Backend bridge
    ├── requirements.txt          # Frontend deps
    ├── .env                      # Frontend config
    └── csr_tool/                 # CSR build tools
```