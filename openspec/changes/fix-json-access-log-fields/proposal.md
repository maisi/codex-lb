## Why

With `CODEX_LB_LOG_FORMAT=json`, every access-log line renders
`"client": null, "request": null, "status": null`. `JsonAccessFormatter` reads
`client_addr`/`request_line`/`status_code` record attributes that uvicorn only
sets inside its own text `AccessFormatter` (on a copy of the record), so JSON
access logs carry no information about the request. Found while adding the
health-probe access-log filter (maisi/codex-lb#83).

## What Changes

- Derive `client`, `request` and `status` from uvicorn's access-log args
  `(client_addr, method, path, http_version, status_code)`, with the existing
  request-line redaction applied.
- Share one parser between the JSON formatter and the health-probe filter.
- Records that are not in uvicorn's access shape keep `null` fields.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `proxy-runtime-observability`: JSON access-log lines carry client, request and status.

## Impact

`app/core/runtime_logging.py` and unit tests. Text log format is unchanged. No
configuration, dependency or schema change.
