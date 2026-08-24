"""Export the open demand schema as JSON Schema (S1.1, spec section 6).

    python scripts/export_schema.py

The strategic deliverable: a platform is one product, a schema other governments adopt is
infrastructure. This file is what they read - it must stand alone without our code.
"""

from __future__ import annotations

import json
from pathlib import Path

from groundtruth.contracts import (
    SCHEMA_VERSION,
    DemandCluster,
    DemandRecord,
    DeliveryEvidence,
    Recommendation,
    SanctionedWork,
)

OUT = Path(__file__).resolve().parent.parent / "schema"

MODELS = {
    "demand_record": DemandRecord,
    "demand_cluster": DemandCluster,
    "sanctioned_work": SanctionedWork,
    "delivery_evidence": DeliveryEvidence,
    "recommendation": Recommendation,
}


def main() -> int:
    OUT.mkdir(exist_ok=True)
    for name, model in MODELS.items():
        schema = model.model_json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = f"https://groundtruth.dev/schema/{SCHEMA_VERSION}/{name}.schema.json"
        path = OUT / f"{name}.schema.json"
        path.write_text(json.dumps(schema, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  wrote {path.relative_to(OUT.parent)}  ({len(schema['properties'])} properties)")
    print(f"\n  schema version {SCHEMA_VERSION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
