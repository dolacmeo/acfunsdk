# coding=utf-8
"""Saver 数据契约：JSON Schema 与 fixture 校验。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "docs" / "saver-contract" / "schemas"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "saver_contract"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _validator(name: str) -> Draft202012Validator:
    schema = _load(SCHEMA_DIR / name)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


@pytest.mark.parametrize(
    "schema_name, fixture_name",
    [
        ("index.schema.json", "index.json"),
        ("shard.schema.json", "shard-video.json"),
        ("shard.schema.json", "shard-empty.json"),
        ("detail-video.schema.json", "detail-video.json"),
        ("detail-video.schema.json", "detail-video-partial.json"),
        ("detail-bangumi.schema.json", "detail-bangumi.json"),
        ("detail-article.schema.json", "detail-article.json"),
        ("detail-moment.schema.json", "detail-moment.json"),
        ("detail-live.schema.json", "detail-live.json"),
        ("detail-live.schema.json", "detail-live-empty.json"),
        ("detail-member.schema.json", "detail-member.json"),
        ("detail-member.schema.json", "detail-member-empty.json"),
        ("comments.schema.json", "comments.json"),
        ("danmaku.schema.json", "danmaku.json"),
        ("scenes.schema.json", "scenes.json"),
    ],
)
def test_contract_fixtures_are_valid(schema_name, fixture_name):
    validator = _validator(schema_name)
    fixture = _load(FIXTURE_DIR / fixture_name)
    errors = sorted(validator.iter_errors(fixture), key=lambda e: list(e.path))
    assert not errors, [f"{list(e.path)}: {e.message}" for e in errors]


@pytest.mark.parametrize(
    "schema_name, fixture_name",
    [
        ("detail-video.schema.json", "invalid-detail-video.json"),
        ("comments.schema.json", "invalid-comment.json"),
    ],
)
def test_contract_invalid_fixtures_rejected(schema_name, fixture_name):
    validator = _validator(schema_name)
    fixture = _load(FIXTURE_DIR / fixture_name)
    with pytest.raises(ValidationError):
        validator.validate(fixture)


def test_contract_files_exist():
    for name in ("index", "shard", "detail-video", "detail-bangumi", "detail-article",
                 "detail-moment", "detail-live", "detail-member", "comments", "danmaku", "scenes"):
        assert (SCHEMA_DIR / f"{name}.schema.json").is_file()
    assert (ROOT / "docs" / "saver-data-contract.md").is_file()
