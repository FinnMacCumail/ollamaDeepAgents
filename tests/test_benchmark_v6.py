"""Unit tests for netbox-benchmark-v6: schema, validator, loader, builder helpers.

Everything here runs on SYNTHETIC rows -- no NetBox, no real names. The live
build is exercised by `scripts.benchmark_v6.build --dry-run` against the
imported instance, not by the unit suite.
"""

from __future__ import annotations

import json
import random

import pytest

from scripts.benchmark_v6 import archetypes as A
from scripts.benchmark_v6.client import GroundTruthError, ReadOnlyNetBox
from tests.eval import dataset_v6 as D


def _ex(**over) -> D.BenchmarkExampleV6:
    base = dict(
        question="How many devices are recorded at site Alpha Hall? Include every device status and report a single number.",
        expected_entities=(),
        reference_answer="ANSWER: 12 devices.\nACCEPTABLE VARIANTS: twelve.\nCONTRADICTIONS: any other total.",
        category="site-device-count", difficulty="simple", island="unscoped", answer_type="count",
        domain="dcim", source_query="/api/dcim/devices/?site_id=1 -> count 12", anchor="set",
    )
    base.update(over)
    return D.BenchmarkExampleV6(**base)


# -- schema round trip ------------------------------------------------------
def test_json_round_trip_keeps_every_field():
    ex = _ex(expected_entities=("rack-a01",), forbidden_entities=("rack-zz",), archetype="s_x", twin_of="y",
             recompute_on_reseed=True)
    again = D.BenchmarkExampleV6.from_json(json.loads(json.dumps(ex.to_json())))
    assert again == ex


def test_reference_output_and_metadata_carry_the_v6_fields():
    ex = _ex(archetype="s_x", twin_of="y")
    assert ex.to_metadata()["archetype"] == "s_x"
    assert ex.to_metadata()["twin_of"] == "y"
    assert ex.to_metadata()["tool_call_budget"] == 3
    assert set(ex.to_reference_output()) >= {"expected_entities", "reference_answer", "difficulty", "island"}


# -- validator: v5's rules still bite ---------------------------------------
def test_entity_must_be_substring_of_reference():
    errs, _ = D.validate_examples([_ex(expected_entities=("not-there",))])
    assert any("NOT a substring" in e for e in errs)


def test_entity_in_question_is_rejected():
    errs, _ = D.validate_examples([_ex(expected_entities=("Alpha Hall",),
                                       reference_answer="ANSWER: Alpha Hall has 12.\nCONTRADICTIONS: x")])
    assert any("also appears in the QUESTION" in e for e in errs)


def test_bare_number_entity_rejected_but_ip_allowed():
    errs, _ = D.validate_examples([_ex(expected_entities=("12",), reference_answer="ANSWER: 12 devices.\nCONTRADICTIONS: x")])
    assert any("bare number" in e for e in errs)
    errs, _ = D.validate_examples([_ex(expected_entities=("192.0.2.35/24",),
                                       reference_answer="ANSWER: 192.0.2.35/24 is it.\nCONTRADICTIONS: x")])
    assert not any("bare number" in e for e in errs)


def test_absence_item_with_entities_is_an_error_and_twin_is_expected():
    errs, warns = D.validate_examples([_ex(answer_type="absence", expected_entities=("rack-a01",),
                                           reference_answer="ANSWER: None. rack-a01.\nCONTRADICTIONS: x")])
    assert any("absence item carries expected_entities" in e for e in errs)
    _, warns = D.validate_examples([_ex(answer_type="absence", forbidden_entities=("rack-a01",))])
    assert any("without a twin" in w for w in warns)


def test_duplicate_question_is_an_error():
    errs, _ = D.validate_examples([_ex(), _ex(category="other")])
    assert any("duplicate question" in e for e in errs)


def test_temporal_and_sensitive_phrases_are_rejected():
    errs, _ = D.validate_examples([_ex(question="Which devices changed recently at site Alpha Hall?")])
    assert any("relative-time" in e for e in errs)
    errs, _ = D.validate_examples([_ex(reference_answer="ANSWER: the lock combination is 1234.\nCONTRADICTIONS: x")])
    assert any("sensitive term" in e for e in errs)


def test_composition_report_flags_missing_island_tier_cells():
    rep = D.composition_report([_ex()])
    assert "MISSING" in rep
    assert "off-target" in rep


