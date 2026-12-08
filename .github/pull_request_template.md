## Change scope

Describe the implemented behavior and link the relevant requirements or issue.

## Verification

- [ ] The feature-branch HEAD has a successful `Verify clinic modules` run.
- [ ] The proposed PR merge revision has a successful `Verify clinic modules` run.
- [ ] Server, client, Docker/BPMN, Kafka and recovery tests relevant to the change pass.
- [ ] Database migrations and backward-compatibility effects have been reviewed.
- [ ] No real patient data, live secrets or confidential credentials are included.

## Release boundary

- [ ] This change is intended for the **development demonstration**, not a
      production clinic deployment.
- [ ] Any production blockers or unimplemented domain integrations are documented.
- [ ] Integration method and commit attribution have been reviewed before merging.
- [ ] Explicit maintainer approval has been obtained.

See `ops/integration-readiness.md` for the acceptance procedure. This
template does not authorize or automate a merge.
