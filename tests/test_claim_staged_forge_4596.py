"""Staged double-claim against a recording fake forge (aitbc#4596 pin):
lane B claims a row, lane C's claim attempt must conflict-error with a
non-zero exit and leave the forge state byte-identical — no stomp. Also
proves the happy-path write sequence is additive-POST + per-label DELETE
with a clean read-back."""

import datetime
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import issue  # noqa: E402
import ledger_config  # noqa: E402

LABEL_IDS = {"state/ready": 116, "state/working": 71, "state/verified": 103, "state/needs-verify": 72, "state/deploy-gated": 105, "owner/A": 65, "owner/B": 66, "owner/C": 67}
ID_LABELS = {v: k for k, v in LABEL_IDS.items()}


class FakeForge:
    """Minimal Gitea label-endpoint double. POST is additive, DELETE drops
    one label id — mirroring the real API mechanics."""

    def __init__(self, initial):
        self.issues = {n: list(lbls) for n, lbls in initial.items()}  # n -> label names
        self.writes = []

    def tea(self, path, method=None, data=None, timeout=30):
        if "/labels?" in path or path.startswith("/labels"):
            return [{"id": i, "name": n} for n, i in LABEL_IDS.items()]
        n = int(path.split("/issues/")[1].split("/")[0].split("?")[0])
        cur = self.issues.setdefault(n, [])
        if path.endswith("/labels") and method == "POST":
            for lid in data["labels"]:
                name = ID_LABELS[lid]
                if name not in cur:
                    cur.append(name)
            self.writes.append(("add", [ID_LABELS[x] for x in data["labels"]]))
            return []
        if "/labels/" in path and method == "DELETE":
            lid = int(path.rsplit("/labels/", 1)[1])
            if ID_LABELS[lid] in cur:
                cur.remove(ID_LABELS[lid])
            self.writes.append(("drop", ID_LABELS[lid]))
            return []
        return {
            "number": n,
            "title": f"row {n}",
            "state": "open",
            "created_at": "2026-12-12T10:00:00+01:00",
            "labels": [{"id": LABEL_IDS[x], "name": x} for x in cur],
        }


def _install(forge, monkeypatch):
    monkeypatch.setattr(issue, "tea", forge.tea)
    monkeypatch.setattr(ledger_config, "tea", forge.tea)


def _claim_args(target, lane):
    return types.SimpleNamespace(target=target, lane=lane, dry_run=False)


def test_staged_double_claim_conflict_errors_without_stomping(monkeypatch, capsys):
    forge = FakeForge({42: ["state/ready"]})
    _install(forge, monkeypatch)

    issue.cmd_claim(_claim_args("#42", "B"))  # lane B claims first — must succeed
    assert sorted(forge.issues[42]) == ["owner/B", "state/working"]
    snapshot = list(forge.issues[42])
    writes_before = len(forge.writes)

    try:
        issue.cmd_claim(_claim_args("#42", "C"))  # the racing second claim
        raised = None
    except SystemExit as e:
        raised = e
    assert raised is not None and raised.code != 0
    assert forge.issues[42] == snapshot, "forge state must be byte-identical — no stomp"
    assert len(forge.writes) == writes_before, "a refused claim must not write at all"


def test_happy_path_write_sequence_is_additive(monkeypatch):
    forge = FakeForge({42: ["state/ready"]})
    _install(forge, monkeypatch)
    issue.cmd_claim(_claim_args("#42", "A"))
    ops = [w[0] for w in forge.writes]
    assert ops.count("add") >= 1 and all(w[0] in ("add", "drop") for w in forge.writes)
    assert sorted(forge.issues[42]) == ["owner/A", "state/working"]


def test_claim_onto_post_verify_state_writes_nothing(monkeypatch):
    forge = FakeForge({42: ["state/verified", "owner/C"]})
    _install(forge, monkeypatch)
    try:
        issue.cmd_claim(_claim_args("#42", "C"))
        raised = None
    except SystemExit as e:
        raised = e
    assert raised is not None and raised.code != 0
    assert forge.writes == []
    assert forge.issues[42] == ["state/verified", "owner/C"]
