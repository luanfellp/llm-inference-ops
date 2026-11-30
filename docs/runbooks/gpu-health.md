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

## When a GPU stops answering (Xid 175 → Xid 154)

Observed pattern: the GPU's GSP firmware stops answering RPCs, possibly while the GPU is idle and
cool. Whatever process asks next (an inference worker, `nvidia-smi`, the DCGM exporter) blocks
for ~75 s, the kernel logs Xid 175 and then Xid 154 "GPU Reset Required". The process named in the
Xid line is usually a victim, not the cause; the RPC that timed out varies between occurrences.
Kernel `soft lockup` traces inside `rm_ioctl` may appear, and other GPUs' driver calls can stall
too, so `nvidia-smi` and exporter scrapes become slow for every GPU (`MetricsScrapeFailed`).

1. Do not retry NVML tools in a loop. Read `journalctl -k -b | grep -iE 'Xid|soft lockup'`.
2. Collect evidence **before** resetting: `sudo nvidia-bug-report.sh --safe-mode --extra-system-data`.
3. Stop processes using the affected GPUs (including the exporter), then reset all GPUs of an
   NVLink group together (`sudo timeout 300 nvidia-smi -r -i A,B`); reboot if the reset fails.
4. Check the BMC/iDRAC event log for PCIe/GPU events at the same timestamps (firmware-first error
   handling may hide AER errors from Linux).
5. Escalate with the bug report, Xid timeline and board serials (printed in the kernel log).
