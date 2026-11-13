# Database security and retention

## Transaction boundary

Repositories receive an existing SQLAlchemy `Session` and never commit it.
Application services own the transaction with `session_scope`; successful
blocks commit, while exceptions roll back and re-raise. This prevents a
partially persisted signal, risk decision, or audit event.

## Supabase RLS

Migration `9f2d1e4a6b7c` enables row-level security on every application table.
The `authenticated` role is read-only, and the `service_role` is the only role
allowed to write. Backend jobs that use the privileged database connection must
keep the service-role credential server-side and must not expose it to the
dashboard, Telegram, MCP, or browser clients.

The migration can be rolled back with:

```powershell
python -m alembic downgrade de1c5cabbcea
```

## Audit events and retention

`SystemEventRepository.record` stores operational and audit events. Retention
is explicit through `delete_before(cutoff)`, which should be called by a
supervised maintenance job according to the deployment retention policy. The
`occurred_at` index keeps retention and time-window queries bounded.

Never store API keys, authorization headers, raw prompts, or provider secrets in
`event_metadata`, `input_metadata`, or `output_metadata`.
