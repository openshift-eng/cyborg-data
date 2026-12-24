"""Read schema 1.0 publications through the registry descriptor they carry (OCPCRT-1042).

A Publication is one variant of one publication, loaded and verified once. Everything it returns
is immutable, so callers can share it. A View pins a publication to one evaluation time: a
long-lived service loads once and opens a view per request or page sequence.

    publication = Publication.load(Path("publications/shared-org-a/full"))
    view = publication.view()
    [link.id for link in view.related("id:team-alpha", "effective_member")]

Every operation is driven by the publication's descriptor, so a reader released before an
element was registered still reads it. Readers derive exactly two kinds of relation: the union
of named relations and the closure of one relation. Everything else is settled by the producer.

A view never turns missing knowledge into a negative answer. Withheld and missing elements, an
unknown ID and an element whose sources were read incompletely each raise ViewError with a stable
code. Completeness is per element: an incomplete directory read leaves hierarchy, components and
Jira answers usable.

Needs the `view` extra.
"""

from __future__ import annotations

import bisect
import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any, TypeAlias, TypeVar

from orgdata_contract.descriptor import (
    Attribute,
    Descriptor,
    EntityType,
    Primitive,
    Relation,
    TypeKind,
    ValueType,
    parse_type,
)
from orgdata_contract.publication import (
    DIGEST_RULES,
    MANIFEST_FILE,
    DatasetHeader,
    ElementStatus,
    Encoding,
    FileEntry,
    Manifest,
    SourceObservation,
    publication_digest,
    sha256,
)
from pydantic import BaseModel, ValidationError

from ._exceptions import OrgDataError

SUPPORTED_PRIMITIVE_VERSIONS = range(1, 2)
INDEXED = "indexed"
# The attribute find() matches, in order of preference, for types that declare one of them.
NAME_ATTRIBUTES = ("name", "display_name", "key")
ANCESTOR = "ancestor"
# A manifest names files inside its own directory, never a path elsewhere.
PLAIN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

Frozen: TypeAlias = (
    "Mapping[str, Frozen] | tuple[Frozen, ...] | str | int | float | bool | None"
)
ModelT = TypeVar("ModelT", bound=BaseModel)
Row = tuple[str, str, str, Mapping[str, Frozen]]


class Direction(StrEnum):
    OUT = "out"
    IN = "in"


class ErrorCode(StrEnum):
    REDACTED = "REDACTED"
    NOT_PRODUCED = "NOT_PRODUCED"
    UNKNOWN_ELEMENT = "UNKNOWN_ELEMENT"
    NOT_FILTERABLE = "NOT_FILTERABLE"
    NOT_FOUND = "NOT_FOUND"
    INCOMPLETE = "INCOMPLETE"
    INTEGRITY = "INTEGRITY"
    INCOMPATIBLE_PUBLICATION = "INCOMPATIBLE_PUBLICATION"


class ViewError(OrgDataError):
    """An operation a view cannot answer, with a stable code."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        self.code = code.value
        super().__init__(f"{code.value}: {message}")


def _integrity(message: str) -> ViewError:
    return ViewError(ErrorCode.INTEGRITY, message)


@dataclass(frozen=True)
class Record:
    """An entity: its namespaced ID, its registered type and the attributes this variant carries."""

    id: str
    type: str
    attributes: Mapping[str, Frozen]


@dataclass(frozen=True)
class Link:
    """One assignment read from one end: the entity at the other end and the assignment's attributes."""

    relation: str
    entity: Record
    attributes: Mapping[str, Frozen]

    @property
    def id(self) -> str:
        return self.entity.id

    @property
    def type(self) -> str:
        return self.entity.type


@dataclass(frozen=True)
class ContextItem:
    """An item of an entity's resolved context, with the entity that declares it."""

    name: str
    types: tuple[str, ...]
    inheritance: str
    source: Record
    url: str | None = None
    description: str | None = None
    owner: str | None = None


@dataclass(frozen=True)
class ExecutionContext:
    """What every answer from a view is computed under.

    The publication digest identifies the data and the descriptor checksum the policy it was
    projected under. A cache or continuation needs both, because a stricter classification
    changes the descriptor and not the data.
    """

    publication_id: str
    variant: str
    source: str
    evaluation_time: datetime
    registry_version: str
    publication_digest: str
    descriptor_sha256: str
    complete: bool
    observations: tuple[SourceObservation, ...]


