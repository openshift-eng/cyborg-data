"""The schema 1.0 view over the fixture publications in orgdata-contract (OCPCRT-1042)."""

import json
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from orgdata_contract.cookbook import load_fixture, publication_dir
from orgdata_contract.descriptor import Descriptor
from orgdata_contract.publication import (
    MANIFEST_FILE,
    ElementStatus,
    Manifest,
    publication_digest,
    sha256,
)

from orgdatacore.view import Direction, ErrorCode, Publication, View, ViewError

SHARED_ORG = "shared-org"
EVALUATION_TIME = datetime(2026, 10, 1, tzinfo=UTC)
FIXTURE = load_fixture().publications[SHARED_ORG]
SEPARATED = "First line\u2028second line"


def open_view(revision: str = "a", variant: str = "full") -> View:
    return View.open(
        publication_dir(SHARED_ORG, revision, variant), evaluation_time=EVALUATION_TIME
    )


def ids(items: list) -> list[str]:
    return [item.id for item in items]


def raises(code: ErrorCode, call: Callable[[], object]) -> None:
    with pytest.raises(ViewError) as error:
        call()
    assert error.value.code == code


def copy_publication(tmp_path: Path, variant: str = "full") -> Path:
    target = tmp_path / variant
    shutil.copytree(publication_dir(SHARED_ORG, "a", variant), target)
    return target


def edit_lines(
    directory: Path, name: str, change: Callable[[list[str]], list[str]]
) -> None:
    lines = [
        line.decode() for line in (directory / name).read_bytes().split(b"\n")[:-1]
    ]
    (directory / name).write_bytes(
        "".join(f"{line}\n" for line in change(lines)).encode()
    )


def resign(directory: Path) -> None:
    """Recompute every checksum, count and digest, so only the coherence checks can object."""
    manifest = Manifest.model_validate_json((directory / MANIFEST_FILE).read_bytes())
    artifacts = []
    for artifact in manifest.artifacts:
        content = (directory / artifact.path).read_bytes()
        lines = [line.decode() for line in content.split(b"\n")[:-1]]
        semantic_digest = sha256("\n".join(lines).encode())
        changes = {
            "sha256": sha256(content),
            "size": len(content),
            "records": len(lines) - 1,
        }
        artifacts.append(
            artifact.model_copy(update={**changes, "semantic_digest": semantic_digest})
        )
    descriptor = (directory / manifest.descriptor.path).read_bytes()
    entry = manifest.descriptor.model_copy(
        update={"sha256": sha256(descriptor), "size": len(descriptor)}
    )
    resigned = manifest.model_copy(
        update={
            "artifacts": tuple(artifacts),
            "descriptor": entry,
            "publication_digest": publication_digest(artifacts),
        }
    )
    (directory / MANIFEST_FILE).write_text(resigned.model_dump_json(indent=2) + "\n")


