"""Write JSON Schemas for every exported contract:  python -m studio_core.export_schemas contracts/schema"""
import json
import sys
from pathlib import Path

from .contracts import CONTRACTS_VERSION, EXPORTED


def main(out: str) -> None:
    d = Path(out)
    d.mkdir(parents=True, exist_ok=True)
    names = []
    for model in EXPORTED:
        schema = model.model_json_schema()
        schema["$id"] = f"https://montage.studio/contracts/{CONTRACTS_VERSION}/{model.__name__}.schema.json"
        (d / f"{model.__name__}.schema.json").write_text(json.dumps(schema, indent=2) + "\n")
        names.append(model.__name__)
    (d / "index.json").write_text(json.dumps({"version": CONTRACTS_VERSION, "schemas": names}, indent=2) + "\n")
    print(f"wrote {len(names)} schemas to {d}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "contracts/schema")
