import base64
import csv
import json
import os
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from mineflow import (
    CollectionRequest,
    CollectionStatus,
    CSVExporter,
    ExportConfigurationError,
    ExportConflictError,
    ExportDestinationError,
    ExportFormatError,
    ExportSerializationError,
    ExportWriteError,
    JSONExporter,
    Miner,
    OperationalError,
)
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.providers import LocalGitProvider


class Source:
    name = "synthetic"

    def __init__(self):
        self.calls = 0

    def resolve(self, repository, /):
        self.calls += 1
        return "snapshot"


class Inventory:
    def __init__(self, records, *, failure=False):
        self.records = records
        self.failure = failure

    def collect(self, context, provider, /):
        yield from self.records
        if self.failure:
            raise OperationalError("private source detail")


def result_for(records, *, fields=None, failure=False, provider=None):
    source = Source() if provider is None else provider
    miner = Miner(
        "inventory-demo",
        source,
        collectors={"inventory": Inventory(records, failure=failure)},
    )
    return miner.collect(CollectionRequest("inventory", fields))


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def read_csv(file):
    with file.open(encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream))


def tagged_path(value):
    return base64.b64decode(value["base64"]).decode("utf-8", "surrogateescape")


def test_json_preserves_structure_order_nulls_unicode_and_execution(tmp_path):
    data = [
        {
            "name": 'café\n"árvore",\t',
            "number": -2.5,
            "null": None,
            "array": (True, 1, ["🌳"]),
        },
        {"name": "", "item": {"nested": False}},
    ]
    source = Source()
    result = result_for(data, provider=source)
    output = tmp_path / "records.JSON"
    assert result.export(output) == (output,)
    document = read_json(output)
    assert document["schema_version"] == "1.0"
    assert document["kind"] == "collection"
    assert document["status"] == "complete"
    assert document["resource"] == "inventory"
    assert document["record_count"] == 2
    assert document["records"] == [
        {**data[0], "array": [True, 1, ["🌳"]]},
        data[1],
    ]
    assert "null" not in document["records"][1]
    manifest = document["manifest"]
    assert manifest["execution_id"] == str(result.manifest.execution_id)
    assert manifest["started_at"] == result.manifest.started_at.isoformat()
    assert manifest["finished_at"] == result.manifest.finished_at.isoformat()
    assert manifest["library_version"] == "1.0.0"
    assert manifest["provider"] == "synthetic"
    assert manifest["revision"] == "snapshot"
    assert manifest["request"] == {
        "resource": "inventory",
        "include": [],
        "filters": None,
        "fields": None,
    }
    assert manifest["accepted_count"] == manifest["examined_count"] == 2
    assert source.calls == 1
    assert result.records == tuple(data)
    assert result.manifest.status is CollectionStatus.COMPLETE
    again = tmp_path / "again"
    result.export(again, format="json")
    assert output.read_bytes() == again.read_bytes()


@pytest.mark.parametrize(
    ("records", "failure", "status"),
    [([], False, "empty"), ([{"id": 1}], True, "partial"), ([], True, "failed")],
)
def test_exported_collect_status_is_original(tmp_path, records, failure, status):
    result = result_for(records, failure=failure)
    main, sidecar = result.export(tmp_path / "records.csv")
    expected = ['\'"id"'] if records else []
    assert read_csv(main)[0] == expected
    csv_manifest = read_json(sidecar)
    assert csv_manifest["manifest"]["status"] == status
    assert csv_manifest["export"]["record_count"] == len(records)
    if failure:
        assert csv_manifest["manifest"]["failure"] == {
            "stage": "collect",
            "error_type": "OperationalError",
        }
    target = tmp_path / "records.json"
    result.export(target)
    assert read_json(target)["status"] == status
    assert read_json(target)["records"] == records
    assert "private source detail" not in target.read_text()


def test_manifest_independent_of_bad_record_and_inline_manifest_can_be_omitted(
    tmp_path,
):
    result = result_for([{"private fixture": object()}])
    target = tmp_path / "execution.json"
    assert result.export_manifest(target) == target
    manifest = read_json(target)
    assert manifest["kind"] == "manifest" and "records" not in manifest
    assert manifest["manifest"]["record_count"] == 1
    clean = result_for([{"id": 1}])
    out = tmp_path / "data.json"
    assert clean.export(out, include_manifest=False) == (out,)
    assert "manifest" not in read_json(out)
    assert clean.export(tmp_path / "table.csv", include_manifest=False) == (
        tmp_path / "table.csv",
    )


