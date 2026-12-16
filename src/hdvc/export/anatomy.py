"""Message anatomy for the website (L7): how each kind of message is built, never what one says.

The website shows groups, not people (D-059), so it shows no real message. For each kind of
message on the journey of a stay, a fixed sample of the messages the engine stored (every
n-th by message id) is parsed. The export keeps the structure: the segments in order, how
often each is present and repeated, the fields that are filled and how often, and their
names and data types in HL7 v2.5.1 (taken from the tables of hl7apy). A value is kept only
when every message of the sample has the same one (the message type, the version, the
sending application, the word SYNTHETIC in the name field); every other value is left out.

The same is done for the FHIR R4 resource that describes the same event in the Bulk Data
export, and the link between the two is checked on the sample: the share of the sampled
messages whose key (the visit number, the order number, the charge code) is found in that
resource. The link rules are those of the FHIR export (integration/fhir.py).
"""

from __future__ import annotations

import gzip
import json
import re
from collections import Counter, defaultdict
from functools import cache

import pandas as pd

from ..io import RunPaths

SAMPLE = 400
VERSION = "2.5.1"

# Messages in the order they occur on an emergency stay: (type, sending system, what it says).
STORY = [("ADT^A04", "pas", "Emergency registration"), ("ADT^A01", "pas", "Admission"),
         ("OML^O21", "cpoe", "Laboratory order"), ("ORU^R01", "lis", "Laboratory result"),
         ("OMG^O19", "cpoe", "Imaging order"), ("ORU^R01", "ris", "Imaging report"),
         ("RDS^O13", "pharmacy", "Drug dispensed"), ("DFT^P03", "theatre", "Theatre charge"),
         ("MDM^T02", "epr", "Discharge letter"), ("ADT^A03", "pas", "Discharge"),
         ("FHIR Claim", "coding", "Claim to the insurer")]

# The FHIR resource for the same event, how it names the message's key, and the key's place in the message.
LINKS = {
    "ADT": ("Encounter", "select id from {f}", "PV1-19, the visit number, is the id of the Encounter"),
    "OML": ("ServiceRequest", "select id from {f}", "ORC-2, the placer order number, is the id of the ServiceRequest"),
    "OMG": ("ServiceRequest", "select id from {f}", "ORC-2, the placer order number, is the id of the ServiceRequest"),
    "ORU": ("Observation", "select replace(basedOn[1].reference, 'ServiceRequest/', '') from {f}",
            "OBR-2, the placer order number, is the ServiceRequest the Observation is based on"),
    "RDS": ("MedicationDispense", "select id from {f}", "ORC-2 is the id of the MedicationDispense"),
    "DFT": ("ChargeItem", "select replace(context.reference, 'Encounter/', '') || '|' || code.coding[1].code from {f}",
            "The visit number in PV1-19 and the charge code in FT1-7 identify the ChargeItem"),
    "FHIR Claim": ("ClaimResponse", "select replace(request.reference, 'Claim/', '') from {f}",
                   "The ClaimResponse names the Claim it answers in its request element"),
}


@cache
def field_name(segment: str, n: int) -> tuple[str | None, str | None]:
    """Name and data type of a field in HL7 v2.5.1, from hl7apy's tables."""
    from hl7apy.core import Field

    try:
        f = Field(f"{segment}_{n}", version=VERSION)
    except Exception:  # not in the standard's tables
        return None, None
    name = f.long_name.replace("_", " ").capitalize()
    name = re.sub(r"^Set id \w+$", "Set ID", name)
    name = re.sub(r"\bid\b", "ID", name).replace(" s ", "'s ").replace("date time", "date/time")
    return name, f.datatype


def _segments(payload: str) -> list[str]:
    return [s for s in re.split(r"[\r\n]+", payload) if s]


def _fields(segment: str) -> list[str]:
    parts = segment.split("|")
    return ["|", *parts[1:]] if parts[0] == "MSH" else parts[1:]


def _first(payload: str, segment: str, n: int) -> str | None:
    for s in _segments(payload):
        if s[:3] == segment:
            f = _fields(s)
            return f[n - 1].split("^")[0] if len(f) >= n and f[n - 1] else None
    return None


def _key(family: str, payload: str) -> str | None:
    """The message's key in the FHIR resource for the same event (see LINKS)."""
    if family == "ADT":
        return _first(payload, "PV1", 19)
    if family in ("OML", "OMG", "RDS"):
        return _first(payload, "ORC", 2)
    if family == "ORU":
        return _first(payload, "OBR", 2)
    if family == "DFT":
        v, code = _first(payload, "PV1", 19), _first(payload, "FT1", 7)
        return f"{v}|{code}" if v and code else None
    if family == "FHIR Claim":
        return json.loads(payload).get("id")
    return None


