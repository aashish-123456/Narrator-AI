# Worker lifecycle

Verified by `python tests_phase36_9_worker.py` (exit 0, 5 passed, 0 failed) and one native-page run.

| Event | Result |
|---|---|
| User cancel | State `CANCELLED`, class `user_cancellation`. Child and grandchild processes were not alive afterward. |
| Job deadline | State `EXTRACTION_FAILED`, class `job_deadline`. |
| Dead worker pid | State `EXTRACTION_FAILED`, class `worker_crash`. |
| Duplicate submit | Same job id. One running worker. |
| Completed flag without validation | Stored as `VALIDATION_FAILED`. `library_visible_as_complete` false. |
| Native one-page extract | Job `c96f7dcd45184372af5129f5efceccb4`, state `COMPLETED`, 18 seconds, `llm_calls` 0, coverage 100, 1 page. Isolated sqlite under `native_extract/jobs/pipeline_library`. |
| ELCA-1016 | Not submitted to `extract_pdf`. Contained as `PARTIALLY_EXTRACTED`. |

The native stored text begins with the synthetic sentence and stops at "text layer a". The source continues through "worker-path check." Pipeline coverage of 100 did not preserve the full sentence.
