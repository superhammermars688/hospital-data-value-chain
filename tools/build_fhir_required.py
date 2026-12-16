"""Build resources/fhir-r4/required_elements.json from the official FHIR R4 definitions.

The JSON Schema of FHIR R4 checks structure, data types and required code values,
but it does not list required primitive elements (for example Observation.status).
This script reads the StructureDefinitions of FHIR R4 (4.0.1) and writes, for each
resource type the model exports, every element path with a minimum cardinality of 1.

Usage:
    python tools/build_fhir_required.py path/to/definitions.json.zip

The zip is published by HL7 at https://hl7.org/fhir/R4/definitions.json.zip (CC0).
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

RESOURCES = ["Patient", "Encounter", "Condition", "Procedure", "ServiceRequest", "Observation",
             "MedicationDispense", "ChargeItem", "Claim", "ClaimResponse", "Coverage", "Organization",
             "OperationOutcome"]

OUT = Path(__file__).resolve().parents[1] / "resources" / "fhir-r4" / "required_elements.json"


def main(zip_path: str) -> None:
    with zipfile.ZipFile(zip_path) as z:
        bundle = json.loads(z.read("profiles-resources.json"))
    out: dict[str, list[dict]] = {}
    for entry in bundle["entry"]:
        sd = entry["resource"]
        if sd.get("resourceType") != "StructureDefinition" or sd["id"] not in RESOURCES:
            continue
        assert sd.get("fhirVersion") == "4.0.1", sd.get("fhirVersion")
        rows = []
        for el in sd["snapshot"]["element"]:
            path = el["path"]
            if "." not in path or el.get("min", 0) < 1:
                continue
            rows.append({"path": path, "min": el["min"], "max": el.get("max")})
        out[sd["id"]] = rows
    missing = sorted(set(RESOURCES) - set(out))
    assert not missing, missing
    OUT.write_text(json.dumps({"fhirVersion": "4.0.1",
                               "source": "https://hl7.org/fhir/R4/definitions.json.zip (profiles-resources.json)",
                               "elements": dict(sorted(out.items()))}, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({sum(len(v) for v in out.values())} required elements)")


if __name__ == "__main__":
    main(sys.argv[1])