def canonical(record: object) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class TestFullVariant:
    view = open_view()

    def test_meta_reports_the_execution_context(self) -> None:
        meta = self.view.meta
        assert (meta.publication_id, meta.variant, meta.source) == (
            "shared-org-a",
            "full",
            "indexed",
        )
        assert (meta.evaluation_time, meta.complete) == (EVALUATION_TIME, True)
        assert meta.registry_version == self.view.schema().registry_version
        assert len(meta.publication_digest) == len(meta.descriptor_sha256) == 64
        assert [o.source for o in meta.observations] == ["git", "ldap", "github"]

    def test_entities_by_id_and_by_name(self) -> None:
        alpha = self.view.get("id:team-alpha")
        assert alpha is not None and (alpha.type, alpha.attributes["name"]) == (
            "team",
            "Alpha",
        )
        assert self.view.get("id:team-nobody") is None
        assert ids(self.view.find("team", "Beta")) == ["id:team-beta"]
        assert ids(self.view.entities("component", where={"kind": "system"})) == [
            "id:component-legacy-batch",
            "id:component-widget-api",
            "id:component-widget-ui",
        ]

    def test_two_roles_are_two_assignments_and_one_effective_member(self) -> None:
        links = self.view.related("id:team-beta", "role_holder")
        assert [(link.id, link.attributes["role"]) for link in links] == [
            ("ldap:bob", "manager"),
            ("ldap:bob", "team_lead"),
        ]
        assert ids(self.view.related("id:team-beta", "effective_member")) == [
            "ldap:bob"
        ]

    def test_a_filter_on_a_role_and_a_list_attribute(self) -> None:
        assert ids(
            self.view.related(
                "id:team-gamma", "role_holder", where={"role": "team_lead"}
            )
        ) == ["ldap:erin"]
        inputs = self.view.related(
            "id:component-widget-ui", "related_component", where={"types": "input"}
        )
        assert ids(inputs) == ["id:component-widget-api"]

    def test_relations_read_from_either_end(self) -> None:
        owners = self.view.related(
            "id:component-widget-api", "owns", direction=Direction.IN
        )
        assert ids(owners) == ["id:team-alpha", "id:team-beta"]
        assert ids(
            self.view.related("ldap:bob", "effective_member", direction="in")
        ) == [
            "id:team-beta",
            "id:team-eng-everyone",
        ]

    def test_closure_over_parent(self) -> None:
        assert ids(self.view.descendants("id:org-engineering")) == [
            "id:team-alpha",
            "id:team-beta",
            "id:team-gamma",
        ]
        assert ids(self.view.ancestors("id:team-gamma")) == ["id:org-engineering"]

    def test_context_keeps_the_declaring_entity(self) -> None:
        rows = [
            (item.name, item.types, item.source.id)
            for item in self.view.context("id:team-gamma")
        ]
        assert rows == [
            ("Engineering handbook", ("operating_model",), "id:org-engineering"),
            ("Gamma tracker", ("work_tracking_process",), "id:team-gamma"),
        ]

    def test_check_agrees_with_related_over_the_independent_principals(self) -> None:
        """The fixture's own principal list, not the publication's, so an entity missing from both shows."""
        teams = [
            entity_id
            for entity_id, entity in FIXTURE.entities.items()
            if entity.type == "team"
        ]
        for relation in ("people_member", "role_holder", "effective_member"):
            for team in teams:
                related = set(ids(self.view.related(team, relation)))
                for principal in FIXTURE.principals:
                    if self.view.get(principal) is None:
                        raises(
                            ErrorCode.NOT_FOUND,
                            lambda: self.view.check(team, relation, principal),
                        )
                    else:
                        assert self.view.check(team, relation, principal) == (
                            principal in related
                        )

    def test_the_collided_external_is_unknown_rather_than_absent(self) -> None:
        """OCPCRT-1040: the external gh:9003 is lost in revision A, so asking about it cannot answer no."""
        raises(
            ErrorCode.NOT_FOUND,
            lambda: self.view.check("id:team-delta", "effective_member", "gh:9003"),
        )

    def test_unknown_entities_are_not_found(self) -> None:
        raises(
            ErrorCode.NOT_FOUND,
            lambda: self.view.related("id:team-nobody", "people_member"),
        )
        raises(
            ErrorCode.NOT_FOUND,
            lambda: self.view.check("id:team-alpha", "effective_member", "ldap:nobody"),
        )
        raises(ErrorCode.NOT_FOUND, lambda: self.view.context("id:team-nobody"))

    def test_unknown_elements_and_unfilterable_attributes_are_errors(self) -> None:
        raises(
            ErrorCode.UNKNOWN_ELEMENT,
            lambda: self.view.related("id:team-alpha", "reports_to"),
        )
        unfilterable = {"descriptions": "x"}
        raises(
            ErrorCode.NOT_FILTERABLE,
            lambda: self.view.related(
                "id:team-beta", "role_holder", where=unfilterable
            ),
        )

    def test_results_cannot_change_what_another_caller_reads(self) -> None:
        alpha = self.view.get("id:team-alpha")
        assert alpha is not None
        with pytest.raises(AttributeError):
            alpha.attributes["resolved_context"].clear()  # type: ignore[union-attr]
        link = self.view.related("id:team-beta", "role_holder")[0]
        with pytest.raises(TypeError):
            link.attributes["descriptions"] = ()  # type: ignore[index]
        schema = self.view.schema()
        schema.entity_types.clear()
        assert self.view.schema().entity_types
        assert len(self.view.context("id:team-alpha")) == 1


