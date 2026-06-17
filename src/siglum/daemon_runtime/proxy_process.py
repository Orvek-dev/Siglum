from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    from siglum.adapters.claude_code_hook import ControlPlaneState
    from siglum.decision_api_runtime import HostKind
    from siglum.pairing_runtime import PairingManager
    from siglum.proxy_runtime import LlmProxyEngine, run_proxy_server, seed_proxy_capability_store
    from siglum.trust_loop_runtime import SQLiteControlPlaneStore
    from siglum.siglumd_runtime import SiglumApiSurface

    config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    home = Path(str(config["home"]))
    store = SQLiteControlPlaneStore(home / "control-plane" / "state.sqlite3")
    state = ControlPlaneState(home)
    engine = state.build_engine(capabilities=seed_proxy_capability_store())
    owned = frozenset(HostKind(str(host)) for host in config.get("hook_owned_hosts", []))
    proxy = LlmProxyEngine(
        engine=engine,
        store=store,
        persist_taint=state.save_taint,
        hook_owned_hosts=owned,
    )
    pairing = PairingManager(store)
    print("Siglum llm proxy daemon starting", flush=True)
    run_proxy_server(
        host=str(config["bind"]),
        port=int(config["port"]),
        engine=proxy,
        upstream_base=str(config["upstream"]),
        api=SiglumApiSurface(engine=engine, pairing=pairing),
        v1_token_required=bool(config.get("v1_token_required")),
        pairing=pairing,
        ready_file=Path(str(config["ready_file"])),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
