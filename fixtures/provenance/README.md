# Fixture provenance

| Fixture | Kind | Origin | Represents |
|---|---|---|---|
| `src/inferenceops/fixtures/simulator.py` (runtime) | synthetic | Written for this repo, family names/types from llama-server docs [R01] (master, unpinned) | Shape of llama-server `/metrics`; values are artificial |
| `fixtures/synthetic/incompatible_type.prom` | synthetic | Hand-written negative case | A counter exposed with a divergent `# TYPE` |

No sanitized or observed fixture exists yet. `fixtures/sanitized/` stays empty until LIVE-01
produces an authorized, sanitized snapshot with its build commit recorded here.
