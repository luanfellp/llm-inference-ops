"""Deterministic synthetic NVIDIA dcgm-exporter metrics (GPU-01). Stdlib only.

Two exposition shapes are supported because dcgm-exporter 4.9.0 renamed every default family and
moved to SI units (bytes, ratio, joules, hertz, seconds) compared with 4.8.4 (MiB, %, mJ, MHz,
ns). Names, types and units below were copied from upstream `etc/default-counters.csv` at the
`4.8.4` and `4.9.0` tags; families commented out upstream are marked ``opt_in``.

State advances ONLY through `advance(dt)`; `render()` never mutates state, so the simulated load
does not depend on scrape frequency. All values are SYNTHETIC: UUIDs, model name, host and driver
are placeholders and carry no information about any real machine or GPU model.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

VERSIONS = ("4.8.4", "4.9.0")

SCENARIOS = (
    "healthy",
    "idle",
    "vram_pressure",
    "thermal_throttle",
    "power_throttle",
    "xid_error",
    "row_remap_failure",
    "gpu_missing",
    "scrape_failure",
    "driver_reload",
)

MIB = 1024 * 1024


@dataclass(frozen=True)
class DcgmFamily:
    """One logical DCGM signal and its upstream name/unit in each supported exporter version."""

    metric_id: str
    names: dict[str, str]          # version -> upstream metric name
    type: str                      # counter | gauge (identical in both versions)
    units: dict[str, str]          # version -> upstream unit
    to_si: dict[str, float]        # version -> factor that converts the upstream value to SI
    si_unit: str
    required: bool
    opt_in: bool                   # commented out in upstream default-counters.csv
    description: str


def _fam(metric_id: str, old: str, new: str, kind: str, old_unit: str, new_unit: str,
         old_factor: float, si_unit: str, required: bool, opt_in: bool, desc: str) -> DcgmFamily:
    return DcgmFamily(metric_id, {"4.8.4": old, "4.9.0": new}, kind,
                      {"4.8.4": old_unit, "4.9.0": new_unit}, {"4.8.4": old_factor, "4.9.0": 1.0},
                      si_unit, required, opt_in, desc)


FAMILIES: tuple[DcgmFamily, ...] = (
    _fam("memory_used", "DCGM_FI_DEV_FB_USED", "DCGM_FI_DEV_FB_USED_BYTES", "gauge",
         "MiB", "byte", MIB, "byte", True, False, "Framebuffer memory used."),
    _fam("memory_free", "DCGM_FI_DEV_FB_FREE", "DCGM_FI_DEV_FB_FREE_BYTES", "gauge",
         "MiB", "byte", MIB, "byte", True, False, "Framebuffer memory free."),
    _fam("memory_reserved", "DCGM_FI_DEV_FB_RESERVED", "DCGM_FI_DEV_FB_RESERVED_BYTES", "gauge",
         "MiB", "byte", MIB, "byte", False, False, "Framebuffer memory reserved by the driver."),
    _fam("gpu_utilization", "DCGM_FI_DEV_GPU_UTIL", "DCGM_FI_DEV_GPU_UTIL_RATIO", "gauge",
         "percent", "ratio", 0.01, "ratio", True, False,
         "GPU utilization; sample period varies by product."),
    _fam("memory_copy_utilization", "DCGM_FI_DEV_MEM_COPY_UTIL", "DCGM_FI_DEV_MEMORY_UTIL_RATIO",
         "gauge", "percent", "ratio", 0.01, "ratio", False, False, "Memory utilization."),
    _fam("gpu_temperature", "DCGM_FI_DEV_GPU_TEMP", "DCGM_FI_DEV_GPU_TEMP_CELSIUS", "gauge",
         "celsius", "celsius", 1.0, "celsius", True, False, "GPU temperature."),
    _fam("memory_temperature", "DCGM_FI_DEV_MEMORY_TEMP", "DCGM_FI_DEV_MEMORY_TEMP_CELSIUS",
         "gauge", "celsius", "celsius", 1.0, "celsius", False, False, "Memory temperature."),
    _fam("power", "DCGM_FI_DEV_POWER_USAGE", "DCGM_FI_DEV_BOARD_POWER_WATTS", "gauge",
         "watt", "watt", 1.0, "watt", True, False, "Board power draw."),
    _fam("energy", "DCGM_FI_DEV_TOTAL_ENERGY_CONSUMPTION", "DCGM_FI_DEV_GPU_ENERGY_JOULES_TOTAL",
         "counter", "millijoule", "joule", 0.001, "joule", True, False,
         "Energy consumed since the driver was last reloaded (resets on driver reload)."),
    _fam("sm_clock", "DCGM_FI_DEV_SM_CLOCK", "DCGM_FI_DEV_SM_CLOCK_HERTZ", "gauge",
         "megahertz", "hertz", 1e6, "hertz", False, False, "SM clock frequency."),
    _fam("memory_clock", "DCGM_FI_DEV_MEM_CLOCK", "DCGM_FI_DEV_MEMORY_CLOCK_HERTZ", "gauge",
         "megahertz", "hertz", 1e6, "hertz", False, False, "Memory clock frequency."),
    _fam("xid_last", "DCGM_FI_DEV_XID_ERRORS", "DCGM_FI_DEV_XID_ERROR", "gauge",
         "xid_code", "xid_code", 1.0, "xid_code", True, False,
         "Value (code) of the last XID error encountered; 0 when none was seen."),
    _fam("pcie_replay", "DCGM_FI_DEV_PCIE_REPLAY_COUNTER", "DCGM_FI_DEV_PCIE_REPLAY_TOTAL",
         "counter", "retry", "retry", 1.0, "retry", False, False, "PCIe retries."),
    _fam("row_remap_uncorrectable", "DCGM_FI_DEV_UNCORRECTABLE_REMAPPED_ROWS",
         "DCGM_FI_DEV_ROW_REMAP_UNCORRECTABLE_TOTAL", "counter", "row", "row", 1.0, "row",
         False, False, "Rows remapped due to uncorrectable memory errors."),
    _fam("row_remap_correctable", "DCGM_FI_DEV_CORRECTABLE_REMAPPED_ROWS",
         "DCGM_FI_DEV_ROW_REMAP_CORRECTABLE_TOTAL", "counter", "row", "row", 1.0, "row",
         False, False, "Rows remapped due to correctable memory errors."),
    _fam("row_remap_failed", "DCGM_FI_DEV_ROW_REMAP_FAILURE", "DCGM_FI_DEV_ROW_REMAP_FAILED",
         "gauge", "boolean", "boolean", 1.0, "boolean", False, False,
         "1 when row remapping has failed (GPU needs service)."),
    _fam("graphics_engine_active", "DCGM_FI_PROF_GR_ENGINE_ACTIVE",
         "DCGM_FI_PROF_GR_ENGINE_UTIL_RATIO", "gauge", "ratio", "ratio", 1.0, "ratio",
         False, False, "Ratio of time the graphics engine is active (DCP profiling)."),
    _fam("tensor_active", "DCGM_FI_PROF_PIPE_TENSOR_ACTIVE", "DCGM_FI_PROF_TENSOR_UTIL_RATIO",
         "gauge", "ratio", "ratio", 1.0, "ratio", False, False,
         "Ratio of cycles the tensor (HMMA) pipe is active (DCP profiling)."),
    _fam("dram_active", "DCGM_FI_PROF_DRAM_ACTIVE", "DCGM_FI_PROF_DRAM_UTIL_RATIO", "gauge",
         "ratio", "ratio", 1.0, "ratio", False, False,
         "Ratio of cycles the device memory interface is active (DCP profiling)."),
    _fam("sm_active", "DCGM_FI_PROF_SM_ACTIVE", "DCGM_FI_PROF_SM_UTIL_RATIO", "gauge",
         "ratio", "ratio", 1.0, "ratio", False, True,
         "Ratio of cycles an SM has at least one warp assigned (DCP profiling, opt-in)."),
    _fam("power_throttle", "DCGM_FI_DEV_POWER_VIOLATION",
         "DCGM_FI_DEV_GPU_POWER_THROTTLE_SECONDS_TOTAL", "counter", "nanosecond", "second",
         1e-9, "second", False, True, "Time throttled by power policy (opt-in)."),
    _fam("thermal_throttle", "DCGM_FI_DEV_THERMAL_VIOLATION",
         "DCGM_FI_DEV_GPU_THERMAL_THROTTLE_SECONDS_TOTAL", "counter", "nanosecond", "second",
         1e-9, "second", False, True, "Time throttled by thermal policy (opt-in)."),
    _fam("xid_errors", "DCGM_EXP_XID_ERRORS_TOTAL", "DCGM_EXP_XID_ERRORS_TOTAL", "counter",
         "error", "error", 1.0, "error", False, True,
         "XID errors counted by the exporter, label `xid` carries the code (opt-in)."),
    _fam("ecc_dbe_volatile", "DCGM_FI_DEV_ECC_DBE_VOL_TOTAL", "DCGM_FI_DEV_ECC_DBE_VOL_TOTAL",
         "counter", "error", "error", 1.0, "error", False, True,
         "Volatile double-bit ECC errors (opt-in)."),
)

DRIVER_LABEL = {"4.8.4": "DCGM_FI_DRIVER_VERSION", "4.9.0": "DCGM_FI_SYSTEM_DRIVER_VERSION"}
DEFAULT_GPU_UUIDS = (
    "GPU-00000000-0000-4000-8000-000000000001",
    "GPU-00000000-0000-4000-8000-000000000002",
)
SYNTHETIC_CAPACITY_MIB = 81920.0   # placeholder capacity, not tied to any GPU model
SYNTHETIC_POWER_CAP_W = 400.0
FAKE_XID = 79                      # documented XID code ("GPU has fallen off the bus") as example


@dataclass
class _Gpu:
    uuid: str
    index: int
    energy_j: float = 0.0
    pcie_replay: float = 0.0
    remap_uncorrectable: float = 0.0
    remap_correctable: float = 0.0
    power_throttle_s: float = 0.0
    thermal_throttle_s: float = 0.0
    ecc_dbe: float = 0.0
    xid_last: int = 0
    xid_counts: dict[int, float] = field(default_factory=dict)
    remap_failed: int = 0
    # instantaneous (SI) values, updated by advance()
    util: float = 0.0
    used_mib: float = 0.0
    temp: float = 30.0
    mem_temp: float = 35.0
    power: float = 60.0
    sm_mhz: float = 1500.0
    mem_mhz: float = 2600.0
    tensor: float = 0.0
    dram: float = 0.0
    sm_active: float = 0.0


class DcgmSimulator:
    """One simulated dcgm-exporter endpoint exposing several GPUs of one host."""

    def __init__(self, version: str = "4.9.0", gpu_uuids: Sequence[str] = DEFAULT_GPU_UUIDS,
                 *, opt_in: bool = True, uuid_label: str = "UUID", phase: float = 0.0) -> None:
        if version not in VERSIONS:
            raise ValueError(f"unknown dcgm-exporter version {version!r}; "
                             f"choose from {', '.join(VERSIONS)}")
        if not gpu_uuids or len(set(gpu_uuids)) != len(gpu_uuids):
            raise ValueError("gpu_uuids must be a non-empty list of unique UUIDs")
        if uuid_label not in ("UUID", "uuid"):
            raise ValueError("uuid_label must be 'UUID' or 'uuid' (upstream is configurable)")
        self.version = version
        self.opt_in = opt_in
        self.uuid_label = uuid_label
        self.phase = phase
        self.sim_time = 0.0
        self.scenario = "healthy"
        self.gpus = [_Gpu(uuid=u, index=i) for i, u in enumerate(gpu_uuids)]
        self._apply_instant()

    # ------------------------------------------------------------------ control
    def set_scenario(self, name: str) -> None:
        if name not in SCENARIOS:
            raise ValueError(f"unknown scenario {name!r}; choose from {', '.join(SCENARIOS)}")
        if name == "driver_reload":
            # Driver reload zeroes DCGM counters (energy, remaps, throttle); serving continues.
            self.gpus = [_Gpu(uuid=g.uuid, index=g.index) for g in self.gpus]
            self.scenario = "healthy"
            self._apply_instant()
            return
        if name == "xid_error" and self.scenario != "xid_error":
            g = self.gpus[0]
            g.xid_last = FAKE_XID
            g.xid_counts[FAKE_XID] = g.xid_counts.get(FAKE_XID, 0.0) + 1
        if name == "row_remap_failure" and self.scenario != "row_remap_failure":
            g = self.gpus[0]
            g.remap_failed = 1
            g.remap_uncorrectable += 1
        self.scenario = name
        self._apply_instant()

    @property
    def scrape_should_fail(self) -> bool:
        return self.scenario == "scrape_failure"

    # ------------------------------------------------------------------ dynamics
    def _apply_instant(self) -> None:
        s = self.scenario
        for g in self.gpus:
            wave = 1.0 + 0.1 * math.sin((self.sim_time + self.phase + 13.0 * g.index) / 30.0)
            if s == "idle":
                util, used, temp, power = 0.0, 0.02, 32.0, 70.0
            elif s == "vram_pressure":
                util, used, temp, power = 0.85, 0.97, 66.0, 330.0
            elif s == "thermal_throttle":
                util, used, temp, power = 0.9, 0.7, 93.0, 300.0
            elif s == "power_throttle":
                util, used, temp, power = 0.95, 0.7, 75.0, SYNTHETIC_POWER_CAP_W
            else:
                util, used, temp, power = 0.6, 0.55, 60.0, 260.0
            g.util = min(util * wave, 1.0)
            g.used_mib = round(SYNTHETIC_CAPACITY_MIB * used)
            g.temp = round(temp * (1.0 if s in ("thermal_throttle",) else wave))
            g.mem_temp = g.temp + 6
            g.power = round(power if s == "power_throttle" else power * wave, 3)
            g.sm_mhz = 1100.0 if s == "thermal_throttle" else (345.0 if s == "idle" else 1755.0)
            g.mem_mhz = 2619.0
            g.tensor = round(g.util * 0.45, 4)
            g.dram = round(g.util * 0.55, 4)
            g.sm_active = round(min(g.util * 1.05, 1.0), 4)

    def advance(self, dt: float) -> None:
        if dt <= 0:
            return
        s = self.scenario
        self._apply_instant()
        for g in self.gpus:
            g.energy_j += g.power * dt
            if s == "thermal_throttle":
                g.thermal_throttle_s += 0.4 * dt
            if s == "power_throttle":
                g.power_throttle_s += 0.6 * dt
        self.sim_time += dt
        self._apply_instant()

    # ------------------------------------------------------------------ exposition
    def _upstream_value(self, fam: DcgmFamily, g: _Gpu) -> float | None:
        si = {
            "memory_used": g.used_mib * MIB,
            "memory_free": (SYNTHETIC_CAPACITY_MIB - g.used_mib - 512) * MIB,
            "memory_reserved": 512 * MIB,
            "gpu_utilization": g.util,
            "memory_copy_utilization": round(g.util * 0.5, 4),
            "gpu_temperature": g.temp,
            "memory_temperature": g.mem_temp,
            "power": g.power,
            "energy": g.energy_j,
            "sm_clock": g.sm_mhz * 1e6,
            "memory_clock": g.mem_mhz * 1e6,
            "xid_last": g.xid_last,
            "pcie_replay": g.pcie_replay,
            "row_remap_uncorrectable": g.remap_uncorrectable,
            "row_remap_correctable": g.remap_correctable,
            "row_remap_failed": g.remap_failed,
            "graphics_engine_active": g.util,
            "tensor_active": g.tensor,
            "dram_active": g.dram,
            "sm_active": g.sm_active,
            "power_throttle": g.power_throttle_s,
            "thermal_throttle": g.thermal_throttle_s,
            "ecc_dbe_volatile": g.ecc_dbe,
        }.get(fam.metric_id)
        if si is None:
            return None
        # Round to upstream-like precision so 4.8.4 values are not 59.999999 instead of 60.
        return round(si / fam.to_si[self.version], 6)

    def _labels(self, g: _Gpu) -> str:
        pairs = [("gpu", str(g.index)), (self.uuid_label, g.uuid),
                 ("pci_bus_id", f"00000000:{g.index + 1:02X}:00.0"),
                 ("device", f"nvidia{g.index}"), ("modelName", "SYNTHETIC-GPU"),
                 ("hostname", "synthetic-host"), (DRIVER_LABEL[self.version], "synthetic")]
        return ",".join(f'{k}="{v}"' for k, v in pairs)

    def render(self) -> str:
        """Prometheus text exposition shaped like dcgm-exporter `version` [R-DCGM]."""
        visible = self.gpus[:-1] if self.scenario == "gpu_missing" else self.gpus
        lines = [f"# SYNTHETIC FIXTURE - inferenceops demo, dcgm-exporter {self.version} shape"]
        for fam in FAMILIES:
            if fam.opt_in and not self.opt_in:
                continue
            name = fam.names[self.version]
            lines += [f"# HELP {name} {fam.description}", f"# TYPE {name} {fam.type}"]
            for g in visible:
                labels = self._labels(g)
                if fam.metric_id == "xid_errors":
                    for code, count in sorted(g.xid_counts.items()):
                        lines.append(f'{name}{{{labels},xid="{code}"}} {count:.17g}')
                    continue
                value = self._upstream_value(fam, g)
                if value is not None:
                    lines.append(f"{name}{{{labels}}} {value:.17g}")
        return "\n".join(lines) + "\n"
