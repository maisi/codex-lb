## 1. Implement

- [x] 1.1 Parse uvicorn access-log args once and use them in `JsonAccessFormatter` and the health-probe filter.
- [x] 1.2 Assert JSON access fields through the configured handler, keep OIDC `code`/`state` and basic-auth redaction, and cover non-uvicorn records.

## 2. Verify

- [x] 2.1 Run logging/redaction unit tests, ruff, ty and strict OpenSpec validation.
- [ ] 2.2 Sync the requirement into the main spec and archive the change after merge.
