# Security Policy

Siglum is a local-first governance control plane. Host agents execute their own
tools; Siglum decides, records, approves, blocks, and audits at the gates.

## Defaults

- No remote telemetry is enabled by default.
- Local runtime state lives under `~/.siglum` and must stay outside source
  control.
- Provider credentials should be referenced, not copied into agent-visible
  prompts or tool arguments.
- Secret-looking values are redacted before they are written to evidence.
- The `/siglum/decide`, `/siglum/record`, `/siglum/brief`, and
  `/siglum/pair/request` routes use pairing and signed request headers.
- Header names use the `x-siglum-` prefix.
- Raw broker material uses the `SIGLUM_SECRET_` environment prefix and must be
  scrubbed before child host/tool processes are spawned.

## Current v1.0.0-alpha Boundary

The final action returned to a host must match the final decision receipt in
the hash-chained ledger. This receipt-coherence contract is covered by public
unit and conformance tests.

Current public evidence is not a claim of non-cooperative host control. Stronger
claims require pinned host builds, independent observation, hard egress
profiles, and long soaks with zero unexplained bypass.

## Reporting

Please report security issues privately before public disclosure.
