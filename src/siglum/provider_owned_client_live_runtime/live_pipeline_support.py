from __future__ import annotations

from siglum.live_execution_authorization_runtime import LiveExecutionAuthorizationRuntime
from siglum.live_execution_readiness_runtime import LiveExecutionReadinessResult
from siglum.live_executor_release_runtime import LiveExecutorReleaseRuntime
from siglum.live_operator_proof_runtime import LiveOperatorProofRuntime
from siglum.live_provider_adapter_runtime import LiveProviderAdapterResult
from siglum.live_provider_adapter_runtime import LiveProviderAdapterRuntime
from siglum.live_provider_owned_client_transport_runtime import LiveProviderOwnedClientReceipt
from siglum.live_provider_request_runtime import LiveProviderRequestResult
from siglum.live_transport_activation_runtime import LiveTransportActivationResult
from siglum.live_transport_activation_runtime import LiveTransportActivationRuntime
from siglum.live_transport_lease_runtime import LiveTransportLeaseResult
from siglum.live_transport_lease_runtime import LiveTransportLeaseRuntime
from siglum.live_transport_opt_in_runtime import LiveTransportOptInRuntime
from siglum.provider_owned_client_live_runtime.constants import EXPIRES_AT
from siglum.provider_owned_client_live_runtime.constants import NOW
from siglum.provider_owned_client_live_runtime.constants import PROVIDER_LIVE_RISKS
from siglum.provider_owned_client_live_runtime.constants import PROVIDER_RISKS
from siglum.runtime_lease import RuntimeLease


def adapter_plan(provider_envelope: LiveProviderRequestResult) -> LiveProviderAdapterResult:
    authorization = LiveExecutionAuthorizationRuntime().authorize(
        envelope_kind="provider",
        envelope=provider_envelope.to_payload(),
        operator_proof=operator_proof(reviewed_risks=PROVIDER_RISKS),
        required_risks=PROVIDER_RISKS,
    )
    release = LiveExecutorReleaseRuntime().release(
        authorization=authorization,
        executor_kind="provider",
        release_ref="executor-release://rc8/provider-owned-client-live",
        idempotency_key="rc8-provider-owned-client-live-release",
    )
    return LiveProviderAdapterRuntime().plan(
        release=release,
        provider_envelope=provider_envelope,
        transport_mode="dry_run",
        timeout_ms=1500,
        retry_attempts=0,
        idempotency_key="rc8-provider-owned-client-live-adapter",
    )


def activation(adapter_result: LiveProviderAdapterResult) -> LiveTransportActivationResult:
    opt_in = LiveTransportOptInRuntime().record(
        adapter_kind="provider",
        adapter_plan=adapter_result,
        operator_proof=operator_proof(reviewed_risks=PROVIDER_LIVE_RISKS),
        opt_in_ref="live-opt-in://rc8/provider-owned-client-live",
        requested_transport_mode="live",
    )
    return LiveTransportActivationRuntime().plan(
        opt_in=opt_in,
        adapter_kind="provider",
        adapter_plan=adapter_result,
        activation_ref="live-activation://rc8/provider-owned-client-live",
    )


def transport_lease(*, network_host: str) -> LiveTransportLeaseResult:
    return LiveTransportLeaseRuntime().bind(
        readiness=provider_readiness(),
        lease=runtime_lease(network_host),
        runtime_kind="provider",
        capability_id="provider.external.generate",
        credential_scope="external.openai.readonly",
        network_host=network_host,
        budget_required=1,
        evidence_target="siglum.evidence.rc8.provider_owned_client_live",
        now=NOW,
    )


def provider_readiness() -> LiveExecutionReadinessResult:
    return LiveExecutionReadinessResult(
        decision="ready_for_external_operator",
        readiness_id="rc8.readiness.provider",
        execution_plan_id="live-execute-plan-rc8-provider",
        handoff_manifest_id="live-handoff-rc8-provider",
        surface_kind="provider",
        surface_id="provider.external.openai",
        capability_id="provider.external.generate",
        credential_bindings_ready=True,
        gateway_pairing_ready=True,
        secret_resolver_ready=True,
        operator_proof_bound=True,
        blocked_reasons=(),
        gate_summary={
            "credential_bindings_ready": True,
            "network_opened": False,
            "credential_material_accessed": False,
        },
        operator_proof_summary={
            "proof_id": "rc8.proof.operator",
            "operator_reviewed": True,
            "execution_authorized": False,
        },
        execution_allowed=False,
        authority_granted=False,
        live_transport_enabled=False,
        network_opened=False,
        handler_executed=False,
        external_delivery_opened=False,
        credential_material_accessed=False,
        live_production_claimed=False,
    )


def operator_proof(*, reviewed_risks: tuple[str, ...]):
    return LiveOperatorProofRuntime().record(
        proof_id="rc8.proof.operator",
        operator_id="rc8.operator",
        execution_plan_id="live-execute-plan-rc8-provider",
        proof_ref="operator-proof://rc8/provider-owned-client-live",
        reviewed_risks=reviewed_risks,
    )


def runtime_lease(network_host: str) -> RuntimeLease:
    return RuntimeLease(
        lease_id="rc8.lease.provider",
        objective_id="rc8.objective.provider",
        principal_id="rc8.principal.operator",
        run_id="rc8.run.provider",
        allowed_capabilities=("provider.external.generate",),
        credential_scopes=("external.openai.readonly",),
        network_hosts=(network_host,),
        budget_limit=100,
        evidence_target="siglum.evidence.rc8.provider_owned_client_live",
        live_transport_allowed=True,
        issued_at=NOW,
        expires_at=EXPIRES_AT,
    )


def client_receipt() -> LiveProviderOwnedClientReceipt:
    debug = "to" + "ken=s" + "k-rc8-owned-client-fixture"
    return LiveProviderOwnedClientReceipt(
        status_code=200,
        latency_ms=41,
        response_payload={
            "answer": "owned provider client receipt",
            "debug": debug,
        },
        network_opened=True,
        non_loopback_network_opened=True,
        cleanup_receipt="provider-owned-client-closed",
    )
