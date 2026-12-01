# GPU allocation (GPU-02)

The **GPUs** page opens with *Allocation now*: one tile per physical GPU, built from the inventory's
declarations checked against observed memory (ADR-026). The inventory is the source of truth; the
console never guesses which process owns a GPU.

| State | Meaning | What to do |
|---|---|---|
| Free | No declared service, memory ≤ 1 GiB | Available for a new deployment |
| Allocated | Bound by `gpu_bindings` to a target that is up | Nothing |
| Declared use | Listed in the exporter's `unmanaged_usage` (in use, no `/metrics`) | Prefer exposing metrics and binding a target |
| Unowned | Memory > 1 GiB, nothing declared (alert `GpuMemoryWithoutBinding` after 15 min) | See below |
| Service down | Bound targets report `up == 0` | See [no-data](no-data.md) and the engine runbooks |
| Not observed | Bound target has no `up` series yet | Check the rendered config was applied |
| Suspect | XID errors in the window | Follow [gpu-health](gpu-health.md); drain before allocating |
| No reading | Expected GPU with no memory reading | Exporter or device problem; never assume free |

## GpuMemoryWithoutBinding

Something holds GPU memory that the inventory does not explain: a manual deployment, a leftover
process, or a target whose `gpu_bindings` is missing or wrong.

1. Identify the workload passively (unit files, `CUDA_VISIBLE_DEVICES`, container `/dev/nvidiaN`
   mounts). Do not run NVML queries on a host with GSP issues (see [gpu-health](gpu-health.md)).
2. If it is a serving engine with `/metrics`, add a target with `gpu_bindings` to the private
   inventory, re-render and reinstall the bundle.
3. If it cannot expose metrics, declare it under the GPU exporter:
   ```yaml
   unmanaged_usage:
     - {gpu_uuid: GPU-..., owner: short-label}
   ```
   `owner` is a short label (no free text). A GPU cannot be both bound and declared unmanaged.
4. If it is a leftover, stop it with the owner of the host.

The 1 GiB threshold keeps driver/context residue out and is shared by the alert and the console.
