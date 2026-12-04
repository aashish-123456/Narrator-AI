import json, os
from pathlib import Path
Path(os.environ['CSR_JOB_RESULT']).write_text(json.dumps({
  'state': 'COMPLETED', 'validation_passed': False, 'coverage_pct': 0,
  'coverage_validator_ran': False, 'exit_code': 0}), encoding='utf-8')
