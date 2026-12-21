# Integration readiness — development demo, not production release

## Scope

This document governs code integration from `fix/verified-defects-2026-12-07`
to `main`. It does **not** approve use with live patient information, clinical
operations, external manufacturing, payment processing, or internet-facing
production traffic. Those capabilities require separate designs and reviews.

## Automated acceptance gates

The `Verify clinic modules` workflow runs on:

- pushes to the development branch;
- pull requests whose **base** is `main` (validation of proposed integration);
- pushes to `main` after a merge;
- an explicitly requested manual `workflow_dispatch` run when GitHub makes
  that workflow available on the default branch.

This workflow uses committed `.env.example` **synthetic development credentials**
and disposable Docker volumes; it must never be supplied real patient data or
live secrets. The jobs include Maven server/client suites and Docker patient,
clinic, laboratory, Kafka recovery, alert-preview and migration scenarios.
The monitoring and alerting checks do not contact an external webhook.

Concurrency cancels obsolete runs for the same branch or pull request so that
outdated CI results are not mistaken for current acceptance. Always confirm
the workflow is **green for the exact proposed commit or PR merge revision**.

## Human-controlled integration

1. Confirm the feature branch has the intended final changes and a successful
   GitHub Actions run at its current HEAD.
2. Open a pull request targeting `main` only when ready for code review.
   A pull request is not automatically opened by the workflow.
3. Review the changed source files, migrations, BPMN model, Docker configuration
   and tests. Confirm the PR CI run succeeds against the proposed merge.
4. Verify no real secrets or personal data appear in the diff, commit history,
   logs, CI artifacts or configuration.
5. Decide the desired history policy and commit identity **before** merging.
   Squash merging creates a new commit on `main`; the author and committer
   displayed by GitHub depend on the merge method, account, and chosen metadata.
   Review the merge UI rather than presuming any attribution.
6. Only a human with repository merge permission explicitly approves and merges.
   This repository workflow has read-only GitHub token permissions and does not
   contain an automatic merge step.
7. Confirm a fresh `main` push workflow succeeds on the resulting commit.

## Explicit non-goals

A passing development CI suite establishes that the implemented demonstration
behaves as tested. It is not a security certification or clinical-production
approval. Current documented gaps include MFA/SSO, deployment-grade HTTPS and
secret rotation, monitoring operations, data retention and privacy controls,
real laboratory product/fulfilment integration, and legally issued invoices
or real payment processing.

For operational monitoring procedures, see `ops/lab-monitoring-runbook.md`.
