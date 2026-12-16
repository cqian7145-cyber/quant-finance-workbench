# Backend API & Job Contracts (`API_CONTRACTS.md`)

## Conventions

- **Base Prefix:** `/api/v1`
- **Timestamps:** ISO-8601 UTC (`YYYY-MM-DDTHH:MM:SSZ`); US trading sessions displayed in `America/New_York`.
- **Error Envelope:**
  ```json
  {
    "error": {
      "code": "ERROR_CODE",
      "message": "Human-readable explanation",
      "details": {},
      "request_id": "uuid"
    }
  }
  ```
- **Background Jobs:** Asynchronous endpoints return `job_id` with status lifecycle `QUEUED -> RUNNING -> SUCCEEDED | FAILED | CANCEL_REQUESTED | CANCELLED`, persisted in `system.jobs` with idempotency key support, atomic artifact staging, and full error traceback capture.
- **Prohibited Endpoints:** `/orders`, `/place-order`, `/broker/trade`, `/transfer` — strictly forbidden and asserted absent by automated security tests.