def hl7_structure(payloads: list[str]) -> list[dict]:
    """Segments and fields of a sample of HL7 v2 messages of one type."""
    order: list[str] = []
    present: Counter = Counter()
    repeats: dict[str, list[int]] = defaultdict(list)
    filled: Counter = Counter()
    values: dict[tuple[str, int], set] = defaultdict(set)
    for p in payloads:
        seen = Counter()
        here: set[tuple[str, int]] = set()
        for s in _segments(p):
            sid = s[:3]
            seen[sid] += 1
            if sid not in order:
                order.append(sid)
            for i, v in enumerate(_fields(s), start=1):
                if v:
                    here.add((sid, i))
                    if len(values[(sid, i)]) < 2:
                        values[(sid, i)].add(v)
        for sid, c in seen.items():
            present[sid] += 1
            repeats[sid].append(c)
        filled.update(here)
    n = len(payloads)
    out = []
    for sid in order:
        fields = []
        for (s, i), c in sorted(filled.items(), key=lambda x: x[0][1]):
            if s != sid:
                continue
            name, dtype = field_name(sid, i)
            constant = len(values[(s, i)]) == 1 and c == present[sid] and repeats_all_one(repeats[sid])
            fields.append({"n": i, "name": name, "type": dtype, "filled": c / present[sid],
                           "value": next(iter(values[(s, i)])) if constant else None})
        out.append({"segment": sid, "present": present[sid] / n,
                    "repeats_median": float(pd.Series(repeats[sid]).median()), "fields": fields})
    return out


def repeats_all_one(counts: list[int]) -> bool:
    return all(c == 1 for c in counts)


def json_structure(docs: list[dict]) -> list[dict]:
    """Element paths of a sample of FHIR resources (array positions dropped), with the share of
    resources that have each and its value when every resource has the same one."""
    order: list[str] = []
    filled: Counter = Counter()
    values: dict[str, set] = defaultdict(set)

    def walk(o, path, here):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{path}.{k}" if path else k, here)
        elif isinstance(o, list):
            for v in o:
                walk(v, path, here)
        else:
            if path not in order:
                order.append(path)
            here.add(path)
            if len(values[path]) < 2:
                values[path].add(json.dumps(o))

    for d in docs:
        here: set[str] = set()
        walk(d, "", here)
        filled.update(here)
    n = len(docs)
    return [{"path": p, "filled": filled[p] / n,
             "value": json.loads(next(iter(values[p]))) if len(values[p]) == 1 and filled[p] == n else None}
            for p in order]


def _sample_ids(con, files: list[str], mtype: str, source: str) -> tuple[int, list[str]]:
    ids = [r[0] for r in con.execute("""select message_id from read_parquet(?)
                                        where message_type = ? and source = ? order by message_id""",
                                     [files, mtype, source]).fetchall()]
    step = max(1, len(ids) // SAMPLE)
    return len(ids), ids[::step][:SAMPLE]


def export_anatomy(paths: RunPaths, con) -> list[dict]:
    files = sorted(str(p) for p in (paths.integration / "messages").glob("IF-*.parquet")
                   if not p.name.startswith("._"))
    fhir = paths.integration / "fhir"
    keysets: dict[str, set] = {}
    out = []
    for mtype, source, what in STORY:
        total, ids = _sample_ids(con, files, mtype, source)
        rows = con.execute("""select channel, payload from read_parquet(?)
                              where message_id in (select unnest(?)) order by message_id""", [files, ids]).fetchall()
        payloads = [r[1] for r in rows]
        family = mtype if mtype.startswith("FHIR") else mtype.split("^")[0]
        item = {"type": mtype, "from": source, "what": what, "channel": rows[0][0], "messages": total,
                "sample": len(payloads)}
        if mtype.startswith("FHIR"):
            item["format"] = "FHIR R4 JSON"
            item["elements"] = json_structure([json.loads(p) for p in payloads])
        else:
            item["format"] = f"HL7 v{VERSION}"
            item["segments"] = hl7_structure(payloads)
        link = LINKS.get(family)
        if link:
            rtype, query, how = link
            path = fhir / f"{rtype}.ndjson.gz"
            if rtype not in keysets:
                src = f"read_json('{path}', format = 'newline_delimited')"
                keysets[rtype] = {r[0] for r in con.execute(query.format(f=src)).fetchall() if r[0]}
            keys = [_key(family, p) for p in payloads]
            found = sum(1 for x in keys if x and x in keysets[rtype])
            if found:
                with gzip.open(path, "rt", encoding="utf-8") as h:
                    docs = [json.loads(line) for _, line in zip(range(SAMPLE), h, strict=False)]
                item["fhir"] = {"resource": rtype, "how": how, "linked": found / len(payloads),
                                "elements": json_structure(docs)}
            else:
                item["fhir"] = None
        else:
            item["fhir"] = None
        out.append(item)
    return out