@dataclass(frozen=True)
class _Edge:
    other: int
    attributes: Mapping[str, Frozen]
    key: tuple[str, ...]


EMPTY: Mapping[str, Frozen] = MappingProxyType({})


def _freeze(value: Any) -> Frozen:
    """An immutable copy of a JSON value, so no caller can change what another caller reads."""
    if isinstance(value, dict):
        return MappingProxyType(
            {str(key): _freeze(item) for key, item in value.items()}
        )
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    if value is None or isinstance(value, str | int | float | bool):
        return value
    raise _integrity(f"unexpected value {value!r}")


def _frozen_mapping(value: dict[str, Any]) -> Mapping[str, Frozen]:
    return MappingProxyType({str(key): _freeze(item) for key, item in value.items()})


def _matches(attributes: Mapping[str, Frozen], where: Mapping[str, Frozen]) -> bool:
    """Every predicate holds: equal to a scalar attribute, or contained in a list attribute."""
    for name, wanted in where.items():
        value = attributes.get(name)
        if not (value == wanted or (isinstance(value, tuple) and wanted in value)):
            return False
    return True


def _text(value: Frozen) -> str | None:
    return value if isinstance(value, str) else None


class _Loader:
    """Verifies that a variant directory is one coherent publication before anything reads it."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._descriptor: Descriptor | None = None
        self._variant = ""
        self._complete: frozenset[str] = frozenset()
        self.statuses: dict[str, ElementStatus] = {}
        self.records: dict[str, Record] = {}
        self.rows: list[Row] = []
        # IDs found inside attribute values, with the entity type a reference requires.
        self.references: list[tuple[str, str, str | None]] = []

    def load(self) -> tuple[Manifest, Descriptor, str]:
        manifest = self._parse(
            Manifest, (self._directory / MANIFEST_FILE).read_bytes(), MANIFEST_FILE
        )
        if manifest.primitive_version not in SUPPORTED_PRIMITIVE_VERSIONS:
            raise ViewError(
                ErrorCode.INCOMPATIBLE_PUBLICATION,
                f"primitive version {manifest.primitive_version} is not supported",
            )
        if manifest.digest_rules != DIGEST_RULES:
            raise ViewError(
                ErrorCode.INCOMPATIBLE_PUBLICATION,
                f"digest rules {manifest.digest_rules}",
            )
        descriptor_bytes = self._verified(manifest.descriptor)
        descriptor = self._parse(Descriptor, descriptor_bytes, manifest.descriptor.path)
        self._descriptor, self._variant = descriptor, manifest.variant
        self._complete = self._complete_sources(descriptor, manifest)
        descriptor_versions = (
            descriptor.registry_version,
            descriptor.primitive_version,
        )
        if descriptor_versions != (
            manifest.registry_version,
            manifest.primitive_version,
        ):
            raise _integrity(
                "the descriptor and the manifest disagree on their versions"
            )
        if needs_validity := sorted(
            name for name, r in descriptor.relations.items() if r.validity
        ):
            raise ViewError(
                ErrorCode.INCOMPATIBLE_PUBLICATION,
                f"validity filtering is not supported yet, needed by {', '.join(needs_validity)}",
            )

        datasets = sorted(artifact.dataset for artifact in manifest.artifacts)
        if datasets != sorted(descriptor.datasets):
            raise _integrity(
                f"the artifacts cover {datasets}, not {sorted(descriptor.datasets)}"
            )
        for artifact in manifest.artifacts:
            if artifact.encoding is not Encoding.JSON_LINES:
                raise ViewError(
                    ErrorCode.INCOMPATIBLE_PUBLICATION,
                    f"{artifact.path} is {artifact.encoding}",
                )
            lines = self._lines(self._verified(artifact), artifact.path)
            semantic_digest = sha256("\n".join(lines).encode())
            if (
                len(lines) - 1 != artifact.records
                or semantic_digest != artifact.semantic_digest
            ):
                raise _integrity(
                    f"{artifact.path} does not match its record count or semantic digest"
                )
            header = self._parse(DatasetHeader, lines[0].encode(), artifact.path)
            expected = (
                artifact.dataset,
                manifest.variant,
                manifest.registry_version,
                manifest.primitive_version,
            )
            if (
                header.dataset,
                header.variant,
                header.registry_version,
                header.primitive_version,
            ) != expected:
                raise _integrity(
                    f"the header of {artifact.path} disagrees with its manifest"
                )
            self._dataset(descriptor, header, lines[1:], artifact.path)
        if publication_digest(manifest.artifacts) != manifest.publication_digest:
            raise _integrity("the publication digest does not match its datasets")
        for where, target, entity_type in self.references:
            record = self.records.get(target)
            if record is None or (
                entity_type is not None and record.type != entity_type
            ):
                raise _integrity(
                    f"{where} refers to {target}, which this publication does not carry"
                )
        return manifest, descriptor, sha256(descriptor_bytes)

    def _verified(self, entry: FileEntry) -> bytes:
        if not PLAIN_NAME.fullmatch(entry.path):
            raise _integrity(
                f"{entry.path!r} is not a file in the publication directory"
            )
        try:
            content = (self._directory / entry.path).read_bytes()
        except FileNotFoundError as error:
            raise _integrity(f"{entry.path} is missing") from error
        if len(content) != entry.size or sha256(content) != entry.sha256:
            raise _integrity(f"{entry.path} does not match its manifest entry")
        return content

    @staticmethod
    def _lines(content: bytes, path: str) -> list[str]:
        """Records end at LF. Decoding first would also split at U+2028, which canonical JSON keeps."""
        *lines, rest = content.split(b"\n")
        if rest or not lines:
            raise _integrity(f"{path} does not end with a complete record")
        try:
            return [line.decode() for line in lines]
        except UnicodeDecodeError as error:
            raise _integrity(f"{path} is not UTF-8") from error

    @staticmethod
    def _parse(model: type[ModelT], content: bytes, path: str) -> ModelT:
        try:
            return model.model_validate_json(content)
        except ValidationError as error:
            raise _integrity(
                f"{path} is malformed: {error.error_count()} problems"
            ) from error

    def _dataset(
        self, descriptor: Descriptor, header: DatasetHeader, lines: list[str], path: str
    ) -> None:
        """Check a dataset's statuses and rows against its descriptor, then keep its records."""
        dataset = header.dataset
        entity_types = {
            n: t for n, t in descriptor.entity_types.items() if t.dataset == dataset
        }
        relations = {
            n: r
            for n, r in descriptor.relations.items()
            if r.dataset == dataset and r.derivation is None
        }
        elements: set[str] = {*entity_types, *relations}
        owners: list[tuple[str, EntityType | Relation]] = [
            *entity_types.items(),
            *relations.items(),
        ]
        for name, element in owners:
            elements.update(f"{name}.{attribute}" for attribute in element.attributes)
        if set(header.status) != elements:
            raise _integrity(
                f"the statuses in {path} do not cover exactly the elements of {dataset}"
            )
        for name, element in owners:
            visible = header.variant in element.variants
            # An element and its attributes come from the same reads, so they share completeness.
            complete = set(element.depends_on) <= self._complete
            self._check_status(name, header.status[name], visible, complete, path)
            for attribute_name, attribute in element.attributes.items():
                key = f"{name}.{attribute_name}"
                allowed = visible and header.variant in attribute.variants
                self._check_status(key, header.status[key], allowed, complete, path)
        if self.statuses.keys() & header.status.keys():
            raise _integrity(f"{path} repeats statuses of another dataset")
        self.statuses.update(header.status)

        def present(element: str) -> bool:
            # An incomplete element still carries every fact that was read.
            return header.status[element] in {
                ElementStatus.PRESENT,
                ElementStatus.INCOMPLETE,
            }

        for line in lines:
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise _integrity(f"{path} has a malformed record") from error
            if isinstance(value, dict) and set(value) == {"id", "type", "attrs"}:
                entity_type = (
                    entity_types.get(value["type"])
                    if isinstance(value["type"], str)
                    else None
                )
                if entity_type is None or not present(value["type"]):
                    raise _integrity(
                        f"{path} carries an entity of type {value['type']!r}"
                    )
                self._entity(value, entity_type, present, path)
            elif (
                isinstance(value, list)
                and len(value) in (3, 4)
                and all(isinstance(v, str) for v in value[:3])
            ):
                self._row(value, relations, present, path)
            else:
                raise _integrity(
                    f"{path} has a record that is neither an entity nor an assignment"
                )

    def _entity(
        self,
        value: dict[str, Any],
        entity_type: EntityType,
        present: Callable[[str], bool],
        path: str,
    ) -> None:
        entity_id, type_name, attributes = value["id"], value["type"], value["attrs"]
        if not isinstance(entity_id, str) or not isinstance(attributes, dict):
            raise _integrity(f"{path} has a malformed entity")
        if entity_id.partition(":")[0] != entity_type.namespace:
            raise _integrity(
                f"{entity_id} is not in the {entity_type.namespace} namespace"
            )
        if entity_id in self.records:
            raise _integrity(f"{entity_id} appears twice")
        self._check_attributes(
            entity_id, type_name, entity_type.attributes, attributes, present
        )
        self.records[entity_id] = Record(
            entity_id, type_name, _frozen_mapping(attributes)
        )

    def _row(
        self,
        value: list[Any],
        relations: Mapping[str, Relation],
        present: Callable[[str], bool],
        path: str,
    ) -> None:
        relation, source, target, *rest = value
        attributes = rest[0] if rest else {}
        definition = relations.get(relation)
        if (
            definition is None
            or not present(relation)
            or not isinstance(attributes, dict)
        ):
            raise _integrity(f"{path} carries an assignment of {relation!r}")
        self._check_attributes(
            f"{source} -> {target}",
            relation,
            definition.attributes,
            attributes,
            present,
        )
        self.rows.append((relation, source, target, _frozen_mapping(attributes)))

    @staticmethod
    def _complete_sources(descriptor: Descriptor, manifest: Manifest) -> frozenset[str]:
        """The data sources the manifest observed completely, each one known and observed once."""
        vocabulary = descriptor.vocabularies.get("data_source")
        seen: set[str] = set()
        for observation in manifest.sources:
            if vocabulary is None or observation.source not in vocabulary.codes:
                raise _integrity(
                    f"the manifest observes {observation.source!r}, which its descriptor does not know"
                )
            if observation.source in seen:
                raise _integrity(f"the manifest observes {observation.source} twice")
            seen.add(observation.source)
        return frozenset(o.source for o in manifest.sources if o.complete)

    @staticmethod
    def _check_status(
        element: str, status: ElementStatus, visible: bool, complete: bool, path: str
    ) -> None:
        """A status must follow from the element's classification and its sources' observations.

        A header can therefore neither unlock a withheld element nor claim a complete read the
        manifest does not record.
        """
        if not visible:
            allowed = {ElementStatus.REDACTED}
        else:
            read = ElementStatus.PRESENT if complete else ElementStatus.INCOMPLETE
            allowed = {read, ElementStatus.NOT_PRODUCED}
        if status not in allowed:
            raise _integrity(
                f"{path} marks {element} {status.value}, "
                "which its classification and source observations do not allow"
            )

    def _check_attributes(
        self,
        subject: str,
        owner: str,
        declared: Mapping[str, Attribute],
        attributes: Mapping[str, Any],
        present: Callable[[str], bool],
    ) -> None:
        for name, value in attributes.items():
            if name not in declared or not present(f"{owner}.{name}"):
                raise _integrity(
                    f"{subject} carries {owner}.{name}, which is not present"
                )
            self._check_value(
                parse_type(declared[name].type), value, f"{subject} {owner}.{name}"
            )

    def _check_value(self, value_type: ValueType, value: Any, where: str) -> None:
        """A value must match its type at every depth, and carry nothing the variant withholds."""
        assert self._descriptor is not None
        if value_type.kind is TypeKind.LIST:
            if not isinstance(value, list) or value_type.item is None:
                raise _integrity(f"{where} is not a list")
            for item in value:
                self._check_value(value_type.item, item, where)
        elif value_type.kind is TypeKind.RECORD:
            self._check_record(value_type.name, value, where)
        elif value_type.kind is TypeKind.CODE:
            vocabulary = self._descriptor.vocabularies.get(value_type.name)
            if (
                vocabulary is None
                or not isinstance(value, str)
                or value not in vocabulary.codes
            ):
                raise _integrity(
                    f"{where} has {value!r}, which is not a {value_type.name} code"
                )
        elif value_type.kind is TypeKind.REF:
            if not isinstance(value, str):
                raise _integrity(f"{where} is not an ID")
            self.references.append((where, value, value_type.name))
        elif not _primitive_matches(value_type.name, value):
            raise _integrity(f"{where} is not a {value_type.name}")
        elif value_type.name == Primitive.ID:
            self.references.append((where, value, None))

    def _check_record(self, name: str, value: Any, where: str) -> None:
        assert self._descriptor is not None
        record = self._descriptor.records.get(name)
        if record is None or not isinstance(value, dict):
            raise _integrity(f"{where} is not a {name} record")
        for field_name, field_value in value.items():
            field = record.fields.get(field_name)
            if field is None or self._variant not in field.variants:
                raise _integrity(
                    f"{where}.{field_name} is not carried by the {self._variant} variant"
                )
            self._check_value(
                parse_type(field.type), field_value, f"{where}.{field_name}"
            )
        for field_name, field in record.fields.items():
            carried = self._variant in field.variants
            if carried and not field.optional and field_name not in value:
                raise _integrity(f"{where}.{field_name} is missing")


