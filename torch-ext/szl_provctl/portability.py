# SPDX-License-Identifier: Apache-2.0
# © 2026 SZL Holdings · Stephen P. Lutar · ORCID 0009-0001-0110-4173
"""Portability chain over recorded provenance-DAG runs (FA4/TK lane).

Doctrine (inherits the kernel's honesty box):
- FAIL-CLOSED. Every structural doubt is a typed ChainError with a stable
  code, or an honest engine refusal recorded verbatim; nothing is waived.
- PARITY IS COMPUTED, NEVER ASSERTED. A record carries no report parameter:
  the recorded report is produced by RUNNING the engine itself
  (UnifiedReceiptChain.emit -> deterministic projection, ProvenanceDAG
  construction, verify_dag, statement_from_chain), and every verification
  re-runs the engine and compares canonical bytes. Every outcome the engine
  honestly produces is valid recorded evidence: a MEASURED DAG (any shape,
  including the honest empty DAG at node_count 0) and every structural
  break the engine surfaces (chain_integrity, edge_mismatch,
  missing_dependency, cycle) are all first-class, recorded verbatim; an
  honest-BLOCKED node is surfaced, never dropped; reproducing the same
  outcome is a parity PASS. No manufactured green — a broken DAG is
  recorded as exactly that break, never upgraded to an ok verdict.
- PROBE-FREE VERIFICATION. verify_receipts re-renders the bundle and
  re-runs the engine in-package. No network, no clock, no environment
  probes gate the verdict. The chain is sealed with an honest
  UNSIGNED_HONEST signature (the engine's own tier idiom: SHA3-256
  integrity fingerprints, never signatures): this module never signs
  anything, and signature material other than UNSIGNED_HONEST fails closed.
- RUN-RELATIVE PATHS. Artifact paths are run-relative POSIX paths. Windows
  backslashes are normalized to "/", drive prefixes and absolute paths are
  refused, traversal components are refused. No Windows path ever enters
  canonical bytes.
- DETERMINISTIC PROJECTION. Receipts are recorded through the engine's
  own deterministic projection {seq, kernel, op, attrs, prev, digest}; the
  un-hashed ts metadata (wall-clock, never authenticated time) is omitted
  so records replay identically offline. Statements are recorded as the
  sha3-256 digest of the engine's own canonical_json bytes, and their
  subject is the chain head the engine itself computed.
- NON-FINITE INPUTS ARE REFUSED AT THE SPEC BOUNDARY. The szl_provctl
  chain digests attrs with allow_nan=False, and a record containing
  NaN/Infinity could never be sealed into canonical bytes at all, so such
  specs fail closed as OPS_NONFINITE_REFUSED / OPS_TYPE_REFUSED rather than
  pretending to be recordable. If the engine itself ever refuses an emit,
  that refusal is still recorded verbatim as EMIT_REFUSED — never
  manufactured into a run.
- HONESTY BOUNDARY (inherited from the engine): DAG verification checks
  internal consistency and declared edges, not complete history,
  authorship, or execution; a parity-PASS receipt is NOT proof that any
  named kernel implementation executed, and NO receipt authorizes trust,
  admission, or promotion. production_admission stays NOT_EVALUATED by
  construction, and Λ (governance trust) stays Conjecture 1 — untouched by
  this module and by the engine it replays. A recorded advisory gate pass
  is NEVER proven trust; energy stays MEASURED-only.
- wall_ms timings are REPORTED, never gating.
- HEADLESS BY CONSTRUCTION: this module records only JSON-able attrs and
  never fingerprints tensors or reads NVML, so it runs identically with or
  without torch/pynvml (both are optional in the engine's import surface).
"""

from __future__ import annotations

import hashlib
import json
import os
import time

from ._chain import GENESIS, UnifiedReceiptChain
from ._dag import ProvenanceDAG, ProvenanceNode
from ._interop import build_governance_predicate, canonical_json, statement_from_chain

