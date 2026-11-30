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

## Before querying an unknown GPU host (lesson from LIVE-01)

`nvidia-smi` and NVML-based exporters (DCGM) send RPCs to each GPU's GSP firmware. If a GSP is
already unresponsive, a "read-only" query can block for ~75 s per GPU, log Xid 175 (GSP RPC timeout)
and move the GPU to "GPU Reset Required" (Xid 154). On a shared production host this can end in a
reboot.

1. Read the kernel log first, without touching the GPUs:
   `journalctl -k -b | grep -iE 'NVRM|Xid'`. Any Xid 79/119/154/175 → stop and involve the owner.
2. Map GPUs passively: `/proc/driver/nvidia/gpus/*/information` (bus id → minor), container
   `/dev/nvidiaN` mounts, `CUDA_VISIBLE_DEVICES` in unit files.
3. If an NVML query is still needed, run it once with a short `timeout`, never in a loop, and never
   retry after a timeout.
4. Check persistence mode with the owner before deploying a continuously polling exporter.