def _primitive_matches(name: str, value: Any) -> bool:
    if name == Primitive.INTEGER:
        return isinstance(value, int) and not isinstance(value, bool)
    if name == Primitive.BOOLEAN:
        return isinstance(value, bool)
    if name == Primitive.ID:
        namespace, separator, local = (
            value.partition(":") if isinstance(value, str) else ("", "", "")
        )
        return bool(namespace and separator and local)
    return isinstance(value, str)


class Publication:
    """One variant of one publication, verified once and shared by every view of it."""

    def __init__(
        self,
        manifest: Manifest,
        descriptor: Descriptor,
        descriptor_sha256: str,
        statuses: Mapping[str, ElementStatus],
        records: list[Record],
        edges: Mapping[str, Mapping[Direction, Mapping[int, tuple[_Edge, ...]]]],
    ) -> None:
        self.manifest = manifest
        self.descriptor = descriptor
        self.descriptor_sha256 = descriptor_sha256
        self.statuses: Mapping[str, ElementStatus] = MappingProxyType(dict(statuses))
        self.records = tuple(records)
        self.ordinals: Mapping[str, int] = MappingProxyType(
            {r.id: ordinal for ordinal, r in enumerate(records)}
        )
        self.edges = edges
        # Each element carries its own completeness. This summarizes it for the execution context.
        self.complete = ElementStatus.INCOMPLETE not in set(self.statuses.values())

    @classmethod
    def load(cls, directory: Path) -> Publication:
        """Load a variant directory, verifying that its files form one coherent publication."""
        loader = _Loader(directory)
        manifest, descriptor, descriptor_sha256 = loader.load()
        records = sorted(loader.records.values(), key=lambda record: record.id)
        edges = cls._index(descriptor, records, loader.rows)
        return cls(
            manifest, descriptor, descriptor_sha256, loader.statuses, records, edges
        )

    @staticmethod
    def _index(
        descriptor: Descriptor, records: list[Record], rows: Iterable[Row]
    ) -> dict[str, dict[Direction, dict[int, tuple[_Edge, ...]]]]:
        """Both directions of every stored relation, ordered by related entity, then assignment key.

        Ordinals follow entity IDs, so a list in this order is in ID order and can be searched.
        """
        ordinals = {record.id: ordinal for ordinal, record in enumerate(records)}
        lists: dict[str, dict[Direction, dict[int, list[_Edge]]]] = {}
        seen: set[tuple[str, str, str, tuple[str, ...]]] = set()
        for relation, source, target, attributes in rows:
            definition = descriptor.relations[relation]
            source_ordinal, target_ordinal = ordinals.get(source), ordinals.get(target)
            if source_ordinal is None or target_ordinal is None:
                raise _integrity(
                    f"{relation} {source} -> {target} references a missing entity"
                )
            types = (records[source_ordinal].type, records[target_ordinal].type)
            if types[0] not in definition.sources or types[1] not in definition.targets:
                raise _integrity(
                    f"{relation} {source} -> {target} connects types it does not allow"
                )
            key = tuple(str(attributes.get(name)) for name in definition.instance_key)
            if (relation, source, target, key) in seen:
                raise _integrity(
                    f"{relation} {source} -> {target} {list(key)} appears twice"
                )
            seen.add((relation, source, target, key))
            by_direction = lists.setdefault(
                relation, {Direction.OUT: {}, Direction.IN: {}}
            )
            by_direction[Direction.OUT].setdefault(source_ordinal, []).append(
                _Edge(target_ordinal, attributes, key)
            )
            by_direction[Direction.IN].setdefault(target_ordinal, []).append(
                _Edge(source_ordinal, attributes, key)
            )
        return {
            relation: {
                direction: {
                    ordinal: tuple(
                        sorted(edge_list, key=lambda edge: (edge.other, edge.key))
                    )
                    for ordinal, edge_list in adjacency.items()
                }
                for direction, adjacency in by_direction.items()
            }
            for relation, by_direction in lists.items()
        }

    def schema(self) -> Descriptor:
        """A copy of the descriptor this publication was produced under, which describes the data."""
        return self.descriptor.model_copy(deep=True)

    def view(self, evaluation_time: datetime | None = None) -> View:
        """A view at one evaluation time, captured now unless given."""
        return View(self, evaluation_time or datetime.now(UTC))