class TestPiiFreeVariant:
    view = open_view(variant="pii_free")

    def test_organizational_data_is_served(self) -> None:
        assert ids(self.view.related("id:team-gamma", "owns")) == [
            "id:component-widget-ui"
        ]
        assert self.view.get("gh:9001") is not None

    @pytest.mark.parametrize(
        "relation", ["people_member", "role_holder", "effective_member"]
    )
    def test_person_valued_relations_are_withheld_not_empty(
        self, relation: str
    ) -> None:
        assert self.view.status(relation) is ElementStatus.REDACTED
        raises(ErrorCode.REDACTED, lambda: self.view.related("id:team-alpha", relation))

    def test_a_person_is_out_of_scope_rather_than_absent(self) -> None:
        raises(ErrorCode.REDACTED, lambda: self.view.get("ldap:alice"))


def test_a_derived_relation_obeys_its_own_classification(tmp_path: Path) -> None:
    directory = copy_publication(tmp_path, "pii_free")
    descriptor = Descriptor.model_validate_json(
        (directory / "descriptor.json").read_bytes()
    )
    ancestor = descriptor.relations["ancestor"].model_copy(
        update={"privacy": "confidential", "variants": ("full",)}
    )
    stricter = descriptor.model_copy(
        update={"relations": {**descriptor.relations, "ancestor": ancestor}}
    )
    (directory / "descriptor.json").write_text(stricter.to_json())
    resign(directory)
    view = View.open(directory)
    assert view.status("ancestor") is ElementStatus.REDACTED
    raises(ErrorCode.REDACTED, lambda: view.descendants("id:org-engineering"))
    original = open_view(variant="pii_free").meta
    assert view.meta.publication_digest == original.publication_digest
    assert view.meta.descriptor_sha256 != original.descriptor_sha256


def mark_incomplete(directory: Path, source: str, *, statuses: bool = True) -> None:
    """Record an incomplete read of one source, and mark what depends on it, as a producer would."""
    manifest = json.loads((directory / MANIFEST_FILE).read_text())
    for observation in manifest["sources"]:
        if observation["source"] == source:
            observation["complete"] = False
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest))
    if statuses:
        descriptor = Descriptor.model_validate_json(
            (directory / "descriptor.json").read_bytes()
        )
        owners = {**descriptor.entity_types, **descriptor.relations}

        def downgrade(lines: list[str]) -> list[str]:
            header = json.loads(lines[0])
            for element, status in header["status"].items():
                owner = owners[element.partition(".")[0]]
                if status == "present" and source in owner.depends_on:
                    header["status"][element] = "incomplete"
            return [canonical(header), *lines[1:]]

        for artifact in manifest["artifacts"]:
            edit_lines(directory, artifact["path"], downgrade)
    resign(directory)


