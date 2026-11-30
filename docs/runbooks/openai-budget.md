# Runbook: OpenAI monthly budget

Alerts: `OpenAiMonthlyBudgetHigh`, `OpenAiMonthlyBudgetExceeded`,
`OpenAiMonthlyBudgetProjectedOverrun`, `OpenAiCostDataUnavailable` (ADR-022).

## What the numbers mean

- **Spend** is the month-to-date (UTC calendar month) cost reported by the OpenAI Costs API
  (`/v1/organization/costs`), read by the web console with an organization Admin API key.
- **Budget** is declared by the operator (`OPENAI_MONTHLY_BUDGET`, optional
  `OPENAI_BUDGET_CURRENCY`, default `usd`). OpenAI has no supported "remaining balance" endpoint,
  so the console cannot read prepaid credits; set the budget to what the organization may spend
  this month (or to the remaining credit).
- **Projection** is linear (`spend / elapsed fraction of the month`), shown only after 10% of the
  month. A single large batch job inflates it for a while.
- OpenAI consolidates costs per day, so spend can lag real usage by hours. These alerts are an
  early warning, not a spending stop: configure usage limits in the OpenAI organization as well.

## Triage

1. Open the console, **OpenAI** page: the budget card shows spend, budget and projection; the key
   list shows which API key and model drive the cost.
2. Unknown or unlisted key with high cost: revoke or rotate it in the OpenAI dashboard.
3. Expected growth: raise `OPENAI_MONTHLY_BUDGET` in `~/.config/inferenceops/console.env` and
   restart the console (`systemctl --user restart inferenceops-console`).

## `OpenAiCostDataUnavailable`

The console could not read the Costs API: budget alerts are blind (this is not zero spend).

- `openai 401/403: admin key rejected` — the key is not an Admin key or was revoked.
- `openai timeout` / `unreachable` — outbound HTTPS from the monitoring host.
- `openai 429` — rate limited; the console reads at most every 5 minutes, check other clients.

Check from the host: `curl -su USER:PASS http://127.0.0.1:3300/api/metrics` (console credentials).
A console scrape failure appears as `MetricsScrapeFailed` for the cost exporter target.