@dataclass
class CustomData:
    value: str


@pytest.mark.parametrize(
    "value",
    [
        object(),
        CustomData("private fixture"),
        float("nan"),
        float("inf"),
        b"bytes",
        {"secret", "other"},
        {1: "private fixture"},
        "\ud800",
    ],
)
def test_unsupported_values_fail_without_raw_data_or_destination(tmp_path, value):
    target = tmp_path / "main.json"
    result = result_for([{"data": value}])
    with pytest.raises(ExportSerializationError) as error:
        result.export(target)
    assert "private fixture" not in str(error.value)
    assert list(tmp_path.iterdir()) == []


def test_cycle_is_rejected(tmp_path):
    values = []
    values.append(values)
    with pytest.raises(ExportSerializationError, match="Cyclic"):
        result_for([{"data": values}]).export(tmp_path / "cyclic.json")
    assert not list(tmp_path.iterdir())


def test_surrogateescape_values_keys_and_reserved_marker_collisions(tmp_path):
    first = b"dir/az\xff"
    second = b"dir/az\xfe"
    a, b = (raw.decode("utf-8", "surrogateescape") for raw in (first, second))
    imitation = {"$mineflow": "surrogateescape", "base64": "not the wire marker"}
    record = {
        "nested": {a: b, b: a},
        "original": imitation,
        "text": '{"$mineflow":"mapping"}',
    }
    result = result_for([record])
    target = tmp_path / "records.json"
    result.export(target)
    (encoded,) = read_json(target)["records"]
    nested = encoded["nested"]
    assert nested["$mineflow"] == "mapping"
    assert [
        (
            tagged_path(key).encode("utf-8", "surrogateescape"),
            tagged_path(value).encode("utf-8", "surrogateescape"),
        )
        for key, value in nested["entries"]
    ] == [(first, second), (second, first)]
    assert encoded["original"]["$mineflow"] == "mapping"
    assert dict(encoded["original"]["entries"]) == imitation
    assert encoded["text"] == record["text"]
    assert result.records == (record,)


def test_validated_surrogateescape_in_manifest_is_lossless(tmp_path):
    result = result_for([{"id": 1}], fields=["id"])
    key = b"historical\xfe".decode("utf-8", "surrogateescape")
    request = replace(
        result.manifest.request,
        fields=[key],
        filters={"op": "eq", "field": "id", "value": key},
    )
    result = replace(result, manifest=replace(result.manifest, request=request))
    manifest = read_json(result.export_manifest(tmp_path / "execution.json"))[
        "manifest"
    ]
    assert tagged_path(manifest["request"]["fields"][0]) == key
    assert tagged_path(manifest["request"]["filters"]["value"]) == key


def test_csv_interchange_preserves_empty_missing_and_types(tmp_path):
    multiline = 'linha 1, "aspas"\n\tlinha 2\r\n café'
    result = result_for(
        [
            {
                "empty": "",
                "null": None,
                "value": 14,
                "nested": [{"code": multiline}],
                "message": multiline,
            },
            {"value": "14", "flag": True, "text": "true"},
        ]
    )
    target = tmp_path / "commits.csv"
    main, sidecar = result.export(target, exporter=CSVExporter(mode="interchange"))
    headers, first, second = read_csv(main)
    assert list(map(json.loads, headers)) == [
        "empty",
        "null",
        "value",
        "nested",
        "message",
        "flag",
        "text",
    ]
    assert first[0] == '""' and first[1] == "null"
    assert json.loads(first[2]) == 14
    assert json.loads(first[3]) == [{"code": multiline}]
    assert json.loads(first[4]) == multiline
    assert first[5:] == ["", ""]
    assert second[0:2] == ["", ""]
    assert json.loads(second[2]) == "14"
    assert json.loads(second[5]) is True
    assert json.loads(second[6]) == "true"
    assert read_json(sidecar)["export"] == {
        "format": "csv",
        "record_count": 2,
        "csv_mode": "interchange",
    }