def test_an_incomplete_directory_leaves_other_answers_usable(tmp_path: Path) -> None:
    directory = copy_publication(tmp_path)
    mark_incomplete(directory, "ldap")
    view = View.open(directory)
    assert view.meta.complete is False
    assert view.status("people_member") is ElementStatus.INCOMPLETE
    assert view.status("effective_member") is ElementStatus.INCOMPLETE
    assert view.status("owns") is ElementStatus.PRESENT
    assert ids(view.related("id:component-widget-api", "owns", direction="in")) == [
        "id:team-alpha",
        "id:team-beta",
    ]
    assert ids(view.entities("component", where={"kind": "system"}))
    assert view.get("id:component-nobody") is None
    assert view.check("id:team-alpha", "people_member", "ldap:alice") is True
    raises(
        ErrorCode.INCOMPLETE,
        lambda: view.check("id:team-alpha", "people_member", "ldap:bob"),
    )
    raises(ErrorCode.INCOMPLETE, lambda: view.related("id:team-alpha", "people_member"))
    raises(ErrorCode.INCOMPLETE, lambda: view.get("ldap:nobody"))
    raises(ErrorCode.INCOMPLETE, lambda: view.entities("employee"))


def test_an_incomplete_read_must_show_in_the_statuses(tmp_path: Path) -> None:
    directory = copy_publication(tmp_path)
    mark_incomplete(directory, "ldap", statuses=False)
    raises(ErrorCode.INTEGRITY, lambda: View.open(directory))


def test_an_unknown_data_source_is_refused(tmp_path: Path) -> None:
    directory = copy_publication(tmp_path)
    manifest = json.loads((directory / MANIFEST_FILE).read_text())
    manifest["sources"][0]["source"] = "svn"
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest))
    raises(ErrorCode.INTEGRITY, lambda: View.open(directory))


def test_one_publication_serves_views_at_different_times() -> None:
    publication = Publication.load(publication_dir(SHARED_ORG, "a", "full"))
    june, july = datetime(2026, 6, 30, tzinfo=UTC), datetime(2026, 7, 1, tzinfo=UTC)
    assert publication.view(june).meta.evaluation_time == june
    assert publication.view(july).meta.evaluation_time == july
    now = publication.view().meta.evaluation_time
    assert now.tzinfo is UTC and now > july


def test_a_description_with_a_unicode_line_separator_loads(tmp_path: Path) -> None:
    directory = copy_publication(tmp_path)

    def separate(lines: list[str]) -> list[str]:
        records = [json.loads(line) for line in lines]
        for record in records:
            if isinstance(record, dict) and record.get("id") == "id:team-alpha":
                record["attrs"]["description"] = SEPARATED
        return [canonical(record) for record in records]

    edit_lines(directory, "core.jsonl", separate)
    resign(directory)
    alpha = View.open(directory).get("id:team-alpha")
    assert alpha is not None and alpha.attributes["description"] == SEPARATED


def duplicate_first_entity(lines: list[str]) -> list[str]:
    return [lines[0], lines[1], *lines[1:]]


def duplicate_last_assignment(lines: list[str]) -> list[str]:
    return [*lines, lines[-1]]


def header_field(field: str, value: object) -> Callable[[list[str]], list[str]]:
    def change(lines: list[str]) -> list[str]:
        header = json.loads(lines[0])
        header[field] = value
        return [canonical(header), *lines[1:]]

    return change


def redact_employees(lines: list[str]) -> list[str]:
    header = json.loads(lines[0])
    header["status"]["employee"] = "redacted"
    return [canonical(header), *lines[1:]]


@pytest.mark.parametrize(
    ("name", "change"),
    [
        pytest.param("people.jsonl", duplicate_first_entity, id="duplicate-entity"),
        pytest.param(
            "people.jsonl", duplicate_last_assignment, id="duplicate-assignment"
        ),
        pytest.param(
            "people.jsonl",
            header_field("primitive_version", 999),
            id="header-primitive-version",
        ),
        pytest.param(
            "people.jsonl",
            header_field("registry_version", "9.0.0"),
            id="header-registry-version",
        ),
        pytest.param(
            "people.jsonl", header_field("variant", "pii_free"), id="header-variant"
        ),
        pytest.param(
            "people.jsonl", redact_employees, id="rows-under-a-redacted-status"
        ),
    ],
)
def test_self_consistent_but_incoherent_files_are_refused(
    tmp_path: Path, name: str, change: Callable[[list[str]], list[str]]
) -> None:
    directory = copy_publication(tmp_path)
    edit_lines(directory, name, change)
    resign(directory)
    raises(ErrorCode.INTEGRITY, lambda: View.open(directory))


