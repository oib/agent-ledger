"""Staged tests for LEDGER-CLAIM-RACE-1 (aitbc#4596): the guarded claim must
conflict-error instead of stomping, fresh unowned rows must be invisible to
the first pick scan, and the normal single-lane claim flow must pass through
unchanged. Pure logic plus a recording fake forge — no live writes."""

import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import issue  # noqa: E402

NOW = datetime.datetime(2026, 12, 12, 15, 0, tzinfo=datetime.UTC)


def labels(*names):
    return list(names)


# --- decide_claim: the stomp cases ---------------------------------------

def test_double_claim_other_lane_refused():
    ok, reason, _ = issue.decide_claim(labels("state/ready", "owner/B"), "C")
    assert not ok and "owner/B" in reason


def test_working_row_refused_even_without_owner():
    ok, reason, _ = issue.decide_claim(labels("state/working"), "C")
    assert not ok and "state/working" in reason


def test_post_verify_state_refused():
    """the aitbc#4594 stomp: a claim write onto state/verified would evict
    it through the exclusive group — must refuse at any row age"""
    for st in ("state/needs-verify", "state/verified", "state/deploy-gated"):
        ok, reason, _ = issue.decide_claim(labels(st, "owner/C"), "C")
        assert not ok, st
        assert st in reason


def test_scenario_rows_never_claimable():
    ok, reason, _ = issue.decide_claim(labels("state/ready", "mark/scenario"), "A")
    assert not ok and "mark/scenario" in reason


# --- decide_claim: legitimate flow ----------------------------------------

def test_unowned_ready_row_claims_clean():
    ok, _, plan = issue.decide_claim(labels("state/ready", "kind/bug"), "A")
    assert ok
    assert ("add", "owner/A") in plan
    assert ("add", "state/working") in plan
    assert ("drop", "state/ready") in plan
    assert "kind/bug" not in [n for _, n in plan]  # untouched


def test_dispatched_row_keeps_owner_not_duplicated():
    ok, _, plan = issue.decide_claim(labels("state/ready", "owner/A"), "A")
    assert ok
    assert ("add", "owner/A") not in plan
    assert ("add", "state/working") in plan


def test_player_audit_row_intake_replaces_player_owner():
    ok, _, plan = issue.decide_claim(labels("state/ready", "owner/player"), "C")
    assert ok
    assert ("add", "owner/C") in plan
    assert ("drop", "owner/player") in plan


def test_idempotent_own_working_row():
    ok, reason, plan = issue.decide_claim(labels("state/working", "owner/A"), "A")
    assert ok and not plan and "idempotent" in reason


# --- pick_scan_rows: director-assignment rule (2026-12-16, supersedes cooling-off) ---

def _issue(n, created, *label_names):
    return {
        "number": n,
        "title": f"row {n}",
        "created_at": created.isoformat(),
        "labels": [{"name": x} for x in label_names],
    }


def test_fresh_unowned_row_invisible_first_cycle():
    fresh = _issue(100, NOW - datetime.timedelta(minutes=5), "state/ready", "priority/high")
    rows = issue.pick_scan_rows([("state/ready", [fresh])], now=NOW, cooling_off_s=1800)
    assert rows == []


def test_unowned_row_never_visible_regardless_of_age():
    """2026-12-16 rule: unowned rows are not pick-scan free game at any age —
    they wait for the director to assign a lane by reasoning tier."""
    old = _issue(100, NOW - datetime.timedelta(days=30), "state/ready", "priority/high")
    rows = issue.pick_scan_rows([("state/ready", [old])], now=NOW, cooling_off_s=1800)
    assert rows == []


def test_dispatched_fresh_row_visible_immediately():
    """director-dispatched rows carry owner/ — visible to their lane immediately"""
    fresh = _issue(100, NOW - datetime.timedelta(minutes=2), "state/ready", "owner/A")
    rows = issue.pick_scan_rows([("state/ready", [fresh])], now=NOW, cooling_off_s=1800)
    assert [r["number"] for r in rows] == [100]


def test_rework_outranks_high_priority():
    high = _issue(100, NOW - datetime.timedelta(hours=2), "state/ready", "priority/high", "owner/A")
    rework = _issue(101, NOW - datetime.timedelta(hours=2), "flow/needs-rework", "priority/normal", "owner/A")
    rows = issue.pick_scan_rows(
        [("state/ready", [high]), ("flow/needs-rework", [rework])], now=NOW, cooling_off_s=1800
    )
    assert [r["number"] for r in rows][:1] == [101]


def test_scenario_rows_filtered():
    sc = _issue(100, NOW - datetime.timedelta(hours=2), "state/ready", "mark/scenario")
    assert issue.pick_scan_rows([("state/ready", [sc])], now=NOW) == []
