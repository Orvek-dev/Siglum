# Siglum

Siglum은 AI 에이전트 위에 붙는 로컬 우선 거버넌스 컨트롤 플레인입니다.
Hermes, OpenClaw, Claude Code, Codex 같은 실행 호스트가 실제 작업을 하고,
Siglum은 그 행동을 승인, 차단, 기록, 감사합니다.

Siglum은 또 하나의 실행 에이전트가 아닙니다. 호스트는 그대로 일하고,
Siglum은 어떤 행동을 허용할지 판단하고, 결과 증거를 원장에 남기며,
반복 승인 피로를 줄이는 방향으로 권한을 기억합니다.

[English](./README.md) · [호스트 연결](./CONNECTING.md) · [보안](./SECURITY.md)

## 빠른 시작

```bash
python -m pip install -e ".[dev]"
siglum --version
siglum status
```

호스트 연결은 다음 명령부터 확인합니다.

```bash
siglum connect hermes --check
```

## 네 개의 관문

```text
host agent
  | hooks            | base_url           | MCP gateway        | network/fs
  v                  v                    v                    v
Gate 0 hooks    Gate 1 LLM proxy    Gate 2 MCP gateway    Gate 4 egress
       \____________ decide -> auto | notify | ask | deny ____________/
                         receipt + obligations
                Gate 3: /siglum API for remote hooks
```

핵심은 최종 행동-영수증 계약입니다. 호스트가 받은 최종 행동과 원장에 남은
decision receipt가 일치해야 합니다. 최종 행동을 바꿀 수 있는 조건은 사후
수정이 아니라 decision 입력으로 들어가야 합니다.

## 운영자 표면

- `siglum status`: 로컬 준비 상태, 원장 무결성, detector 상태를 봅니다.
- `siglum approvals --pending`: 대기 중인 ASK를 봅니다.
- `siglum approve --parked <id>`: parked ASK를 replay-safe grant로 해소합니다.
- `siglum tui`: fleet, asks, ledger, grants를 한 화면에서 봅니다.
- `siglum observe`: 독립 observer 이벤트를 가져와 우회 분석에 씁니다.

## 정직한 경계

Siglum은 현재 협조적 호스트 통합의 로컬 거버넌스를 목표로 합니다. 호스트가
Siglum을 통과하도록 설정된 경우 hooks, proxy, MCP, approval queue, egress
판정을 게이트할 수 있습니다.

비협조 호스트 강제 통제 주장은 별도 증거가 필요합니다. 실제 핀 호스트,
독립 관측, hard egress profile, 장기 soak가 있어야 하며, 합성 conformance만으로
그 주장을 대신하지 않습니다.

## 개발

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python -m compileall -q src tests
ruff check .
```

빌드 산출물, 로컬 런타임 상태, 장기 도그푸딩 산출물, private eval 자료는 공개
트리에 포함하지 않습니다.