def test_a_descriptor_that_disagrees_with_its_manifest_is_refused(
    tmp_path: Path,
) -> None:
    directory = copy_publication(tmp_path)
    descriptor = json.loads((directory / "descriptor.json").read_text())
    descriptor["registry_version"] = "9.0.0"
    (directory / "descriptor.json").write_text(json.dumps(descriptor))
    resign(directory)
    raises(ErrorCode.INTEGRITY, lambda: View.open(directory))


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda manifest: manifest["artifacts"].pop(), id="missing-dataset"
        ),
        pytest.param(
            lambda manifest: manifest["artifacts"][0].update(path="../core.jsonl"),
            id="path-outside",
        ),
        pytest.param(
            lambda manifest: manifest["descriptor"].update(path="/etc/passwd"),
            id="absolute-path",
        ),
    ],
)
def test_a_manifest_must_describe_its_own_directory(
    tmp_path: Path, change: Callable[[dict], object]
) -> None:
    directory = copy_publication(tmp_path)
    manifest = json.loads((directory / MANIFEST_FILE).read_text())
    change(manifest)
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest))
    raises(ErrorCode.INTEGRITY, lambda: View.open(directory))


def test_a_changed_byte_fails_verification(tmp_path: Path) -> None:
    directory = copy_publication(tmp_path)
    core = directory / "core.jsonl"
    core.write_text(core.read_text().replace("Alpha", "Alfa"))
    raises(ErrorCode.INTEGRITY, lambda: View.open(directory))


def test_a_newer_primitive_version_is_refused(tmp_path: Path) -> None:
    directory = copy_publication(tmp_path)
    manifest = json.loads((directory / MANIFEST_FILE).read_text())
    manifest["primitive_version"] = 2
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest))
    raises(ErrorCode.INCOMPATIBLE_PUBLICATION, lambda: View.open(directory))


def edit_alpha(change: Callable[[dict], None]) -> Callable[[list[str]], list[str]]:
    """Change team Alpha's record in a core dataset, keeping every other line."""

    def apply(lines: list[str]) -> list[str]:
        records = [json.loads(line) for line in lines]
        for record in records:
            if isinstance(record, dict) and record.get("id") == "id:team-alpha":
                change(record["attrs"])
        return [canonical(record) for record in records]

    return apply


def unlock_team_descriptions(lines: list[str]) -> list[str]:
    header = json.loads(lines[0])
    header["status"]["team.description"] = "present"
    edited = edit_alpha(
        lambda attrs: attrs.update(description="Synthetic restricted value")
    )(lines[1:])
    return [canonical(header), *edited]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            edit_alpha(
                lambda attrs: attrs["resolved_context"][0].update(
                    description="Synthetic restricted value"
                )
            ),
            id="withheld-nested-field",
        ),
        pytest.param(
            unlock_team_descriptions, id="status-unlocks-a-withheld-attribute"
        ),
        pytest.param(
            edit_alpha(
                lambda attrs: attrs["resolved_context"][0].update(source="ldap:alice")
            ),
            id="reference-to-an-entity-not-carried",
        ),
        pytest.param(
            edit_alpha(
                lambda attrs: attrs["resolved_context"][0].update(types=["not_a_code"])
            ),
            id="unknown-code",
        ),
    ],
)
def test_a_pii_free_publication_cannot_carry_what_its_descriptor_withholds(
    tmp_path: Path, change: Callable[[list[str]], list[str]]
) -> None:
    """Simulated producer mistakes, re-signed so only the descriptor checks can object."""
    directory = copy_publication(tmp_path, "pii_free")
    edit_lines(directory, "core.jsonl", change)
    resign(directory)
    raises(ErrorCode.INTEGRITY, lambda: View.open(directory))
