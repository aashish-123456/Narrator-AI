# Phase 11B local benchmark

Smoke: granite3.2-vision:latest returned {"status":"ok"} in 9.84s within a 45s timeout.
gemma3:12b is installed and was not called.
The scored prompts did not include the expected ids or boolean answers.
Oncology tables were not sent. Production population was not changed. CSR status remains REVIEW_REQUIRED.

interpret: elapsed 11.24s, timeout False, schema_valid True, correct False, unsupported_claim False, abstention_correct None.
select: elapsed 12.61s, timeout False, schema_valid False, correct False, unsupported_claim False, abstention_correct False.
draft: elapsed 8.33s, timeout False, schema_valid True, correct False, unsupported_claim False, abstention_correct None.
abstain: elapsed 6.51s, timeout False, schema_valid True, correct True, unsupported_claim False, abstention_correct True.
