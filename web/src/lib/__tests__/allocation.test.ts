import { describe, expect, it } from "vitest";
import { allocationInput, allocationMap, UNEXPLAINED_BYTES, type AllocationInput } from "@/lib/allocation";

const GiB = 2 ** 30;
const base = (over: Partial<AllocationInput> = {}): AllocationInput => ({
  readings: [], expected: [], bindings: [], unmanaged: [], targetUp: {}, kv: {}, running: {}, waiting: {}, ...over,
});
const reading = (gpu: string, used: number | null, extra: Partial<AllocationInput["readings"][number]> = {}) =>
  ({ gpu, uuid: `GPU-${gpu}`, usedBytes: used, freeBytes: used === null ? null : 10 * GiB, utilization: 0, xid: 0, ...extra });
const binding = (gpu: string, targetId: string, instanceId = `${targetId}-i`) =>
  ({ uuid: `GPU-${gpu}`, targetId, engine: "vllm", instanceId, model: `m-${targetId}` });

describe("allocationMap", () => {
  it("uses the same 1 GiB threshold as the GpuMemoryWithoutBinding alert", () => {
    expect(UNEXPLAINED_BYTES).toBe(1073741824);
  });

  it("classifies free, unexplained and residue-only GPUs", () => {
    const m = allocationMap(base({ readings: [reading("0", 0), reading("1", 40 * GiB), reading("2", 0.5 * GiB)] }));
    expect(m.rows.map((r) => [r.gpu, r.state])).toEqual([["0", "free"], ["1", "unexplained"], ["2", "free"]]);
  });

  it("a bound GPU follows its services: up, down or not observed", () => {
    const m = allocationMap(base({
      readings: [reading("0", 50 * GiB), reading("1", 50 * GiB), reading("2", 50 * GiB)],
      bindings: [binding("0", "a"), binding("1", "b"), binding("2", "c")],
      targetUp: { a: 1, b: 0 },
      kv: { a: 0.25 }, running: { "a-i": 2 }, waiting: { "a-i": 0 },
    }));
    expect(m.rows.map((r) => r.state)).toEqual(["allocated", "down", "unobserved"]);
    expect(m.rows[0].services[0]).toMatchObject({ targetId: "a", up: 1, kv: 0.25, running: 2, waiting: 0 });
    expect(m.rows[2].services[0]).toMatchObject({ up: null, kv: null, running: null, waiting: null });
  });

  it("a tensor-parallel service appears on every GPU it is bound to", () => {
    const m = allocationMap(base({ readings: [reading("4", 130 * GiB), reading("5", 130 * GiB)],
      bindings: [binding("4", "tp"), binding("5", "tp")], targetUp: { tp: 1 } }));
    expect(m.rows.every((r) => r.state === "allocated" && r.services[0].targetId === "tp")).toBe(true);
  });

  it("declared unmanaged usage explains memory without metrics", () => {
    const m = allocationMap(base({ readings: [reading("0", 30 * GiB)], unmanaged: [{ uuid: "GPU-0", owner: "legacy-llama" }] }));
    expect(m.rows[0]).toMatchObject({ state: "unmanaged", owner: "legacy-llama" });
  });

  it("Xid errors win over everything else", () => {
    const m = allocationMap(base({ readings: [reading("4", 130 * GiB, { xid: 2 })], bindings: [binding("4", "tp")], targetUp: { tp: 1 } }));
    expect(m.rows[0].state).toBe("suspect");
    expect(m.rows[0].services).toHaveLength(1);
  });

  it("never calls a GPU free without a memory reading, and lists expected GPUs that report nothing", () => {
    const m = allocationMap(base({ readings: [reading("3", null)], expected: ["GPU-3", "GPU-9"] }));
    expect(m.rows.map((r) => [r.gpu, r.uuid, r.state])).toEqual([["3", "GPU-3", "unknown"], [null, "GPU-9", "unknown"]]);
  });

  it("summarizes by state and free memory only from readings", () => {
    const m = allocationMap(base({ readings: [reading("0", 0, { freeBytes: 140 * GiB }), reading("1", 40 * GiB, { freeBytes: 100 * GiB })] }));
    expect(m.summary).toMatchObject({ free: 1, unexplained: 1, allocated: 0, total: 2 });
    expect(m.freeGpuBytes).toBe(140 * GiB);
  });
});

describe("allocationInput", () => {
  const s = (labels: Record<string, string>, value: number) => ({ labels, value });
  it("maps snapshot results and keeps failed queries absent instead of zero", () => {
    const input = allocationInput({
      gpuMemoryUsedBytes: { state: "ok", series: [s({ gpu: "7", gpu_uuid: "GPU-7" }, 5)] },
      gpuMemoryFreeBytes: { state: "error" },
      gpuXidWindow: { state: "ok", series: [s({ gpu: "7", gpu_uuid: "GPU-7" }, 0)] },
      gpuAllocation: { state: "ok", series: [s({ gpu_uuid: "GPU-7", target_id: "t", engine: "vllm", engine_instance_id: "i", model_alias: "m" }, 1)] },
      targetUpById: { state: "ok", series: [s({ target_id: "t" }, 1)] },
    });
    expect(input.readings).toEqual([{ gpu: "7", uuid: "GPU-7", usedBytes: 5, freeBytes: null, utilization: null, xid: 0 }]);
    expect(input.bindings).toEqual([{ uuid: "GPU-7", targetId: "t", engine: "vllm", instanceId: "i", model: "m" }]);
    expect(input.targetUp).toEqual({ t: 1 });
    expect(input.kv).toEqual({});
  });
});