# -- loader -------------------------------------------------------------------
def test_loader_reads_bundle_and_checks_provenance(tmp_path, monkeypatch):
    bundle = {"dataset": D.DATASET_NAME_V6,
              "provenance": {"netbox_url": "http://localhost:8001", "netbox_version": "4.3.3"},
              "examples": [_ex().to_json()]}
    p = tmp_path / "v6.json"
    p.write_text(json.dumps(bundle))
    monkeypatch.setenv("BENCHMARK_V6_PATH", str(p))
    exs = D.load_examples()
    assert len(exs) == 1 and exs[0].category == "site-device-count"
    assert D.check_provenance(bundle, "http://localhost:8001/", "4.3.3") == []
    assert D.check_provenance(bundle, "http://localhost:8000", "4.3.3")
    assert D.check_provenance(bundle, "http://localhost:8001", "4.4.0")


def test_loader_missing_file_message_names_the_builder(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCHMARK_V6_PATH", str(tmp_path / "nope.json"))
    with pytest.raises(FileNotFoundError, match="scripts.benchmark_v6.build"):
        D.load_examples()


# -- client guards ------------------------------------------------------------
def test_client_refuses_the_demo_instance():
    with pytest.raises(GroundTruthError, match="8000"):
        ReadOnlyNetBox("http://localhost:8000", "x")


def test_client_count_refuses_a_filter_that_did_not_narrow(monkeypatch):
    nb = ReadOnlyNetBox("http://localhost:8001", "x")
    monkeypatch.setattr(nb, "_get", lambda path, params: {"count": 141, "results": [], "next": None})
    assert nb.count("/api/dcim/devices/") == 141          # unscoped: fine
    with pytest.raises(GroundTruthError, match="did not narrow"):
        nb.count("/api/dcim/devices/", {"has_primary_ip": "no"})


def test_client_strips_lock_combinations_and_comments(monkeypatch):
    nb = ReadOnlyNetBox("http://localhost:8001", "x")
    rows = [{"id": 1, "custom_fields": {"combination_key": "1234", "source_id": 9}, "comments": "free text"}]
    monkeypatch.setattr(nb, "_get", lambda path, params: {"count": 1, "results": rows, "next": None})
    out = nb.list("/api/dcim/racks/", must_narrow=False)
    assert "combination_key" not in out[0]["custom_fields"]
    assert out[0]["comments"] is True


# -- archetype helpers on synthetic rows ----------------------------------------
def test_ents_filters_short_and_duplicate_names_and_bounds_the_list():
    assert A.ents(["ab", "rack-a01", "rack-a01", "rack-b02", "", None]) == ("rack-a01", "rack-b02")
    assert len(A.ents([f"device-{i:03d}" for i in range(9)])) == A.MAX_LIST


def test_joined_and_plural():
    assert A.joined(["a"]) == "a"
    assert A.joined(["a", "b", "c"]) == "a, b and c"
    assert A._plural(1, "rack") == "1 rack" and A._plural(3, "rack") == "3 racks"


def _fake_ctx():
    ctx = A.Ctx.__new__(A.Ctx)
    ctx.rng = random.Random(1)
    ctx.used_questions = set()
    ctx.used_targets = set()
    ctx.operator = {"id": 1, "name": "Op Co"}
    ctx.major = {"id": 2, "name": "Big Customer"}
    return ctx


def test_island_assignment_follows_the_two_largest_tenants():
    ctx = _fake_ctx()
    assert ctx.island_of_tenant({"id": 1}) == "operator"
    assert ctx.island_of_tenant({"id": 2}) == "major"
    assert ctx.island_of_tenant({"id": 3}) == "tail"
    assert ctx.island_of_tenant(None) == "unscoped"


def test_pick_is_deterministic_and_spreads_across_islands():
    ctx = _fake_ctx()
    pool = [{"id": i, "isl": ["operator", "major", "tail"][i % 3]} for i in range(30)]
    a = ctx.pick(pool, 3, ["operator", "major", "tail"], lambda x: x["isl"])
    ctx2 = _fake_ctx()
    b = ctx2.pick(pool, 3, ["operator", "major", "tail"], lambda x: x["isl"])
    assert [x["id"] for x in a] == [x["id"] for x in b]
    assert [x["isl"] for x in a] == ["operator", "major", "tail"]
    with pytest.raises(GroundTruthError, match="no candidate for island"):
        ctx.pick(pool[:1], 1, ["tail"], lambda x: x["isl"])


def test_item_refuses_a_duplicate_question():
    ctx = _fake_ctx()
    A.item(ctx, **_ex().__dict__)
    with pytest.raises(GroundTruthError, match="duplicate question"):
        A.item(ctx, **_ex().__dict__)


def test_plan_sums_to_thirty_per_tier_with_v5_answer_type_targets():
    import collections
    per_tier = collections.Counter()
    for tier, _, want in A.PLAN:
        per_tier[tier] += want
    assert per_tier == {"simple": 30, "medium": 30, "advanced": 30}
