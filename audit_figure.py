#!/usr/bin/env python3
"""Audit a mechanism SVG against its model for completeness and self-consistency."""

from __future__ import annotations

import argparse
import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def ids_by_attr(root: ET.Element, tag: str, attr: str) -> set[str]:
    values: set[str] = set()
    for element in root.iter():
        if local_name(element.tag) == tag:
            value = element.get(attr)
            if value:
                values.add(value)
    return values


def text_contains(root: ET.Element, needle: str) -> bool:
    return any(needle in (element.text or "") for element in root.iter())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--svg", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()

    try:
        model = json.loads(args.model.read_text(encoding="utf-8"))
        tree = ET.parse(args.svg)
    except (OSError, UnicodeError, json.JSONDecodeError, ET.ParseError) as exc:
        print(f"Cannot read model or SVG: {exc}", file=sys.stderr)
        return 2

    root = tree.getroot()
    errors: list[str] = []
    warnings: list[str] = []
    info: list[str] = []

    entities = {item["id"]: item for item in model.get("entities", []) if isinstance(item, dict)}
    relations = {item["id"]: item for item in model.get("relations", []) if isinstance(item, dict)}
    evidence_ids = {item["id"] for item in model.get("evidence", []) if isinstance(item, dict)}
    compartments = {item["id"]: item for item in model.get("compartments", []) if isinstance(item, dict)}

    svg_entity_ids = ids_by_attr(root, "g", "data-entity-id")
    svg_relation_ids = ids_by_attr(root, "g", "data-relation-id")
    for entity_id in entities:
        if entity_id not in svg_entity_ids:
            errors.append(f"entity {entity_id}: missing in SVG")
    for relation_id in relations:
        if relation_id not in svg_relation_ids:
            errors.append(f"relation {relation_id}: missing in SVG")

    for entity_id, entity in entities.items():
        for ref in entity.get("source_refs", []):
            if ref not in evidence_ids:
                errors.append(f"entity {entity_id}: unresolved evidence ref {ref}")
        compartment = entity.get("compartment")
        if compartment and compartment not in compartments and compartment not in {"membrane", "unknown"}:
            errors.append(f"entity {entity_id}: undeclared compartment {compartment}")

    used_relation_types = {relation.get("type") for relation in relations.values()}
    for relation_id, relation in relations.items():
        if relation.get("source") == relation.get("target"):
            errors.append(f"relation {relation_id}: self-loop without transformation is not allowed")
        for endpoint in ("source", "target"):
            if relation.get(endpoint) not in entities:
                errors.append(f"relation {relation_id}: missing {endpoint} {relation.get(endpoint)}")
        for ref in relation.get("source_refs", []):
            if ref not in evidence_ids:
                errors.append(f"relation {relation_id}: unresolved evidence ref {ref}")

    for relation_type in used_relation_types:
        if relation_type not in {"activation", "inhibition", "binding", "phosphorylation", "ubiquitination",
                                 "recruitment", "transport", "translocation", "modification", "unknown"}:
            errors.append(f"relation type {relation_type}: not in schema")

    # Legend must name every relation type and data mapping actually used.
    for relation_type in sorted(used_relation_types):
        if relation_type != "unknown" and not text_contains(root, str(relation_type)):
            warnings.append(f"legend: no text mentions relation type {relation_type}")
    mappings = model.get("data_mappings", [])
    for mapping in mappings:
        if not isinstance(mapping, dict):
            continue
        target_ids = mapping.get("target_ids", [])
        for target_id in target_ids:
            if target_id not in entities:
                errors.append(f"data_mapping {mapping.get('id')}: unknown target {target_id}")
        value_field = mapping.get("value_field")
        if value_field:
            for target_id in target_ids:
                values = entities.get(target_id, {}).get("values", {})
                if value_field not in values:
                    warnings.append(f"data_mapping {mapping.get('id')}: {target_id} missing value_field {value_field}")
        if mapping.get("id") and mapping.get("id") not in evidence_ids and mapping.get("source_refs", []):
            for ref in mapping["source_refs"]:
                if ref not in evidence_ids:
                    errors.append(f"data_mapping {mapping.get('id')}: unresolved evidence ref {ref}")

    # Direction markers should agree with the model where feasible.
    for relation_id, relation in relations.items():
        edge = None
        for element in root.iter():
            if local_name(element.tag) == "path" and element.get("id") == f"edge-{relation_id}":
                edge = element
                break
        if edge is None:
            continue
        direction = relation.get("direction", "unknown")
        has_start = bool(edge.get("marker-start"))
        has_end = bool(edge.get("marker-end"))
        if direction == "unknown" and (has_start or has_end):
            warnings.append(f"relation {relation_id}: direction unknown but SVG has an arrow marker")
        if direction in {"forward", "bidirectional"} and not has_end and relation.get("type") not in {"binding"}:
            warnings.append(f"relation {relation_id}: expected end marker missing")
        if direction in {"reverse", "bidirectional"} and not has_start and relation.get("type") not in {"binding"}:
            warnings.append(f"relation {relation_id}: expected start marker missing")

    # Layout: flag near-coincident entity centers as readability warnings.
    centers = [(entity_id, float(entity["x"]), float(entity["y"])) for entity_id, entity in entities.items()
               if isinstance(entity.get("x"), (int, float)) and isinstance(entity.get("y"), (int, float))]
    for index, (id_a, x_a, y_a) in enumerate(centers):
        for id_b, x_b, y_b in centers[index + 1:]:
            if math.hypot(x_a - x_b, y_a - y_b) < 42:
                warnings.append(f"layout: {id_a} and {id_b} are close and may overlap")

    if not entities:
        errors.append("model contains no entities")
    if not relations:
        warnings.append("model contains no relations (verify the task does not require any)")

    report = {
        "status": "failed" if errors else ("warning" if warnings else "passed"),
        "errors": errors,
        "warnings": warnings,
        "info": {
            "entity_count": len(entities),
            "relation_count": len(relations),
            "svg_entity_count": len(svg_entity_ids),
            "svg_relation_count": len(svg_relation_ids),
            "relation_types_used": sorted(str(item) for item in used_relation_types),
        },
        "scientific_validation": "not_assessed",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
