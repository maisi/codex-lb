## ADDED Requirements

### Requirement: JSON access-log lines carry client, request and status
When `CODEX_LB_LOG_FORMAT=json`, each HTTP access-log line MUST include the client address as `client`, the request line as `request` (method, path with query string, and HTTP version, with the same credential redaction as the text format), and the integer response status as `status`.

#### Scenario: Proxied request is logged in JSON
- **WHEN** a client at `10.0.0.131:36272` sends `GET /v1/responses` over HTTP/1.1 and receives `200`
- **THEN** the JSON access line has `client` `10.0.0.131:36272`, `request` `GET /v1/responses HTTP/1.1` and `status` `200`

#### Scenario: Credential-bearing callback query is redacted
- **WHEN** a request to `/api/dashboard-auth/oidc/callback` carries `code` and `state` query parameters
- **THEN** the JSON access line's `request` field does not contain their values
