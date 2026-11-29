# GPU telemetry and health

1. In Host Operations, select the environment, host and one source. Check scrape coverage and
   the expected device list. An absent device is a collection or inventory finding.
2. For temperature, compare recent temperature, board power, utilization and thermal throttling.
   Confirm the limit configured for the hardware before treating a generic threshold as a limit.
3. For XID, inspect the latest reported code and the event count when available. Correlate the
   timestamp with driver logs and use the GPU UUID to identify the device. The last-code gauge
   can persist after the event.
4. For a missing device, verify the exporter profile and expected UUID. For a shared GPU, inspect
   serving metrics for each bound workload. Device readings cannot attribute load to a model.

Production interventions follow the host's maintenance and incident process.
