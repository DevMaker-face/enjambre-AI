"""Exporta los esquemas JSON del protocolo MUR a protocols/schemas/.

Los esquemas se generan desde los modelos Pydantic reales (fuente única
de verdad) para interoperabilidad y documentación.
"""

from __future__ import annotations

import json
from pathlib import Path

from mur_transport.messages import PROTOCOL_VERSION, TYPE_SPECS, Envelope

OUT_DIR = Path(__file__).resolve().parents[1] / "protocols" / "schemas"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "envelope.schema.json").write_text(
        json.dumps(Envelope.model_json_schema(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    manifest = {"protocol_version": PROTOCOL_VERSION, "payloads": {}}
    for msg_type, spec in TYPE_SPECS.items():
        file_name = f"payload_{msg_type.name.lower()}.schema.json"
        schema = spec.model_json_schema()
        (OUT_DIR / file_name).write_text(
            json.dumps(schema, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        manifest["payloads"][str(msg_type)] = file_name
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"esquemas exportados en {OUT_DIR} ({len(TYPE_SPECS)} payloads + envelope)")


if __name__ == "__main__":
    main()