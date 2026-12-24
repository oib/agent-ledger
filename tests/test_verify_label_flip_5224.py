"""Pins for LEDGER-VERIFY-LABEL-FLIP-1 (#5224): verify.py must transition
state/needs-verify to state/verified atomically with the stamp.

A recording fake forge — no live writes. The fake keeps a label world per
issue and a log of every call; the pins assert the exact write sequence and
the read-back gate. Label ids resolve from the fake's label list by name,
mirroring the deployment-specific-ids rule.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import ledger_config  # noqa: E402
import verify  # noqa: E402

# Deployment-flavored ids — deliberately non-obvious numbers so a hardcoded
# id fails the pins.
LABEL_IDS = {"state/needs-verify": 4711, "state/verified": 4712, "state/working": 4713}


class FakeForge:
    def __init__(self, initial_labels):
        self.labels = dict(initial_labels)  # name -> id, what the issue carries
        self.calls = []

    def tea(self, path, method=None, data=None, timeout=30):
        self.calls.append((method or "GET", path, data))
        if path.startswith("/labels?"):
            return [{"id": i, "name": n} for n, i in LABEL_IDS.items()] if "page=1" in path else []
        if path.startswith("/issues/") and path.endswith("/labels") and method == "POST":
            for lid in data["labels"]:
                name = next(n for n, i in LABEL_IDS.items() if i == lid)
                self.labels[name] = lid
            return {}
        if "/labels/" in path and method == "DELETE":
            lid = int(path.rsplit("/", 1)[1])
            self.labels = {n: i for n, i in self.labels.items() if i != lid}
            return {}
        if path.startswith("/issues/"):
            return {"labels": [{"id": i, "name": n} for n, i in self.labels.items()]}
        raise AssertionError(f"unexpected call: {method} {path}")


def _install(monkeypatch, forge):
    monkeypatch.setattr(ledger_config, "tea", forge.tea)


# --- p1: the done-when — stamp-path flip with exact sequence ---------------


def test_p1_needs_verify_flips_to_verified(monkeypatch):
    forge = FakeForge({"state/needs-verify": 4711, "owner/B": 9001})
    _install(monkeypatch, forge)
    note = verify.transition_to_verified("5224")
    assert "state/needs-verify -> state/verified" in note
    writes = [(m, p) for m, p, _ in forge.calls if m in ("POST", "DELETE")]
    assert ("POST", "/issues/5224/labels") in writes
    assert any(m == "DELETE" and p == "/issues/5224/labels/4711" for m, p in writes), (
        "the DELETE must target the id resolved by name, never a hardcoded one"
    )
    post_idx = writes.index(("POST", "/issues/5224/labels"))
    delete_idx = next(i for i, (m, p) in enumerate(writes) if m == "DELETE")
    assert post_idx < delete_idx, "additive POST before the DELETE — a mid-flip crash leaves both, never neither"
    assert forge.labels.get("state/verified") == 4712
    assert "state/needs-verify" not in forge.labels


# --- p2: not-in-needs-verify is a no-op with a note, zero writes -----------


@pytest.mark.parametrize(
    "carried",
    [{"state/verified": 4712}, {"state/working": 4713}, {"owner/B": 9001}],
    ids=["already-verified", "still-working", "no-state"],
)
def test_p2_not_in_needs_verify_noop(monkeypatch, carried):
    forge = FakeForge(carried)
    _install(monkeypatch, forge)
    note = verify.transition_to_verified("5224")
    assert "no label flip" in note
    writes = [(m, p) for m, p, _ in forge.calls if m in ("POST", "DELETE")]
    assert writes == [], f"a no-op must write nothing — wrote {writes}"
    assert forge.labels == carried


# --- p3: the both-labels half-state heals through the same path ------------


def test_p3_both_labels_heals(monkeypatch):
    """A crashed manual flip left both labels — needs-verify IS present, so
    the flip proceeds and the half-state heals instead of no-oping."""
    forge = FakeForge({"state/needs-verify": 4711, "state/verified": 4712})
    _install(monkeypatch, forge)
    note = verify.transition_to_verified("5224")
    assert "state/needs-verify -> state/verified" in note
    assert "state/needs-verify" not in forge.labels
    assert forge.labels.get("state/verified") == 4712


# --- p4: a lying read-back exits nonzero — the half-state is never silent --


def test_p4_read_back_failure_exits(monkeypatch):
    forge = FakeForge({"state/needs-verify": 4711})
    _install(monkeypatch, forge)

    original_tea = forge.tea

    def lying_tea(path, method=None, data=None, timeout=30):
        if path.startswith("/issues/") and method is None:
            # The writes happened but the read-back lies: needs-verify still on.
            return {"labels": [{"id": 4711, "name": "state/needs-verify"}, {"id": 4712, "name": "state/verified"}]}
        return original_tea(path, method, data, timeout)

    monkeypatch.setattr(ledger_config, "tea", lying_tea)
    with pytest.raises(SystemExit) as exc:
        verify.transition_to_verified("5224")
    assert "read-back failed" in str(exc.value)


# --- p5: control — ids come from the label list, not constants -------------


def test_p5_ids_resolved_by_name_not_hardcoded(monkeypatch):
    """Shift the deployment's ids: the flip must still target the right ones —
    a hardcoded id survives nothing in this pin."""
    shifted = {"state/needs-verify": 88, "state/verified": 89, "state/working": 90}
    monkeypatch.setitem(LABEL_IDS, "state/needs-verify", 88)
    monkeypatch.setitem(LABEL_IDS, "state/verified", 89)
    monkeypatch.setitem(LABEL_IDS, "state/working", 90)
    forge = FakeForge({"state/needs-verify": 88})
    _install(monkeypatch, forge)
    verify.transition_to_verified("5224")
    assert any(m == "DELETE" and p == "/issues/5224/labels/88" for m, p, _ in forge.calls)
    assert shifted["state/needs-verify"] == 88  # sanity: the shift really applied
