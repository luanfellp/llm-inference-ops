/**
 * GPU allocation (GPU-02, ADR-026): what runs on each GPU, from the inventory's declarations
 * (gpu_bindings, unmanaged_usage) checked against observed GPU memory. Pure: no I/O, no defaults.
 * Absence is never zero: without a memory reading a GPU is "unknown", never "free".
 */

/** Same threshold as GpuMemoryWithoutBinding (monitoring/alerts/allocation.yml). */
export const UNEXPLAINED_BYTES = 2 ** 30;

export type GpuState = "suspect" | "unknown" | "unexplained" | "free" | "allocated" | "down" | "unobserved" | "unmanaged";
export const GPU_STATES: GpuState[] = ["allocated", "unmanaged", "free", "unexplained", "down", "unobserved", "suspect", "unknown"];

export type GpuReading = {
  gpu: string; uuid: string; usedBytes: number | null; freeBytes: number | null;
  utilization: number | null; xid: number | null;
};
export type Binding = { uuid: string; targetId: string; engine: string; instanceId: string; model: string };
export type AllocationInput = {
  readings: GpuReading[];
  expected: string[]; // GPU UUIDs the inventory expects
  bindings: Binding[];
  unmanaged: { uuid: string; owner: string }[];
  targetUp: Record<string, number>; // by target_id
  kv: Record<string, number>; // by target_id (vLLM only)
  running: Record<string, number>; // by engine_instance_id
  waiting: Record<string, number>; // by engine_instance_id
};
export type ServiceView = Omit<Binding, "uuid"> & {
  up: number | null; kv: number | null; running: number | null; waiting: number | null;
};
export type GpuRow = {
  gpu: string | null; uuid: string; state: GpuState; owner: string | null; services: ServiceView[];
  usedBytes: number | null; totalBytes: number | null; utilization: number | null; xid: number | null;
};
export type Allocation = { rows: GpuRow[]; summary: Record<GpuState, number> & { total: number }; freeGpuBytes: number | null };

const val = (m: Record<string, number>, k: string): number | null => (k in m ? m[k] : null);

function classify(r: GpuReading | null, services: ServiceView[], owner: string | null): GpuState {
  if (r?.xid !== null && r?.xid !== undefined && r.xid > 0) return "suspect";
  if (!r || r.usedBytes === null) return "unknown";
  if (services.length) {
    if (services.some((s) => s.up === 1)) return "allocated";
    if (services.every((s) => s.up === 0)) return "down";
    return "unobserved";
  }
  if (owner) return "unmanaged";
  return r.usedBytes > UNEXPLAINED_BYTES ? "unexplained" : "free";
}

export function allocationMap(input: AllocationInput): Allocation {
  const servicesOf = (uuid: string): ServiceView[] => input.bindings
    .filter((b) => b.uuid === uuid)
    .map((b) => ({ targetId: b.targetId, engine: b.engine, instanceId: b.instanceId, model: b.model,
      up: val(input.targetUp, b.targetId), kv: val(input.kv, b.targetId),
      running: val(input.running, b.instanceId), waiting: val(input.waiting, b.instanceId) }));
  const ownerOf = (uuid: string) => input.unmanaged.find((u) => u.uuid === uuid)?.owner ?? null;
  const row = (r: GpuReading | null, uuid: string): GpuRow => {
    const services = servicesOf(uuid);
    const owner = ownerOf(uuid);
    const total = r && r.usedBytes !== null && r.freeBytes !== null ? r.usedBytes + r.freeBytes : null;
    return { gpu: r?.gpu ?? null, uuid, state: classify(r, services, owner), owner, services,
      usedBytes: r?.usedBytes ?? null, totalBytes: total, utilization: r?.utilization ?? null, xid: r?.xid ?? null };
  };

  const seen = new Set(input.readings.map((r) => r.uuid));
  const rows = [
    ...[...input.readings].sort((a, b) => Number(a.gpu) - Number(b.gpu)).map((r) => row(r, r.uuid)),
    ...input.expected.filter((u) => !seen.has(u)).sort().map((u) => row(null, u)),
  ];
  const summary = Object.fromEntries(GPU_STATES.map((s) => [s, rows.filter((r) => r.state === s).length])) as Record<GpuState, number>;
  const free = rows.filter((r) => r.state === "free" && r.totalBytes !== null);
  return { rows, summary: { ...summary, total: rows.length },
    freeGpuBytes: free.length ? free.reduce((a, r) => a + (r.totalBytes ?? 0) - (r.usedBytes ?? 0), 0) : null };
}

type Series = { labels: Record<string, string>; value: number };
type Result = { state: "ok"; series: Series[] } | { state: string };
const ok = (r: Result | undefined): Series[] => (r && r.state === "ok" && "series" in r ? r.series : []);
const by = (r: Result | undefined, label: string): Record<string, number> =>
  Object.fromEntries(ok(r).filter((s) => s.labels[label]).map((s) => [s.labels[label], s.value]));

/** Snapshot results (query ids from queries.ts) → allocation input. Missing results stay missing. */
export function allocationInput(results: Record<string, Result | undefined>): AllocationInput {
  const used = ok(results.gpuMemoryUsedBytes);
  const free = by(results.gpuMemoryFreeBytes, "gpu");
  const util = by(results.gpuUtilization, "gpu");
  const xid = by(results.gpuXidWindow, "gpu");
  return {
    readings: used.map((s) => ({ gpu: s.labels.gpu, uuid: s.labels.gpu_uuid, usedBytes: s.value,
      freeBytes: val(free, s.labels.gpu), utilization: val(util, s.labels.gpu), xid: val(xid, s.labels.gpu) })),
    expected: ok(results.gpuExpectedUuids).map((s) => s.labels.gpu_uuid).filter(Boolean),
    bindings: ok(results.gpuAllocation).map((s) => ({ uuid: s.labels.gpu_uuid, targetId: s.labels.target_id,
      engine: s.labels.engine ?? "", instanceId: s.labels.engine_instance_id ?? "", model: s.labels.model_alias ?? "" })),
    unmanaged: ok(results.gpuUnmanaged).map((s) => ({ uuid: s.labels.gpu_uuid, owner: s.labels.owner })),
    targetUp: by(results.targetUpById, "target_id"),
    kv: by(results.kvByTarget, "target_id"),
    running: by(results.inFlightByInstance, "engine_instance_id"),
    waiting: by(results.waitingByInstance, "engine_instance_id"),
  };
}
