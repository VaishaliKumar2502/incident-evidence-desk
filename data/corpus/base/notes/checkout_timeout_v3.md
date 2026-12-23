# Checkout Timeout Runbook v3 (procedure note)

- source_id: RB-CHECKOUT-TIMEOUT
- version_id: v3
- service: checkout
- recorded_at_utc: 2026-02-15T10:00:00Z
- authority: approved procedure guidance (not incident-specific approval)

## Diagnostics [span: diagnostics]
1. Check checkout error rate and upstream dependency latency.
2. Capture request IDs and compare with alert window.
3. Check dependency health for payments and inventory before declaring root cause.

## Rollback guard [span: rollback_guard]
If rollback is considered, confirm incident-specific recorded approval and incident commander authorization before any state-changing action. Runbook guidance does not grant incident-specific approval.