__all__ = [
    "CHAIN_KIND",
    "ChainError",
    "GENESIS",
    "LABELS_HONESTY",
    "LAMBDA_STATUS",
    "PRODUCTION_ADMISSION",
    "RUN_SCHEMA",
    "UNSIGNED_HONEST",
    "build_chain",
    "build_synth_rundir",
    "canonical",
    "make_record",
    "normalize_relpath",
    "probe_engines",
    "probe_machine",
    "record_id",
    "replay_record",
    "run_report",
    "strict_load",
    "synth_fixture_set",
    "verify_receipts",
]

CHAIN_KIND = "szl-provctl/portability-chain/v1"
RUN_SCHEMA = "szl.provctl-dag-run/v1"
PRODUCTION_ADMISSION = "NOT_EVALUATED"
LAMBDA_STATUS = "Conjecture 1 (open) — untouched by this kernel; advisory only"
UNSIGNED_HONEST = (
    "UNSIGNED_HONEST: SHA3-256 integrity fingerprints, never signatures; "
    "this module never signs"
)

SYNTH_SPEC_FLAGS = (
    "clean_dag",
    "tamper_tail",
    "edge_mismatch",
    "missing_dependency",
    "cycle",
    "blocked_surfaced",
    "empty_dag",
    "diamond",
)

LABELS_HONESTY = {
    "labels": {
        "recorded_report": "engine-computed, embedded verbatim, never a parameter",
        "parity": "recomputed by re-running the engine on every verify",
        "inputs": "sha256 over strict canonical record bytes, keyed by run-relative POSIX path",
        "self_hash": "sha256 over canonical chain bytes with self_hash blanked",
        "signature": "UNSIGNED_HONEST: this module never signs; anything else fails closed",
        "wall_ms": "reported, never gating",
        "production_admission": "NOT_EVALUATED; no receipt authorizes trust, admission, or promotion",
        "lambda_status": "Conjecture 1 (open) — untouched; no receipt proves or upgrades Λ",
    }
}


class ChainError(Exception):
    """Fail-closed structural error with a stable code."""


def _sha256_hex(data) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj) -> bytes:
    """The engine's own canonical idiom, delegated: sorted keys, tight, utf-8."""
    return canonical_json(obj).encode("utf-8")


def _strict_canon(obj) -> bytes:
    """Canonical bytes refusing NaN/Infinity and non-JSON values."""
    try:
        json.dumps(obj, allow_nan=False)
    except ValueError as exc:
        raise ChainError("NONFINITE_REFUSED") from exc
    except TypeError as exc:
        raise ChainError("CANON_TYPE_REFUSED") from exc
    try:
        return canonical(obj)
    except TypeError as exc:
        raise ChainError("CANON_TYPE_REFUSED") from exc
    except ValueError as exc:
        raise ChainError("NONFINITE_REFUSED") from exc


def _bad_constant(name):
    raise ChainError("STRICT_LOAD_NONFINITE")


def strict_load(text):
    """JSON load refusing duplicate keys, NaN and Infinity. Fail-closed."""

    def _no_dupes(pairs):
        seen = set()
        for key, _ in pairs:
            if key in seen:
                raise ChainError("STRICT_LOAD_DUPLICATE_KEY")
            seen.add(key)
        return dict(pairs)

    if not isinstance(text, str):
        raise ChainError("STRICT_LOAD_MALFORMED")
    try:
        return json.loads(text, object_pairs_hook=_no_dupes, parse_constant=_bad_constant)
    except ChainError:
        raise
    except Exception as exc:
        raise ChainError("STRICT_LOAD_MALFORMED") from exc


