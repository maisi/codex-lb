## 1. Implement

- [x] 1.1 Add an access-log filter that drops successful health-probe lines and wire it into `build_log_config()`.
- [x] 1.2 Add a regression test through the configured access handler for text and JSON formats.

## 2. Verify

- [x] 2.1 Run focused logging/CLI tests, ruff, ty and strict OpenSpec validation.
- [ ] 2.2 After deploy, confirm the codex-lb Loki stream drops by ~95% and failing probes still log.
- [ ] 2.3 Sync the requirement into the main spec and archive the change.