class View:
    """A publication at one evaluation time, answering generic and named operations."""

    def __init__(self, publication: Publication, evaluation_time: datetime) -> None:
        self._publication = publication
        self._descriptor = publication.descriptor
        self._evaluation_time = evaluation_time

    @classmethod
    def open(cls, directory: Path, *, evaluation_time: datetime | None = None) -> View:
        """Load a publication and view it at one evaluation time."""
        return Publication.load(directory).view(evaluation_time)

    @property
    def meta(self) -> ExecutionContext:
        manifest = self._publication.manifest
        return ExecutionContext(
            publication_id=manifest.publication_id,
            variant=manifest.variant,
            source=INDEXED,
            evaluation_time=self._evaluation_time,
            registry_version=manifest.registry_version,
            publication_digest=manifest.publication_digest,
            descriptor_sha256=self._publication.descriptor_sha256,
            complete=self._publication.complete,
            observations=manifest.sources,
        )

    def schema(self) -> Descriptor:
        return self._publication.schema()

    def status(self, element: str) -> ElementStatus:
        """Whether this variant carries an element.

        A derived relation obeys its own classification, and needs every relation it derives from.
        """
        statuses = self._publication.statuses
        if element in statuses:
            return statuses[element]
        relation = self._descriptor.relations.get(element)
        if relation is not None and relation.derivation is not None:
            if self._publication.manifest.variant not in relation.variants:
                return ElementStatus.REDACTED
            derivation = relation.derivation
            inputs = derivation.union or (
                (derivation.closure,) if derivation.closure else ()
            )
            found = {self.status(name) for name in inputs}
            for blocking in (
                ElementStatus.REDACTED,
                ElementStatus.NOT_PRODUCED,
                ElementStatus.INCOMPLETE,
            ):
                if blocking in found:
                    return blocking
            return ElementStatus.PRESENT
        if not self._registered(element):
            raise ViewError(ErrorCode.UNKNOWN_ELEMENT, f"{element} is not registered")
        return ElementStatus.NOT_PRODUCED

    def get(self, entity_id: str) -> Record | None:
        """The entity with this ID, or None when absent from a collection this variant carries whole."""
        ordinal = self._publication.ordinals.get(entity_id)
        if ordinal is not None:
            return self._publication.records[ordinal]
        self._require_namespace(entity_id)
        return None

    def find(self, entity_type: str, name: str) -> list[Record]:
        """Entities of a type by name. Names repeat for some types, so this returns a list."""
        definition = self._entity_type(entity_type)
        attribute = next(
            (a for a in NAME_ATTRIBUTES if a in definition.attributes), None
        )
        if attribute is None:
            raise ViewError(
                ErrorCode.UNKNOWN_ELEMENT, f"{entity_type} declares no name attribute"
            )
        return self.entities(entity_type, where={attribute: name})

    def entities(
        self, entity_type: str, where: Mapping[str, Frozen] | None = None
    ) -> list[Record]:
        """Entities of a type, by ID, that meet every predicate on filterable attributes."""
        definition = self._entity_type(entity_type)
        self._check_filters(entity_type, definition.attributes, where)
        self._require_complete(entity_type, f"listing {entity_type}")
        return [
            record
            for record in self._publication.records
            if record.type == entity_type and _matches(record.attributes, where or {})
        ]

    def related(
        self,
        entity_id: str,
        relation: str,
        direction: Direction | str = Direction.OUT,
        where: Mapping[str, Frozen] | None = None,
    ) -> list[Link]:
        """Assignments of a relation from one end, ordered by related entity ID, then assignment key.

        A union yields each related entity once, and a closure every entity it reaches.
        """
        definition = self._relation(relation)
        self._require(relation)
        self._check_filters(relation, definition.attributes, where)
        ordinal = self._ordinal(entity_id)
        self._require_complete(relation, f"listing {relation}")
        links = self._links(relation, definition, ordinal, Direction(direction))
        return [link for link in links if _matches(link.attributes, where or {})]

    def check(self, source: str, relation: str, target: str) -> bool:
        """True exactly when target appears in related(source, relation).

        Both entities must exist. False needs the relation's sources to have been read
        completely, so an incomplete relation raises INCOMPLETE instead of answering no.
        """
        definition = self._relation(relation)
        self._require(relation)
        if self._contains(
            relation, definition, self._ordinal(source), self._ordinal(target)
        ):
            return True
        self._require_complete(relation, f"a negative answer for {relation}")
        return False

    def descendants(self, entity_id: str) -> list[Record]:
        """Every entity below one, through any number of parent links."""
        return [link.entity for link in self.related(entity_id, ANCESTOR, Direction.IN)]

    def ancestors(self, entity_id: str) -> list[Record]:
        return [
            link.entity for link in self.related(entity_id, ANCESTOR, Direction.OUT)
        ]

    def context(self, entity_id: str) -> list[ContextItem]:
        """An entity's resolved context from the root down, each item with the entity that declares it."""
        record = self._publication.records[self._ordinal(entity_id)]
        self._require(f"{record.type}.resolved_context")
        declared = record.attributes.get("resolved_context")
        if not isinstance(declared, tuple):
            raise _integrity(f"{entity_id} has a malformed resolved context")
        items: list[ContextItem] = []
        for item in declared:
            if not isinstance(item, Mapping):
                raise _integrity(f"{entity_id} has a malformed context item")
            source = self.get(str(item.get("source")))
            if source is None:
                raise _integrity(f"{entity_id} names a missing context source")
            codes = item.get("types")
            items.append(
                ContextItem(
                    name=str(item.get("name")),
                    types=tuple(str(code) for code in codes)
                    if isinstance(codes, tuple)
                    else (),
                    inheritance=str(item.get("inheritance")),
                    source=source,
                    url=_text(item.get("url")),
                    description=_text(item.get("description")),
                    owner=_text(item.get("owner")),
                )
            )
        return items

    def _registered(self, element: str) -> bool:
        owner, _, attribute = element.partition(".")
        definition: EntityType | Relation | None = self._descriptor.entity_types.get(
            owner
        )
        if definition is None:
            definition = self._descriptor.relations.get(owner)
        return definition is not None and (
            not attribute or attribute in definition.attributes
        )

    def _entity_type(self, name: str) -> EntityType:
        definition = self._descriptor.entity_types.get(name)
        if definition is None:
            raise ViewError(ErrorCode.UNKNOWN_ELEMENT, f"{name} is not registered")
        self._require(name)
        return definition

    def _relation(self, name: str) -> Relation:
        definition = self._descriptor.relations.get(name)
        if definition is None:
            raise ViewError(ErrorCode.UNKNOWN_ELEMENT, f"{name} is not registered")
        return definition

    def _check_filters(
        self,
        owner: str,
        attributes: Mapping[str, Attribute],
        where: Mapping[str, Frozen] | None,
    ) -> None:
        for name in where or {}:
            attribute = attributes.get(name)
            if attribute is None:
                raise ViewError(
                    ErrorCode.UNKNOWN_ELEMENT, f"{owner}.{name} is not registered"
                )
            if not attribute.filterable:
                raise ViewError(
                    ErrorCode.NOT_FILTERABLE, f"{owner}.{name} is not filterable"
                )
            self._require(f"{owner}.{name}")

    def _require(self, element: str) -> None:
        status = self.status(element)
        if status is ElementStatus.REDACTED:
            variant = self._publication.manifest.variant
            raise ViewError(
                ErrorCode.REDACTED, f"{element} is withheld from the {variant} variant"
            )
        if status is ElementStatus.NOT_PRODUCED:
            raise ViewError(
                ErrorCode.NOT_PRODUCED, f"{element} is not produced in this publication"
            )

    def _require_namespace(self, entity_id: str) -> None:
        """An absent ID is not "not found" when its namespace is withheld or incompletely read."""
        namespace = entity_id.partition(":")[0]
        for name, entity_type in sorted(self._descriptor.entity_types.items()):
            if entity_type.namespace == namespace:
                self._require(name)
                self._require_complete(name, f"looking up {entity_id}")

    def _require_complete(self, element: str, what: str) -> None:
        if self.status(element) is ElementStatus.INCOMPLETE:
            raise ViewError(
                ErrorCode.INCOMPLETE,
                f"{what} needs the sources of {element} to have been read completely",
            )

    def _ordinal(self, entity_id: str) -> int:
        ordinal = self._publication.ordinals.get(entity_id)
        if ordinal is None:
            self._require_namespace(entity_id)
            raise ViewError(
                ErrorCode.NOT_FOUND, f"{entity_id} is not in this publication"
            )
        return ordinal

    def _edges(
        self, relation: str, ordinal: int, direction: Direction
    ) -> tuple[_Edge, ...]:
        return (
            self._publication.edges.get(relation, {})
            .get(direction, {})
            .get(ordinal, ())
        )

    def _links(
        self, relation: str, definition: Relation, ordinal: int, direction: Direction
    ) -> list[Link]:
        records = self._publication.records
        derivation = definition.derivation
        if derivation is None:
            edges = self._edges(relation, ordinal, direction)
            return [
                Link(relation, records[edge.other], edge.attributes) for edge in edges
            ]
        if derivation.union:
            reached = {
                self._publication.ordinals[link.id]
                for name in derivation.union
                for link in self._links(name, self._relation(name), ordinal, direction)
            }
        else:
            reached = self._closure(derivation.closure or "", ordinal, direction)
        return [Link(relation, records[other], EMPTY) for other in sorted(reached)]

    def _closure(self, relation: str, ordinal: int, direction: Direction) -> set[int]:
        reached: set[int] = set()
        pending = [ordinal]
        while pending:
            for edge in self._edges(relation, pending.pop(), direction):
                if edge.other not in reached and edge.other != ordinal:
                    reached.add(edge.other)
                    pending.append(edge.other)
        return reached

    def _contains(
        self, relation: str, definition: Relation, source: int, target: int
    ) -> bool:
        """Whether target is related to source, without building the whole result."""
        derivation = definition.derivation
        if derivation is None:
            edges = self._edges(relation, source, Direction.OUT)
            index = bisect.bisect_left(edges, target, key=lambda edge: edge.other)
            return index < len(edges) and edges[index].other == target
        if derivation.union:
            return any(
                self._contains(name, self._relation(name), source, target)
                for name in derivation.union
            )
        closed = derivation.closure or ""
        seen = {source}
        pending = [source]
        while pending:
            for edge in self._edges(closed, pending.pop(), Direction.OUT):
                if edge.other == target:
                    return True
                if edge.other not in seen:
                    seen.add(edge.other)
                    pending.append(edge.other)
        return False