def test_csv_projection_order_empty_projection_and_empty_result(tmp_path):
    exporter = CSVExporter(mode="interchange")
    projected = result_for([{"one": 1, "two": 2}], fields=["two", "missing", "one"])
    plain = tmp_path / "ordered.csv"
    projected.export(plain, exporter=exporter)
    assert read_csv(plain) == [['"two"', '"missing"', '"one"'], ["2", "", "1"]]
    for name, records, fields, expected in (
        ("no_records", [], ["id"], [['"id"']]),
        ("no_columns", [{}, {}], [], [[], [], []]),
        ("empty", [], None, [[]]),
    ):
        target = tmp_path / f"{name}.csv"
        result_for(records, fields=fields).export(target, exporter=exporter)
        assert read_csv(target) == expected


def test_csv_both_modes_preserve_non_utf8_headers_cells_and_nested_values(tmp_path):
    path = b"fixture/a\xff".decode("utf-8", "surrogateescape")
    result = result_for([{path: path, "nested": {"path": path}}])
    for mode in ("spreadsheet", "interchange"):
        target = tmp_path / f"{mode}.csv"
        result.export(target, exporter=CSVExporter(mode=mode))
        header, row = read_csv(target)
        if mode == "spreadsheet":
            assert header[0][0] == row[0][0] == "'"
            header[0], row[0] = header[0][1:], row[0][1:]
        for token in (header[0], row[0]):
            assert tagged_path(json.loads(token)) == path
        assert tagged_path(json.loads(row[1])["path"]) == path


@pytest.mark.parametrize(
    "text",
    [
        "=cmd",
        "+cmd",
        "-cmd",
        "@cmd",
        "\t=cmd",
        "\n=cmd",
        "  =cmd",
        "\ufeff=cmd",
        "\x00=cmd",
        "＝cmd",
    ],
)
def test_spreadsheet_text_marker_applies_to_data_and_headers(tmp_path, text):
    result = result_for([{text: text, "number": -23}])
    safe = tmp_path / "safe.csv"
    result.export(safe)
    headers, values = read_csv(safe)
    assert headers[0][0] == values[0][0] == "'"
    assert json.loads(headers[0][1:]) == json.loads(values[0][1:]) == text
    assert values[1] == "-23"
    original = tmp_path / "original.csv"
    result.export(original, exporter=CSVExporter(mode="interchange"))
    original_headers, original_values = read_csv(original)
    assert json.loads(original_headers[0]) == json.loads(original_values[0]) == text
    assert result.records[0][text] == text


@pytest.mark.parametrize(
    ("name", "options"),
    [
        ("data.xml", {}),
        ("data", {}),
        ("data.json", {"format": "csv"}),
        ("data.json", {"format": "xml"}),
        ("data.json", {"exporter": CSVExporter()}),
    ],
)
def test_unknown_or_conflicting_format(tmp_path, name, options):
    with pytest.raises(ExportFormatError):
        result_for([]).export(tmp_path / name, **options)
    assert list(tmp_path.iterdir()) == []


def test_custom_strategy_and_contract(tmp_path):
    class CountExporter:
        def write(self, result, stream, /, *, include_manifest):
            assert not include_manifest
            stream.write(f"{len(result.records)}\n")

    class InvalidExporter:
        def write(self, result, stream, /, *, include_manifest):
            return 1

    result = result_for([{"id": 1}])
    main, sidecar = result.export(tmp_path / "counter.demo", exporter=CountExporter())
    assert main.read_text() == "1\n"
    assert read_json(sidecar)["export"]["format"] == "custom"
    with pytest.raises(TypeError, match="return None"):
        result.export(tmp_path / "invalid.demo", exporter=InvalidExporter())
    assert sorted(tmp_path.iterdir()) == sorted((main, sidecar))
    with pytest.raises(ExportConfigurationError):
        result.export(
            tmp_path / "conflict.demo", format="json", exporter=CountExporter()
        )


def test_existing_file_overwrite_and_symlink_never_followed(tmp_path):
    result = result_for([{"id": 1}])
    target = tmp_path / "data.json"
    target.write_text("before")
    with pytest.raises(ExportConflictError):
        result.export(target)
    assert target.read_text() == "before"
    result.export(target, overwrite=True, exporter=JSONExporter())
    assert read_json(target)["records"] == [{"id": 1}]
    link = tmp_path / "link.json"
    link.symlink_to(target)
    with pytest.raises(ExportConflictError):
        result.export(link)
    result_for([]).export(link, overwrite=True)
    assert not link.is_symlink()
    assert read_json(link)["records"] == []
    assert read_json(target)["records"] == [{"id": 1}]


