# Connecting a Host Agent to Siglum

Siglum supports cooperative host integrations. The host keeps executing its own
tools, while Siglum decides and records at the configured gates.

## Hermes

Start with a local preflight:

```bash
siglum connect hermes --check
```

The generated Hermes configuration should route model calls through the Siglum
proxy and tool decisions through the signed API surface.

```bash
siglum proxy --bind 127.0.0.1 --port 8788
siglum pair --request hermes
siglum pair --approve <pairing-code>
```

The host-facing routes are:

```text
POST /siglum/pair/request
POST /siglum/decide
POST /siglum/record
GET  /siglum/brief
```

Pairing is never zero-confirm. Operators approve the pairing code before the
host can send trusted decision traffic.

## OpenClaw

OpenClaw integration uses the same control-plane concepts: a proxy path, a
signed decision API, and an approval transport. Treat real-host coverage as
pending until a pinned OpenClaw build has surface discovery, smoke, rehearsal,
and soak evidence.

## Operator Recovery

If a host receives an ASK response, resolve it outside the governed host:

```bash
siglum approvals --pending
siglum approve --parked <id>
```

Then let the host retry the same action. The replay grant is scoped to the
approved action rather than becoming a broad standing permission.
