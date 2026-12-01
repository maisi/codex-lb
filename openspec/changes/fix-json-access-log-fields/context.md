# Context

Uvicorn logs access lines as
`logger.info('%s - "%s %s HTTP/%s" %d', client_addr, method, path, http_version, status_code)`.
Its text `AccessFormatter.formatMessage` copies the record and adds
`client_addr`, `request_line` and `status_code` attributes on the copy only, so
any other formatter or filter sees just `record.args`. The previous JSON
formatter test set those attributes by hand, which is why it never caught the
`null` output; tests now build records with the real args.

Example JSON line after the fix:

```json
{"type": "access", "client": "10.0.0.131:36272", "request": "GET /v1/responses HTTP/1.1", "status": 200}
```

`status` is the integer code (no reason phrase), so log queries can filter
numerically, e.g. `status >= 500` in LogQL after `| json`.