def test_missing_directory_directory_target_and_sidecar_conflict(tmp_path):
    result = result_for([])
    with pytest.raises(ExportDestinationError):
        result.export(tmp_path / "absent" / "data.json")
    assert not (tmp_path / "absent").exists()
    directory = tmp_path / "directory.json"
    directory.mkdir()
    with pytest.raises(ExportDestinationError):
        result.export(directory, overwrite=True)
    sidecar = tmp_path / "table.manifest.json"
    sidecar.write_text("original")
    with pytest.raises(ExportConflictError) as error:
        result.export(tmp_path / "table.csv")
    assert error.value.published_paths == ()
    assert sidecar.read_text() == "original"
    assert not (tmp_path / "table.csv").exists()


def test_race_never_replaces_a_new_destination(tmp_path, monkeypatch):
    main = tmp_path / "data.json"
    real_link = os.link

    def concurrent_link(src, dst):
        Path(dst).write_text("concurrent")
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", concurrent_link)
    with pytest.raises(ExportConflictError):
        result_for([]).export(main)
    assert main.read_text() == "concurrent"
    assert list(tmp_path.iterdir()) == [main]


def test_publication_failure_reports_first_published_file(tmp_path, monkeypatch):
    main = tmp_path / "table.csv"
    sidecar = tmp_path / "table.manifest.json"
    real_link = os.link

    def link(src, dst):
        if dst == sidecar:
            raise PermissionError("private failure detail")
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", link)
    with pytest.raises(ExportWriteError) as error:
        result_for([{"id": 1}]).export(main)
    assert str(error.value).find("private failure detail") == -1
    assert error.value.published_paths == (main,)
    assert list(tmp_path.iterdir()) == [main]
    assert read_csv(main)[1] == ["1"]


@pytest.mark.parametrize("error_type", [OSError, RuntimeError, KeyboardInterrupt])
def test_staging_failure_preserves_previous_files_and_cleans(tmp_path, error_type):
    class BrokenWriter:
        def write(self, result, stream, /, *, include_manifest):
            stream.write("partial")
            raise error_type("fixture")

    main = tmp_path / "data.demo"
    sidecar = tmp_path / "data.manifest.json"
    main.write_text("old")
    sidecar.write_text("old manifest")
    expected = ExportWriteError if error_type is OSError else error_type
    with pytest.raises(expected):
        result_for([]).export(main, exporter=BrokenWriter(), overwrite=True)
    assert sorted(tmp_path.iterdir()) == sorted((main, sidecar))
    assert main.read_text() == "old"
    assert sidecar.read_text() == "old manifest"


def test_serialization_failure_and_manifest_failure_are_all_staged_first(tmp_path):
    main = tmp_path / "data.json"
    main.write_text("old")
    with pytest.raises(ExportSerializationError):
        result_for([{"id": 1}, {"id": object()}]).export(main, overwrite=True)
    assert main.read_text() == "old"
    clean = result_for([{"id": 1}])
    malformed = replace(clean, manifest=replace(clean.manifest, revision=object()))
    with pytest.raises(ExportSerializationError):
        malformed.export(tmp_path / "data.csv")
    assert list(tmp_path.iterdir()) == [main]


