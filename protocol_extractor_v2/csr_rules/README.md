# CSR Dynamic Rule Engine + MCP (prototype)

Externalises the CSR build rules (routing, content contracts, completeness, display, study-gate)
from hardcoded Python into a **declarative, hot-reloadable rulebook** that is **fired dynamically**
at runtime — and exposes the whole engine over **MCP**.

## Pieces
| File | Role |
|---|---|
| `csr_rules/rulebook.yaml` | the declarative rules (add more `*.yaml` here; no code change) |
| `csr_dynamic_rules.py` | the engine: load → match `when` → fire `action` by priority; `add_rule` + `reload` |
| `csr_rules_mcp.py` | MCP server exposing the engine as tools |

## A rule
```yaml
- id: route-ae-incidence-1222
  category: routing            # routing | contract | completeness | display | gate | lift
  priority: 60                 # higher fires first / wins conflicts
  enabled: true
  when:  { evidence_role: TLF, content_type: TABLE, name_matches: "(?i)incidence|adverse event" }
  action:{ type: ROUTE_TO_SECTION, target: "12.2.2", reason: "AE incidence table" }
```

## Use the engine directly
```python
import csr_dynamic_rules as cdr
e = cdr.engine()
e.resolve_routing({"name": "Incidence of TEAEs", "role": "TLF", "content_type": "TABLE"})
#   -> {"rejected": False, "targets": ["12.2.2", "14"], "fired": [...]}
e.resolve_contract("7")           # -> content contract for §7
e.add_rule({...}); e.reload()     # add/reload at runtime -> fires immediately
```

## Run the MCP server
```
set PYTHONPATH=C:\Users\aashish\Downloads\AI-Tool-Stack\venv\Lib\site-packages
<uv python> csr_rules_mcp.py            # stdio transport
```
Tools: `rule_categories, list_rules, evaluate, route_item, get_contract, add_rule, reload_rules`.

### Register with an MCP client (e.g. Claude Desktop `claude_desktop_config.json`)
```json
{ "mcpServers": {
    "csr-rules": {
      "command": "C:\\Users\\aashish\\AppData\\Roaming\\uv\\python\\cpython-3.12-windows-x86_64-none\\python.exe",
      "args": ["C:\\Users\\aashish\\Downloads\\AI-Tool-Stack\\protocol_extractor_v2\\csr_rules_mcp.py"],
      "env": { "PYTHONPATH": "C:\\Users\\aashish\\Downloads\\AI-Tool-Stack\\venv\\Lib\\site-packages" }
} } }
```

## How it plugs into the build (next step)
Today the engine DECIDES (route here, require a summary, enforce a format, reject foreign); the
existing builders still DO it. To wire it in, have `evidence_router` / `csr_assembly` routing and
`csr_content_contracts` consult `cdr.engine()` instead of their hardcoded branches — so the live
build is driven by the rulebook, and a rule change (or an MCP `add_rule`) changes the build with no
code edit. Requires `mcp==1.30.0` (FastMCP) in the venv.
