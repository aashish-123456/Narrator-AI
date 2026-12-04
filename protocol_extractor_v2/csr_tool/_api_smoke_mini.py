import asyncio, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent / "pip-platform" / "apps" / "api")]
from dotenv import load_dotenv

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")
import pip_bridge
from pip_bridge import population_llm_status, _REAL_JSON, _text_gateway

print("route", os.environ.get("CSR_LLM_ROUTE_STATUS"))
print("llm", population_llm_status())


async def g():
    gw = _text_gateway(os.environ.get("OLLAMA_MODEL"))
    t = time.time()
    r = await _REAL_JSON(gw, system="json only", prompt='{"ok": true}', max_tokens=64)
    print("json_sec", round(time.time() - t, 1), getattr(r, "data", None))


asyncio.run(g())
import csr_assembly as a

t = time.time()
s = a.summarize_table("Table 1", "|a|1|\n|-|-|\n|x|1|")
print("summary_sec", round(time.time() - t, 1), "words", len((s or "").split()), (s or "")[:100])