def normalize_relpath(path) -> str:
    """Run-relative POSIX path; backslashes normalized, drives refused."""
    if not isinstance(path, str) or not path:
        raise ChainError("RELPATH_MALFORMED")
    if ":" in path:
        raise ChainError("RELPATH_DRIVE_PREFIX_REFUSED")
    if path.startswith("/") or path.startswith("\\"):
        raise ChainError("RELPATH_ABSOLUTE_REFUSED")
    norm = path.replace("\\", "/")
    if norm.startswith("/"):
        raise ChainError("RELPATH_ABSOLUTE_REFUSED")
    parts = norm.split("/")
    if ".." in parts:
        raise ChainError("RELPATH_TRAVERSAL_REFUSED")
    if any(part == "" for part in parts):
        raise ChainError("RELPATH_MALFORMED")
    return norm


def _hash_is_hex64(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _validate_ops(value, where):
    if not isinstance(value, (list, tuple)):
        raise ChainError(where + ":OPS_MALFORMED")
    checked = []
    for entry in value:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            raise ChainError(where + ":OPS_ENTRY_MALFORMED")
        kernel, op, attrs = entry
        if not isinstance(kernel, str) or not isinstance(op, str):
            raise ChainError(where + ":OPS_ENTRY_MALFORMED")
        try:
            json.dumps(attrs, allow_nan=False)
        except ValueError as exc:
            raise ChainError(where + ":OPS_NONFINITE_REFUSED") from exc
        except TypeError as exc:
            raise ChainError(where + ":OPS_TYPE_REFUSED") from exc
        checked.append([kernel, op, attrs])
    return checked


def _validate_nodes(value, where):
    """Fail-closed node-spec validation for a provenance-DAG run."""
    if not isinstance(value, (list, tuple)):
        raise ChainError(where + ":NODES_MALFORMED")
    checked = []
    seen = set()
    for entry in value:
        if not isinstance(entry, dict):
            raise ChainError(where + ":NODE_MALFORMED")
        for field in ("node_id", "ops", "deps", "verdict"):
            if field not in entry:
                raise ChainError(where + ":NODE_MISSING_FIELD:" + field)
        node_id = entry["node_id"]
        if not isinstance(node_id, str) or not node_id:
            raise ChainError(where + ":NODE_ID_MALFORMED")
        if node_id in seen:
            raise ChainError(where + ":DUPLICATE_NODE_ID:" + node_id)
        seen.add(node_id)
        verdict = entry["verdict"]
        if verdict not in ("ALLOWED", "BLOCKED"):
            raise ChainError(where + ":VERDICT_MALFORMED")
        tamper = entry.get("tamper", False)
        if not isinstance(tamper, bool):
            raise ChainError(where + ":TAMPER_NOT_BOOL")
        deps = entry["deps"]
        if not isinstance(deps, (list, tuple)):
            raise ChainError(where + ":DEPS_MALFORMED")
        checked_deps = []
        for dep in deps:
            if not isinstance(dep, (list, tuple)) or len(dep) != 2:
                raise ChainError(where + ":DEP_ENTRY_MALFORMED")
            dep_id, head = dep
            if not isinstance(dep_id, str) or not dep_id:
                raise ChainError(where + ":DEP_ID_MALFORMED")
            if head is not None and not _hash_is_hex64(head):
                raise ChainError(where + ":DEP_HEAD_MALFORMED")
            checked_deps.append([dep_id, head])
        checked.append(
            {
                "node_id": node_id,
                "ops": _validate_ops(entry["ops"], where),
                "deps": checked_deps,
                "verdict": verdict,
                "tamper": tamper,
            }
        )
    return checked


def run_report(nodes):
    """RUN the engine over a node spec and return its report verbatim.

    The report is whatever the engine honestly produces: a MEASURED DAG
    verdict (verify_dag output embedded verbatim — ok or broken, honest
    BLOCKED nodes surfaced) plus the engine's own in-toto statements bound
    to each node's chain head, or an EMIT_REFUSED refusal recorded verbatim
    if the chain itself ever refuses. Nothing is coerced, summarized, or
    upgraded.
    """
    checked = _validate_nodes(nodes, "RUN")
    blobs = {}
    heads = {}
    live = {}
    for node in checked:
        chain = UnifiedReceiptChain()
        try:
            for kernel, op, attrs in node["ops"]:
                chain.emit(kernel, op, attrs)
        except (TypeError, ValueError) as exc:
            return {
                "schema": RUN_SCHEMA,
                "state": "EMIT_REFUSED",
                "error": type(exc).__name__,
                "detail": str(exc),
            }
        receipts = [
            {key: rec[key] for key in ("seq", "kernel", "op", "attrs", "prev", "digest")}
            for rec in chain.tail(chain.count())
        ]
        if node["tamper"]:
            if not receipts:
                raise ChainError("RUN:TAMPER_EMPTY_REFUSED")
            receipts[-1]["attrs"] = {"tampered": True}
        blobs[node["node_id"]] = canonical_json(receipts)
        heads[node["node_id"]] = receipts[-1]["digest"] if receipts else GENESIS
        live[node["node_id"]] = chain
    dag = ProvenanceDAG()
    for node in checked:
        resolved = []
        for dep_id, head in node["deps"]:
            if head is None:
                if dep_id not in heads:
                    raise ChainError("RUN:DEP_HEAD_UNRESOLVED:" + dep_id)
                resolved.append((dep_id, heads[dep_id]))
            else:
                resolved.append((dep_id, head))
        dag.add_node(
            ProvenanceNode(
                node["node_id"],
                blobs[node["node_id"]],
                deps=resolved,
                verdict=node["verdict"],
            )
        )
    dag_result = dag.verify_dag()
    statements = {}
    for node in checked:
        chain = live[node["node_id"]]
        stmt = statement_from_chain(
            chain,
            decision=node["verdict"],
            honest_blocked=(node["verdict"] == "BLOCKED"),
        )
        statements[node["node_id"]] = {
            "subject": chain.head(),
            "digest": hashlib.sha3_256(canonical_json(stmt).encode("utf-8")).hexdigest(),
        }
    return {
        "schema": RUN_SCHEMA,
        "state": "MEASURED",
        "dag": dag_result,
        "statements": statements,
    }


def _validate_record_shape(record, where):
    if not isinstance(record, dict):
        raise ChainError(where + ":RECORD_MALFORMED")
    for field in ("relpath", "nodes", "recorded_report"):
        if field not in record:
            raise ChainError(where + ":RECORD_MISSING_FIELD:" + field)
    normalize_relpath(record["relpath"])
    _validate_nodes(record["nodes"], where)
    if not isinstance(record["recorded_report"], dict):
        raise ChainError(where + ":RECORD_REPORT_MALFORMED")


def make_record(relpath, nodes):
    """Build a record by RUNNING the engine. No report parameter."""
    rel = normalize_relpath(relpath)
    checked = _validate_nodes(nodes, "RECORD")
    return {
        "relpath": rel,
        "nodes": checked,
        "recorded_report": run_report(checked),
    }


def record_id(record) -> str:
    """Deterministic record identity: sha256 over strict canonical bytes."""
    _validate_record_shape(record, "RECORD")
    return _sha256_hex(_strict_canon(record))


def replay_record(record):
    """Re-run the engine in-package and COMPUTE parity. Never trusted."""
    _validate_record_shape(record, "REPLAY")
    replayed = run_report(record["nodes"])
    parity = canonical(replayed) == canonical(record["recorded_report"])
    return {"relpath": record["relpath"], "parity": bool(parity), "replayed_report": replayed}


def _validate_spec(spec, where):
    if not isinstance(spec, dict):
        raise ChainError(where + ":SPEC_MALFORMED")
    for flag in SYNTH_SPEC_FLAGS:
        if flag not in spec:
            raise ChainError(where + ":SPEC_MISSING_FLAG:" + flag)
        if not isinstance(spec[flag], bool):
            raise ChainError(where + ":SPEC_FLAG_NOT_BOOL:" + flag)
    for key in spec:
        if key not in SYNTH_SPEC_FLAGS:
            raise ChainError(where + ":SPEC_UNKNOWN_FLAG:" + key)


def build_chain(records, spec, prev=GENESIS):
    """Seal records into an honest unsigned chain."""
    _validate_spec(spec, "BUILD")
    if not isinstance(records, (list, tuple)) or len(records) == 0:
        raise ChainError("BUILD:NO_RECORDS")
    if not isinstance(prev, str) or len(prev) != 64:
        raise ChainError("BUILD:PREV_MALFORMED")
    seen = set()
    inputs = {}
    checked = []
    for record in records:
        _validate_record_shape(record, "BUILD")
        rel = record["relpath"]
        if rel in seen:
            raise ChainError("BUILD:DUPLICATE_RELPATH:" + rel)
        seen.add(rel)
        checked.append(record)
        inputs[rel] = _sha256_hex(_strict_canon(record))
    chain = {
        "kind": CHAIN_KIND,
        "spec": spec,
        "inputs": inputs,
        "records": checked,
        "prev": prev,
        "signature": UNSIGNED_HONEST,
        "production_admission": PRODUCTION_ADMISSION,
        "lambda_status": LAMBDA_STATUS,
        "labels": LABELS_HONESTY["labels"],
        "self_hash": "",
    }
    chain["self_hash"] = _sha256_hex(_strict_canon(chain))
    return chain


def verify_receipts(chain):
    """Fail-closed, probe-free verification: re-render bundle, re-run engine."""
    t0 = time.monotonic()
    fail_reasons = []

    def verdict(decision):
        return {
            "decision": decision,
            "fail_reasons": fail_reasons,
            "n_audited": n_audited,
            "parity_pass": parity_pass,
            "wall_ms": reported_ms,
            "production_admission": PRODUCTION_ADMISSION,
            "lambda_status": LAMBDA_STATUS,
        }

    n_audited = 0
    parity_pass = 0
    reported_ms = None

    if not isinstance(chain, dict):
        raise ChainError("VERIFY:CHAIN_MALFORMED")
    if chain.get("kind") != CHAIN_KIND:
        raise ChainError("VERIFY:KIND_MISMATCH")
    if chain.get("signature") != UNSIGNED_HONEST:
        fail_reasons.append("SIGNATURE_NOT_UNSIGNED_HONEST")

    spec = chain.get("spec")
    inputs = chain.get("inputs")
    records = chain.get("records")
    prev = chain.get("prev")
    self_hash = chain.get("self_hash")

    spec_ok = True
    try:
        _validate_spec(spec, "VERIFY")
    except ChainError as exc:
        spec_ok = False
        fail_reasons.append(str(exc))
    if not _hash_is_hex64(prev or ""):
        fail_reasons.append("PREV_MALFORMED")
    if not _hash_is_hex64(self_hash or ""):
        fail_reasons.append("SELF_HASH_MALFORMED")

    recomputed = dict(chain) if isinstance(chain, dict) else {}
    if recomputed:
        recomputed["self_hash"] = ""
        try:
            expect = _sha256_hex(_strict_canon(recomputed))
        except ChainError as exc:
            expect = None
            fail_reasons.append("CHAIN_NONFINITE:" + str(exc))
        if expect is not None and self_hash != expect:
            fail_reasons.append("SELF_HASH_MISMATCH")

    if not isinstance(inputs, dict):
        fail_reasons.append("INPUTS_MALFORMED")
    if not isinstance(records, list) or not records:
        fail_reasons.append("RECORDS_MALFORMED")
        records = []

    seen = set()
    for index, record in enumerate(records):
        where = "VERIFY:RECORD[%d]" % index
        try:
            _validate_record_shape(record, where)
        except ChainError as exc:
            fail_reasons.append(str(exc))
            continue
        rel = record["relpath"]
        if rel in seen:
            fail_reasons.append(where + ":DUPLICATE_RELPATH")
            continue
        seen.add(rel)
        n_audited += 1
        try:
            rendered = _sha256_hex(_strict_canon(record))
        except ChainError as exc:
            fail_reasons.append(where + ":NONFINITE:" + str(exc))
            continue
        if not isinstance(inputs, dict) or inputs.get(rel) != rendered:
            fail_reasons.append(where + ":INPUT_HASH_MISMATCH")
            continue
        try:
            outcome = replay_record(record)
        except ChainError as exc:
            fail_reasons.append(where + ":REPLAY:" + str(exc))
            continue
        if outcome["parity"]:
            parity_pass += 1
        else:
            fail_reasons.append(where + ":PARITY_FAIL")

    if spec_ok and isinstance(inputs, dict) and seen:
        for rel in inputs:
            if rel not in seen:
                fail_reasons.append("VERIFY:INPUT_ORPHAN:" + str(rel))

    reported_ms = round((time.monotonic() - t0) * 1000.0, 3)
    decision = "VERIFIED" if not fail_reasons else "REJECTED"
    return verdict(decision)


def _train_nodes():
    return {
        "node_id": "train",
        "ops": [
            ["governed_norm", "rms_norm", {"step": "train", "in_shape": [4, 64], "eps": 1e-06}],
            ["lambda_gate", "lambda_gate", {"score": 0.88, "threshold": 0.5, "passed": True, "advisory": True}],
        ],
        "deps": [],
        "verdict": "ALLOWED",
        "tamper": False,
    }


def _ft_nodes(node_id, step, tamper=False, deps=None, verdict="ALLOWED"):
    return {
        "node_id": node_id,
        "ops": [["governed_norm", "rms_norm", {"step": step, "in_shape": [4, 64], "eps": 1e-06}]],
        "deps": deps if deps is not None else [],
        "verdict": verdict,
        "tamper": tamper,
    }


def synth_fixture_set(spec):
    """Deterministic fixtures chosen by bool flags.

    Every fixture is fully offline and signature-free: the engine's tier is
    SHA3-256 integrity fingerprints, never signatures, so reports replay
    identically in every environment. Honest structural breaks
    (chain_integrity, edge_mismatch, missing_dependency, cycle) are valid
    recorded evidence recorded verbatim — reproducing them is a parity
    PASS, never a manufactured green. The empty_dag fixture records the
    engine's honest zero-node DAG (ok True, node_count 0) verbatim.
    """
    _validate_spec(spec, "SYNTH")
    fixtures = []
    if spec["clean_dag"]:
        fixtures.append(
            (
                "clean",
                [
                    _train_nodes(),
                    _ft_nodes("finetune", "finetune", deps=[["train", None]]),
                    {
                        "node_id": "eval",
                        "ops": [["governed_gate", "decide", {"verdict": "ALLOW"}]],
                        "deps": [["finetune", None]],
                        "verdict": "ALLOWED",
                        "tamper": False,
                    },
                ],
            )
        )
    if spec["tamper_tail"]:
        fixtures.append(
            (
                "tampered",
                [
                    _train_nodes(),
                    _ft_nodes("finetune", "finetune", tamper=True, deps=[["train", None]]),
                ],
            )
        )
    if spec["edge_mismatch"]:
        fixtures.append(
            (
                "mismatch",
                [
                    _train_nodes(),
                    _ft_nodes("finetune", "finetune", deps=[["train", "f" * 64]]),
                ],
            )
        )
    if spec["missing_dependency"]:
        fixtures.append(
            (
                "missing",
                [
                    _train_nodes(),
                    _ft_nodes("consumer", "consume", deps=[["ghost", "0" * 64]]),
                ],
            )
        )
    if spec["cycle"]:
        fixtures.append(
            (
                "cycle",
                [
                    _ft_nodes("a", "step-a", deps=[["b", None]]),
                    _ft_nodes("b", "step-b", deps=[["a", None]]),
                ],
            )
        )
    if spec["blocked_surfaced"]:
        fixtures.append(
            (
                "blocked",
                [
                    _train_nodes(),
                    _ft_nodes("eval", "evaluate", deps=[["train", None]], verdict="BLOCKED"),
                ],
            )
        )
    if spec["empty_dag"]:
        fixtures.append(("empty", []))
    if spec["diamond"]:
        fixtures.append(
            (
                "diamond",
                [
                    _train_nodes(),
                    _ft_nodes("left", "step-left", deps=[["train", None]]),
                    _ft_nodes("right", "step-right", deps=[["train", None]]),
                    _ft_nodes("join", "step-join", deps=[["left", None], ["right", None]]),
                ],
            )
        )
    if not fixtures:
        raise ChainError("SYNTH:NO_FIXTURES_SELECTED")
    return fixtures


def build_synth_rundir(root, spec):
    """Render fixture files under root/runs/<name>/ and return records.

    Returns (records, relpaths). Each fixture's node spec is rendered as
    strict canonical bytes (the same bytes the record embeds), so replay
    never depends on the filesystem.
    """
    fixtures = synth_fixture_set(spec)
    if not isinstance(root, str) or not root:
        raise ChainError("SYNTH:ROOT_MALFORMED")
    records = []
    relpaths = []
    for name, nodes in fixtures:
        rel_ops = "runs/%s/nodes.json" % name
        path_ops = os.path.join(root, rel_ops.replace("/", os.sep))
        os.makedirs(os.path.dirname(path_ops), exist_ok=True)
        with open(path_ops, "wb") as handle:
            handle.write(_strict_canon(nodes))
        relpaths.append(rel_ops)
        records.append(make_record("runs/%s/receipt.json" % name, nodes))
    return records, relpaths


def probe_engines():
    """MEASURE the engine's own deterministic controls c1-c10.

    Probes are measurements, not assertions of quality: each control
    reports ok honestly. Every probe is offline and never fingerprints a
    tensor or reads NVML, so the set replays identically in every
    environment.
    """
    probes = []

    def measure(pid, fn):
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001 - probe must never crash the bundle
            ok, detail = False, "EXC:" + type(exc).__name__
        probes.append({"probe": pid, "ok": bool(ok), "detail": str(detail)})

    def _live_chain():
        chain = UnifiedReceiptChain()
        for kernel, op, attrs in _train_nodes()["ops"]:
            chain.emit(kernel, op, attrs)
        return chain

    def _dag_with(nodes_spec):
        return run_report(nodes_spec)

    def _c1():
        one = [r["digest"] for r in _live_chain().tail(2)]
        two = [r["digest"] for r in _live_chain().tail(2)]
        return one == two and len(one) == 2, "emit_determinism"

    def _c2():
        rec = _live_chain().tail(2)[0]
        body = {key: rec[key] for key in ("seq", "kernel", "op", "attrs", "prev")}
        expect = hashlib.sha3_256(canonical(body)).hexdigest()
        return rec["digest"] == expect, "sha3_digest_idiom"

    def _c3():
        return _live_chain().tail(2)[0]["prev"] == GENESIS, "genesis_linked"

    def _c4():
        recs = _live_chain().tail(2)
        linked = all(recs[i]["prev"] == recs[i - 1]["digest"] for i in (1,))
        return linked, "prev_linking"

    def _c5():
        blob = _live_chain().to_json()
        tampered = json.loads(blob)
        tampered[0]["attrs"]["step"] = "tampered"
        ok, depth, first_break = UnifiedReceiptChain.verify_json(
            json.dumps(tampered, sort_keys=True, separators=(",", ":"), allow_nan=False)
        )
        return ok is False and depth == 2 and first_break == 0, "tampered_receipt_fails_closed"

    def _c6():
        report = _dag_with(
            [
                _train_nodes(),
                _ft_nodes("finetune", "finetune", deps=[["train", None]]),
            ]
        )
        dag = report["dag"]
        return (
            report["state"] == "MEASURED"
            and dag["ok"] is True
            and dag["node_count"] == 2
            and dag["order"] == ["train", "finetune"]
            and dag["blocked_nodes"] == []
            and dag["first_break"] is None
        ), "dag_verifies_clean"

    def _c7():
        report = _dag_with(
            [
                _train_nodes(),
                _ft_nodes("finetune", "finetune", tamper=True, deps=[["train", None]]),
            ]
        )
        brk = report["dag"]["first_break"]
        return (
            report["dag"]["ok"] is False
            and brk is not None
            and brk["kind"] == "chain_integrity"
            and brk["node_id"] == "finetune"
        ), "dag_tamper_detected"

    def _c8():
        report = _dag_with(
            [
                _train_nodes(),
                _ft_nodes("finetune", "finetune", deps=[["train", "f" * 64]]),
            ]
        )
        brk = report["dag"]["first_break"]
        return (
            report["dag"]["ok"] is False
            and brk is not None
            and brk["kind"] == "edge_mismatch"
        ), "edge_mismatch_detected"

    def _c9():
        stmt = statement_from_chain(_live_chain(), decision="ALLOWED")
        locked = stmt["predicate"]["lambda"]["proven_trust"] is False
        fabricated_rejected = False
        try:
            build_governance_predicate(
                chain_head=GENESIS,
                kernels_touched=["governed_norm"],
                chain_depth=1,
                energy={"label": "ESTIMATED", "joules": 12.3},
            )
        except ValueError:
            fabricated_rejected = True
        flip_rejected = False
        try:
            build_governance_predicate(
                chain_head=GENESIS,
                kernels_touched=["governed_norm"],
                chain_depth=1,
                decision="ALLOWED",
                honest_blocked=True,
            )
        except ValueError:
            flip_rejected = True
        report = _dag_with(
            [
                _train_nodes(),
                _ft_nodes("eval", "evaluate", deps=[["train", None]], verdict="BLOCKED"),
            ]
        )
        surfaced = report["dag"]["ok"] is True and report["dag"]["blocked_nodes"] == ["eval"]
        return locked and fabricated_rejected and flip_rejected and surfaced, "governance_doctrines_honest"

    def _c10():
        stmt_one = statement_from_chain(_live_chain(), decision="ALLOWED")
        stmt_two = statement_from_chain(_live_chain(), decision="ALLOWED")
        deterministic = canonical_json(stmt_one) == canonical_json(stmt_two)
        report = _dag_with(
            [
                _train_nodes(),
                _ft_nodes("consumer", "consume", deps=[["ghost", "0" * 64]]),
            ]
        )
        brk = report["dag"]["first_break"]
        missing_shape = (
            report["dag"]["ok"] is False
            and brk is not None
            and brk["kind"] == "missing_dependency"
            and report["dag"]["node_results"] == {}
        )
        return (
            GENESIS == "0" * 64
            and deterministic
            and missing_shape
            and _hash_is_hex64(_live_chain().head())
        ), "kernel_surface_complete"

    measure("c1_emit_determinism", _c1)
    measure("c2_sha3_digest_idiom", _c2)
    measure("c3_genesis_linked", _c3)
    measure("c4_prev_linking", _c4)
    measure("c5_tampered_receipt_fails_closed", _c5)
    measure("c6_dag_verifies_clean", _c6)
    measure("c7_dag_tamper_detected", _c7)
    measure("c8_edge_mismatch_detected", _c8)
    measure("c9_governance_doctrines_honest", _c9)
    measure("c10_kernel_surface_complete", _c10)

    return {
        "probes": probes,
        "n_total": len(probes),
        "n_ok": sum(1 for p in probes if p["ok"]),
        "all_ok": all(p["ok"] for p in probes),
    }


def probe_machine():
    """Machine facts, number-or-UNAVAILABLE. Reported, never gating."""
    cpu = os.cpu_count()
    if isinstance(cpu, int) and cpu > 0:
        cpu_report = cpu
    else:
        cpu_report = "UNAVAILABLE"
    ram_report = "UNAVAILABLE"  # no stdlib RAM probe; honest unavailable
    return {"cpu": cpu_report, "ram": ram_report}
