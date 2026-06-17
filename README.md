# Siglum

Siglum is a local-first governance control plane for AI agents. It sits above
host agents such as Hermes, OpenClaw, Claude Code, and Codex, and gives an
operator one place to approve, block, audit, and remember decisions.

Siglum is not another execution agent. The host still does the work. Siglum
decides whether the work may run, records what happened, and uses evidence to
reduce repeated approval prompts over time.

[한국어](./README.ko.md) · [Connecting hosts](./CONNECTING.md) · [Security](./SECURITY.md)

## Quickstart

```bash
python -m pip install -e ".[dev]"
siglum --version
siglum status
```

For host setup, start with:

```bash
siglum connect hermes --check
```

## The Four Gates

```text
host agent
  | hooks            | base_url           | MCP gateway        | network/fs
  v                  v                    v                    v
Gate 0 hooks    Gate 1 LLM proxy    Gate 2 MCP gateway    Gate 4 egress
       \____________ decide -> auto | notify | ask | deny ____________/
                         receipt + obligations
                Gate 3: /siglum API for remote hooks
```

The final-action receipt contract is the center of the product: the action
returned to a host must match the decision receipt in the ledger. Conditions
that can change the final action are inputs to the decision, not post-hoc
mutations.

## Operator Surfaces

- `siglum status` shows local readiness, ledger integrity, and detector status.
- `siglum approvals --pending` lists parked asks.
- `siglum approve --parked <id>` resolves a parked ask with a replay-safe grant.
- `siglum tui` opens the control tower view for fleet, asks, ledger, and grants.
- `siglum observe` imports independent observer events for bypass analysis.

## Honest boundary

Siglum currently targets local governance for cooperative host integrations. It
can gate hooks, proxy calls, MCP requests, approval queues, and egress decisions
where the host is configured to route through Siglum.

Hard claims about non-cooperative host enforcement require separate evidence:
host pinning, independent observation, hard egress profiles, and long soaks.
Those artifacts are not implied by synthetic conformance alone.

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python -m compileall -q src tests
ruff check .
```

Generated build output, local runtime state, long-run dogfood artifacts, and
private eval material do not belong in this public tree.
