# Claims and proofs

A person can record claims and attach supporting or opposing proof from project papers or experiment runs. The server computes warning flags and never changes a claim's text.

## How it works

The server keeps claims and proofs in [claims/](../../src/research_bridge_server/claims/).

- [models.py](../../src/research_bridge_server/claims/models.py) defines `Claim`, `Proof`, `ClaimFlag`, `ClaimState`, `ProofKind`, `ProofMeaning`, `RunResult`, and the `ResultProvider` protocol.
- [repository.py](../../src/research_bridge_server/claims/repository.py) and [proof_repository.py](../../src/research_bridge_server/claims/proof_repository.py) read and write `claims` and `claim_proofs`.
- [service.py](../../src/research_bridge_server/claims/service.py) handles claims. [proof_service.py](../../src/research_bridge_server/claims/proof_service.py) enforces quote length (max 75 words), the refusal of unverified agent numbers, and checking a proof. [claim_reader.py](../../src/research_bridge_server/claims/claim_reader.py) works out the flags of many claims at once.
- [router.py](../../src/research_bridge_server/claims/router.py) exposes:
  - `GET`, `POST /api/projects/{project_id}/claims`
  - `GET`, `PATCH /api/claims/{claim_id}`
  - `POST /api/claims/{claim_id}/proofs`
  - `DELETE /api/proofs/{proof_id}`
  - `POST /api/proofs/{proof_id}/check`
  - `GET /api/claims/{claim_id}/trace`

## Rules and limits

- Every claim and proof belongs to one organization. Another organization gets `404`.
- Flags (`no_proof`, `result_changed`, `paper_retracted`, `code_not_committed`, `only_one_run`, `reported_by_agent`, `speaks_against`) are computed by the server and cannot be set by hand.
- Paper proofs require a page and a quote of at most 75 words.
- A number reported by an agent without its results file attached cannot support a claim (`409`).
- `result_changed` stays until a person calls `POST /api/proofs/{proof_id}/check`.
- A paper used as proof cannot be deleted (`409`).
- `paper_retracted` uses what OpenAlex said when the paper was added. A retraction published later is not noticed.
- Run results are read through the `ResultProvider` interface; by default `NoRunsProvider` returns `None` until experiment runs are added.

## Checks

Covered by [tests/test_claims.py](../../tests/test_claims.py): every flag, changed value cleared by `check`, unverified agent number refusal, quote word limit, opposing-only proof, deleting a paper used as proof, claim trace with missing steps, engineering-only project, and isolation between organizations.
