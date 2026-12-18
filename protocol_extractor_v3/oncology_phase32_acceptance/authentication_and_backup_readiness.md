# Authentication and backup

Authentication: BLOCKED_NOT_CONFIGURED.
Authlib installed: True.
Secret files present: False.
Required OIDC settings are redirect_uri, cookie_secret, client_id, client_secret, and server_metadata_url. The redirect URI must be the OAuth callback. A typed reviewer name is not identity.
No credentials were created. No authenticated reviewer test was run.

Measured production sqlite: e3c7fdf610eed8a97bacc4927952b5ce2074e59f623facc2bc3ef953c6ff68b1.
Phase 30 and Phase 31 recorded hash match: True.
Historical Phase 17 hash match: False.
The current file differs from the Phase 17 hash because a later compatibility run wrote synthetic rows and those rows were later removed. The file bytes did not return to the earlier image. The historical hash was not replaced.
A historical file exists at `oncology_phase17_combined_validation/_baseline_backup/csr_evidence.sqlite`. Its measured hash is `0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2`, which matches the recorded Phase 17 hash. It is a historical image of that earlier file. It is not a backup of the current production database, and it was not created in this phase.
Current production backup: NOT_VERIFIED. No backup was created.
