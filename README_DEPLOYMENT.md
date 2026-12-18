# Protocol Intelligence Platform - Windows Deployment Package

## 🚀 Quick Start (3 Steps)

### 1. Run Automated Deployment
```powershell
# Right-click PowerShell → "Run as Administrator"
cd C:\AI-Tool-Stack
.\deploy_windows_server.ps1
```

### 2. Configure API Key
Edit `.env` file and add your NVIDIA API key:
```env
NVIDIA_API_KEY=nvapi-your-actual-key-here
```
Get key from: https://integrate.api.nvidia.com/

### 3. Start Services
**Option A: Double-click** `start_all.bat` (opens two windows)

**Option B: Manual (two terminals)**
```powershell
# Terminal 1 - Backend
.\start_backend.ps1

# Terminal 2 - Frontend
.\start_frontend.ps1
```

### 4. Access Application
- **Frontend**: http://localhost:8501
- **Backend API**: http://localhost:8000
- **API Documentation**: http://localhost:8000/docs

---

## 📁 Files in This Package

| File | Purpose |
|------|---------|
| `deploy_windows_server.ps1` | **Main deployment script** - installs everything |
| `start_backend.ps1` | Starts FastAPI backend (port 8000) |
| `start_frontend.ps1` | Starts Streamlit frontend (port 8501) |
| `build_csr.ps1` | Starts frontend with CSR build config |
| `start_all.bat` | Opens both services in separate windows |
| `install_services.ps1` | Installs as Windows services (production) |
| `health_check.ps1` | Verifies all components working |
| `.env.example` | Template for environment configuration |
| `DEPLOYMENT_GUIDE.md` | Complete documentation |

---

## 🔧 Requirements

- **Windows Server 2019/2022** or **Windows 10/11 Pro**
- **Python 3.12** (auto-installed by deploy script)
- **16 GB RAM** minimum (15.7 GB available)
- **10 GB free disk space**
- **Internet access** for NVIDIA API

---

## 🤖 LLM Configuration

### Default: NVIDIA Nemotron (Free Cloud)
```env
CSR_LLM_PROVIDER=nvidia
NVIDIA_API_KEY=nvapi-xxx
NVIDIA_MODEL=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
```
- No local GPU/RAM needed
- Free tier: 6 concurrent requests
- Best for: Clinical tables, figures, CSR generation

### Alternative: Ollama Local (Free, Needs RAM)
```env
CSR_LLM_PROVIDER=ollama
CSR_LLM_ROUTING=local
OLLAMA_MODEL=gemma3:12b
```
- Requires 8+ GB RAM for model
- Run: `ollama pull gemma3:12b`

### Alternative: Anthropic Claude (Paid)
```env
CSR_LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-xxx
```

---

## 🏭 Production Deployment

### Install as Windows Services
```powershell
# Run as Administrator
.\install_services.ps1
```
Services auto-start on boot:
- `PIP-Backend` (port 8000)
- `PIP-Frontend` (port 8501)

### Manage Services
```powershell
nssm start PIP-Backend
nssm stop PIP-Frontend
nssm restart PIP-Backend
nssm status PIP-Frontend
```

### Logs
```
C:\AI-Tool-Stack\logs\backend_stdout.log
C:\AI-Tool-Stack\logs\frontend_stdout.log
```

---

## 🔍 Health Checks

```powershell
# Run comprehensive health check
.\health_check.ps1
```

Checks:
- ✓ Backend API (port 8000)
- ✓ Frontend (port 8501)
- ✓ Database connectivity
- ✓ Ollama embeddings
- ✓ NVIDIA API key configured
- ✓ Disk space & memory

---

## 📊 CSR Build (Clinical Study Reports)

For full CSR generation, use the optimized launcher:
```powershell
.\build_csr.ps1
```

Settings optimized for NVIDIA free tier:
- 6 parallel table workers
- 6 parallel figure workers
- Response caching enabled
- PDF export disabled (faster)

---

## 🛠 Troubleshooting

| Issue | Solution |
|-------|----------|
| "Unable to create process" | Use provided scripts (they use uv Python) |
| Database locked | Each instance uses isolated `var-v2` folder |
| Ollama model not found | `ollama pull nomic-embed-text` |
| NVIDIA 429 rate limit | Reduce `CSR_LLM_CONCURRENCY` to 3 |
| Out of memory | Use NVIDIA cloud (no local RAM) |
| Port in use | `netstat -ano \| findstr :8000` then `taskkill /PID <pid> /F` |

---

## 📞 Support

1. Run `.\health_check.ps1` for diagnostics
2. Check terminal output for errors
3. Verify `.env` has correct API keys
4. Ensure Ollama is running: `ollama serve`
5. Check NVIDIA API key has credits at https://integrate.api.nvidia.com/

---

## 📚 Full Documentation

See `DEPLOYMENT_GUIDE.md` for:
- Detailed manual installation steps
- All configuration options
- Performance tuning
- Security considerations
- Maintenance procedures
- File structure reference