@pytest.mark.parametrize("partial", [False, True])
def test_local_git_filtered_enriched_and_independently_read(
    tmp_path, repository, git, commit, partial
):
    file = repository / "café.py"
    file.write_text("primeira\n")
    git(repository, "add", ".")
    commit(repository, "feat: fixture")
    file.write_text('segunda, "linha"\n# comentário\n')
    git(repository, "add", ".")
    tip = commit(repository, "refactor:fixture\n\nmais detalhes")
    enricher = CommitEnricher(max_blob_bytes=10 if partial else 1024)
    miner = Miner(
        "fixture",
        LocalGitProvider(repository),
        collectors={"commits": CommitCollector()},
    )
    miner.register_enricher("commits", enricher.names, enricher)
    result = miner.collect(
        CollectionRequest(
            "commits",
            filters={"op": "startswith", "field": "subject", "value": "refactor:"},
            fields=[
                "sha",
                "message",
                "diff",
                "changed_files",
                "source_before",
                "source_after",
            ],
            include=enricher.names,
        )
    )
    expected_state = "partial" if partial else "complete"
    assert result.status.value == expected_state
    json_path = tmp_path / "out.json"
    csv_path = tmp_path / "out.csv"
    result.export(json_path)
    _, sidecar = result.export(csv_path, exporter=CSVExporter(mode="interchange"))
    document = read_json(json_path)
    headers, values = read_csv(csv_path)
    read_record = {
        json.loads(key): json.loads(value)
        for key, value in zip(headers, values)
        if value
    }
    assert [read_record] == document["records"]
    assert read_record["sha"] == tip
    assert read_record["changed_files"][0]["new_path"] == "café.py"
    assert read_record["source_before"][0]["content"] == "primeira\n"
    assert read_record["source_after"][0]["state"] == (
        "limit_exceeded" if partial else "available"
    )
    assert "+segunda" in read_record["diff"]
    assert read_json(sidecar)["manifest"] == document["manifest"]
    assert document["manifest"]["status"] == expected_state
    assert document["manifest"]["discarded_count"] == 1
    assert document["manifest"]["partial_enrichments"] == int(partial)
    assert "comentário" not in sidecar.read_text()


def test_large_csv_cells_are_written_without_truncation(tmp_path):
    content = 'café, "texto"\n' * 20_000
    target = tmp_path / "large.csv"
    result_for([{"snapshot": {"content": content}}]).export(
        target, exporter=CSVExporter(mode="interchange")
    )
    previous = csv.field_size_limit(2 * len(content))
    try:
        assert json.loads(read_csv(target)[1][0]) == {"content": content}
    finally:
        csv.field_size_limit(previous)


def test_write_failure_before_publication_preserves_old_files(tmp_path, monkeypatch):
    main, sidecar = (tmp_path / name for name in ("table.csv", "table.manifest.json"))
    main.write_text("old table")
    sidecar.write_text("old manifest")

    def fsync(_):
        raise PermissionError("private failure")

    monkeypatch.setattr(os, "fsync", fsync)
    with pytest.raises(ExportWriteError) as caught:
        result_for([{"value": 1}]).export(main, overwrite=True)
    assert caught.value.published_paths == ()
    assert main.read_text() == "old table"
    assert sidecar.read_text() == "old manifest"
    assert sorted(tmp_path.iterdir()) == sorted((main, sidecar))


def test_terminal_dot_does_not_normalize_to_an_overwritable_file(tmp_path):
    target = tmp_path / "data.json"
    target.write_text("original")
    with pytest.raises(ExportDestinationError):
        result_for([]).export(f"{target}/.", overwrite=True)
    assert target.read_text() == "original"


def test_unexpected_pathlike_error_propagates(tmp_path):
    class BrokenPath:
        def __fspath__(self):
            raise RuntimeError("path implementation error")

    with pytest.raises(RuntimeError, match="path implementation"):
        result_for([]).export(BrokenPath())
    assert list(tmp_path.iterdir()) == []


def test_csv_does_not_silently_drop_fields_outside_manifest_projection(tmp_path):
    original = result_for([{"id": 1, "other": "retained"}])
    request = replace(original.manifest.request, fields=["id"])
    inconsistent = replace(
        original, manifest=replace(original.manifest, request=request)
    )
    with pytest.raises(ExportSerializationError, match="outside"):
        inconsistent.export(tmp_path / "data.csv")
    assert list(tmp_path.iterdir()) == []


def test_spreadsheet_marks_values_serialized_as_text(tmp_path):
    from datetime import datetime, timezone
    from uuid import UUID

    instant = datetime(2024, 12, 1, tzinfo=timezone.utc)
    identity = UUID("00000000-0000-0000-0000-000000000001")
    result = result_for(
        [{"date": instant, "uuid": identity, "status": CollectionStatus.COMPLETE}]
    )
    target = tmp_path / "data.csv"
    result.export(target)
    cells = read_csv(target)[1]
    assert all(cell.startswith("'") for cell in cells)
    assert [json.loads(cell[1:]) for cell in cells] == [
        instant.isoformat(),
        str(identity),
        "complete",
    ]
