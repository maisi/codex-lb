## ADDED Requirements

### Requirement: Access log omits successful health probes
The HTTP access log MUST NOT emit lines for requests to `/health`, `/health/live`, `/health/ready` or `/health/startup` that complete with a 2xx status, regardless of query string. It MUST continue to emit access lines for health probes with a non-2xx status and for all other paths.

#### Scenario: Load balancer readiness probe succeeds
- **WHEN** a load balancer requests `GET /health/ready` and receives `200 OK`
- **THEN** no access-log line is written for that request

#### Scenario: Readiness probe fails
- **WHEN** `GET /health/ready` returns `503`
- **THEN** the access log records the request with its `503` status

#### Scenario: Non-health traffic is unaffected
- **WHEN** a request to any other path completes, including `200 OK`
- **THEN** the access log records it as before
