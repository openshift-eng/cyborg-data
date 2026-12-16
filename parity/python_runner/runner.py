#!/usr/bin/env python3
"""API Parity Test Runner for Python implementation.

Accepts method configuration via stdin and outputs JSON results.
"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "python"))

from pydantic import BaseModel

from orgdatacore import Service  # noqa: E402
from orgdatacore._internal.testing import FileDataSource  # noqa: E402


@dataclass(frozen=True, slots=True)
class EntityConfig:
    """Defines which fields to serialize and how to sort for a given entity type."""

    fields: tuple[str, ...]
    sort_by: tuple[str, ...] = ()
    preserve_order: bool = False
    sorted_list_fields: tuple[str, ...] = ()


ENTITY_REGISTRY: dict[str, EntityConfig] = {
    "EmployeeEntry": EntityConfig(
        fields=("uid", "full_name", "email"),
        sort_by=("uid",),
    ),
    # Teams/orgs/pillars/team_groups are all the canonical HierarchyEntity, which
    # carries no top-level uid/type (identity moved to stable_id); compare on the
    # fields both languages share. Go alignment is OCPCRT-659.
    "HierarchyEntity": EntityConfig(
        fields=("name", "description"),
        sort_by=("name",),
    ),
    "ComponentEntry": EntityConfig(
        fields=("name", "description"),
        sort_by=("name",),
    ),
    "HierarchyPathEntry": EntityConfig(
        fields=("name", "type"),
        preserve_order=True,
    ),
    "OrgInfo": EntityConfig(
        fields=("name", "type"),
        sort_by=("name",),
    ),
    "JiraOwner": EntityConfig(
        fields=("name", "type"),
        sort_by=("name",),
    ),
    "JiraOwnership": EntityConfig(
        fields=("project", "component"),
        sort_by=("project", "component"),
    ),
    "MembershipEntry": EntityConfig(
        fields=("name", "type"),
        sort_by=("name", "type"),
    ),
    "EscalationContactInfo": EntityConfig(
        fields=("name", "url", "description"),
        preserve_order=True,
    ),
    "ComponentOwner": EntityConfig(
        fields=("name", "type", "ownership_types"),
        sort_by=("name", "type"),
    ),
    "ComponentOwnership": EntityConfig(
        fields=("component", "ownership_types"),
        sort_by=("component",),
    ),
    "ContextItemInfo": EntityConfig(
        fields=("types", "name", "description", "url", "owner", "inheritance", "source_entity", "source_type"),
        sort_by=("name", "source_entity"),
        sorted_list_fields=("types",),
    ),
}


def main() -> None:
    """Read config from stdin, run tests, output results."""
    config = json.load(sys.stdin)
    svc = load_service(config["test_data_path"])

    results = []
    for method_spec in config["methods"]:
        python_name = method_spec["python_name"]
        for tc in method_spec["test_cases"]:
            results.append(run_test_case(svc, python_name, tc))

    json.dump(results, sys.stdout, indent=2, default=json_serializer)
    print()


def load_service(test_data_path: str) -> Service:
    """Load service with test data."""
    svc = Service()
    source = FileDataSource(test_data_path)
    svc.load_from_data_source(source)
    return svc


def run_test_case(svc: Service, python_name: str, tc: dict[str, Any]) -> dict[str, Any]:
    """Run a single test case."""
    result: dict[str, Any] = {
        "method_python_name": python_name,
        "case_name": tc["name"],
    }

    method = getattr(svc, python_name, None)
    if method is None:
        result["error"] = f"method {python_name} not found"
        result["output"] = None
        return result

    inputs = tc.get("inputs", {})

    try:
        output = method(**inputs)
        result["output"] = serialize_output(output)
    except TypeError:
        try:
            output = method(*list(inputs.values()))
            result["output"] = serialize_output(output)
        except Exception as e2:
            result["error"] = str(e2)
            result["output"] = None
    except Exception as e:
        result["error"] = str(e)
        result["output"] = None

    return result


def serialize_output(output: Any) -> Any:
    """Serialize output for comparison with Go."""
    if output is None:
        return None
    if isinstance(output, bool):
        return output
    if isinstance(output, str):
        return output
    if isinstance(output, (list, tuple)) and all(isinstance(x, str) for x in output):
        return sorted(output)
    if isinstance(output, (list, tuple)) and output and isinstance(output[0], BaseModel):
        return serialize_entity_list(list(output))
    if isinstance(output, BaseModel):
        return serialize_entity(output)
    if isinstance(output, dict):
        return output
    return output


def serialize_entity(entity: Any) -> dict[str, Any]:
    """Serialize a dataclass entity to match Go output format."""
    entity_type = type(entity).__name__

    if entity_type == "ComponentOwnerContacts":
        # Match Go's omitempty tags, including those on nested contact fields.
        return entity.model_dump(exclude_defaults=True)

    if entity_type == "HierarchyNode":
        return serialize_hierarchy_node(entity)

    config = ENTITY_REGISTRY.get(entity_type)
    if config is not None:
        d: dict[str, Any] = {}
        for field_name in config.fields:
            val = getattr(entity, field_name)
            # Canonical models use list fields (older local models used tuples);
            # handle both so sorted_list_fields still normalizes ordering.
            if isinstance(val, (list, tuple)):
                lst = list(val)
                d[field_name] = (
                    sorted(lst) if field_name in config.sorted_list_fields else lst
                )
            else:
                d[field_name] = val
        return d

    return entity.model_dump()


def serialize_entity_list(entities: list[Any]) -> list[dict[str, Any]]:
    """Serialize a list of entities and sort for deterministic comparison."""
    if not entities:
        return []

    result = [serialize_entity(e) for e in entities]
    entity_type = type(entities[0]).__name__

    config = ENTITY_REGISTRY.get(entity_type)
    if config is not None and not config.preserve_order and config.sort_by:
        result.sort(key=lambda x: tuple(x.get(k, "") for k in config.sort_by))
    elif config is None:
        if result and "uid" in result[0]:
            result.sort(key=lambda x: x.get("uid", ""))
        elif result and "name" in result[0]:
            result.sort(key=lambda x: x.get("name", ""))

    return result


def serialize_hierarchy_node(node: Any) -> dict[str, Any]:
    """Serialize hierarchy node recursively."""
    children = [serialize_hierarchy_node(c) for c in (node.children or [])]
    children.sort(key=lambda x: x.get("name", ""))
    return {"name": node.name, "type": node.type, "children": children}


def json_serializer(obj: Any) -> Any:
    """Custom JSON serializer for pydantic models."""
    if isinstance(obj, BaseModel):
        return obj.model_dump()
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


if __name__ == "__main__":
    main()
