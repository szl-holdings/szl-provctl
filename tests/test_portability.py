# SPDX-License-Identifier: Apache-2.0
# © 2026 SZL Holdings · Stephen P. Lutar · ORCID 0009-0001-0110-4173
"""Adversarial test suite for the szl-provctl portability chain (FA4/TK lane).

Every vector is deterministic and offline. The suite asserts:
- records embed engine-computed provenance-DAG run reports (never a report
  parameter)
- parity is recomputed on every replay; honest structural breaks
  (chain_integrity, edge_mismatch, missing_dependency, cycle), the
  honest-BLOCKED surface and the honest zero-node empty DAG are valid
  evidence, never coerced
- the chain is fail-closed: tamper, forge, orphan, or go nonfinite and it
  rejects
- probes measure the engine's own controls honestly
- no receipt authorizes trust: production_admission stays NOT_EVALUATED and
  Λ stays Conjecture 1 — untouched

The port never fingerprints tensors or reads NVML (JSON-able attrs only), so
this suite runs identically with or without torch/pynvml; the engine's
optional-torch branch is never reached by anything under test.
"""

import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "torch-ext"))

from szl_provctl import portability as sp  # noqa: E402
from szl_provctl._chain import GENESIS as KERNEL_GENESIS  # noqa: E402
from szl_provctl._chain import UnifiedReceiptChain  # noqa: E402
from szl_provctl._dag import ProvenanceDAG, ProvenanceNode  # noqa: E402
from szl_provctl._interop import (  # noqa: E402
    IN_TOTO_STATEMENT_TYPE,
    SLSA_PROVENANCE_TYPE,
    statement_from_chain,
)

SPEC_ALL = {
    "clean_dag": True,
    "tamper_tail": True,
    "edge_mismatch": True,
    "missing_dependency": True,
    "cycle": True,
    "blocked_surfaced": True,
    "empty_dag": True,
    "diamond": True,
}

SPEC_MIN = {
    "clean_dag": True,
    "tamper_tail": False,
    "edge_mismatch": False,
    "missing_dependency": False,
    "cycle": False,
    "blocked_surfaced": False,
    "empty_dag": False,
    "diamond": False,
}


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


def _clean_nodes():
    return [
        _train_nodes(),
        _ft_nodes("finetune", "finetune", deps=[["train", None]]),
    ]


def _clean_record(relpath="runs/clean/receipt.json"):
    return sp.make_record(relpath, _clean_nodes())


def _chain_with_clean_record():
    record = _clean_record()
    chain = sp.build_chain([record], SPEC_MIN)
    return chain, record


# --- strict_load -----------------------------------------------------------


def test_strict_load_accepts_plain_object():
    obj = sp.strict_load('{"a": 1, "b": [true, null, "x"]}')
    assert obj == {"a": 1, "b": [True, None, "x"]}


def test_strict_load_refuses_duplicate_keys():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": 1, "a": 2}')
    assert "STRICT_LOAD_DUPLICATE_KEY" in str(caught.value)


def test_strict_load_refuses_nan():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": NaN}')
    assert "STRICT_LOAD_NONFINITE" in str(caught.value)


def test_strict_load_refuses_infinity():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": Infinity}')
    assert "STRICT_LOAD_NONFINITE" in str(caught.value)


def test_strict_load_refuses_neg_infinity():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": -Infinity}')
    assert "STRICT_LOAD_NONFINITE" in str(caught.value)


def test_strict_load_refuses_malformed_text():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": 1,,}')
    assert "STRICT_LOAD_MALFORMED" in str(caught.value)


def test_strict_load_refuses_non_string():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load({"a": 1})
    assert "STRICT_LOAD_MALFORMED" in str(caught.value)


# --- normalize_relpath ------------------------------------------------------


def test_normalize_backslash_to_posix():
    assert sp.normalize_relpath("runs\\clean\\receipt.json") == "runs/clean/receipt.json"


def test_normalize_refuses_drive_prefix():
    with pytest.raises(sp.ChainError) as caught:
        sp.normalize_relpath("C:/runs/receipt.json")
    assert "RELPATH_DRIVE_PREFIX_REFUSED" in str(caught.value)


def test_normalize_refuses_absolute():
    with pytest.raises(sp.ChainError) as caught:
        sp.normalize_relpath("/runs/receipt.json")
    assert "RELPATH_ABSOLUTE_REFUSED" in str(caught.value)
    with pytest.raises(sp.ChainError):
        sp.normalize_relpath("\\runs\\receipt.json")


def test_normalize_refuses_traversal():
    with pytest.raises(sp.ChainError) as caught:
        sp.normalize_relpath("runs/../receipt.json")
    assert "RELPATH_TRAVERSAL_REFUSED" in str(caught.value)


def test_normalize_refuses_empty_and_non_string():
    with pytest.raises(sp.ChainError):
        sp.normalize_relpath("")
    with pytest.raises(sp.ChainError):
        sp.normalize_relpath(None)


def test_normalize_refuses_empty_component():
    with pytest.raises(sp.ChainError) as caught:
        sp.normalize_relpath("runs//receipt.json")
    assert "RELPATH_MALFORMED" in str(caught.value)


# --- make_record -----------------------------------------------------------


def test_make_record_runs_engine_and_embeds_report():
    record = _clean_record()
    report = record["recorded_report"]
    assert record["relpath"] == "runs/clean/receipt.json"
    assert report["schema"] == sp.RUN_SCHEMA
    assert report["state"] == "MEASURED"
    dag = report["dag"]
    assert dag["ok"] is True
    assert dag["node_count"] == 2
    assert dag["edge_count"] == 1
    assert dag["order"] == ["train", "finetune"]
    assert dag["blocked_nodes"] == []
    assert dag["first_break"] is None
    assert dag["node_results"]["train"]["chain_ok"] is True
    assert dag["node_results"]["train"]["depth"] == 2
    assert sp._hash_is_hex64(dag["node_results"]["train"]["head"])
    assert set(report["statements"]) == {"train", "finetune"}


def test_make_record_report_matches_direct_engine_call():
    record = _clean_record()
    chain = UnifiedReceiptChain()
    for kernel, op, attrs in _train_nodes()["ops"]:
        chain.emit(kernel, op, attrs)
    train_head = chain.head()
    dag = ProvenanceDAG()
    dag.add_node(ProvenanceNode("train", chain.to_json()))
    ft_chain = UnifiedReceiptChain()
    ft_chain.emit("governed_norm", "rms_norm", {"step": "finetune", "in_shape": [4, 64], "eps": 1e-06})
    dag.add_node(ProvenanceNode("finetune", ft_chain.to_json(), deps=[("train", train_head)]))
    expected = dag.verify_dag()
    assert record["recorded_report"]["dag"] == expected
    stmt = statement_from_chain(chain, decision="ALLOWED")
    import hashlib  # local: statement digest idiom under test

    digest = hashlib.sha3_256(
        json.dumps(stmt, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    assert record["recorded_report"]["statements"]["train"] == {"subject": train_head, "digest": digest}


def test_make_record_report_omits_unhashed_ts():
    record = _clean_record()

    def walk(obj):
        if isinstance(obj, dict):
            for key, value in obj.items():
                assert key != "ts", "un-hashed wall-clock metadata leaked into the record"
                walk(value)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(record["recorded_report"])  # deterministic projection, offline replay
    walk(record["nodes"])


def test_make_record_breaks_are_valid_evidence():
    record = sp.make_record(
        "runs/tampered/receipt.json",
        [
            _train_nodes(),
            _ft_nodes("finetune", "finetune", tamper=True, deps=[["train", None]]),
        ],
    )
    dag = record["recorded_report"]["dag"]
    assert dag["ok"] is False
    assert dag["first_break"]["kind"] == "chain_integrity"
    assert dag["first_break"]["node_id"] == "finetune"
    assert sp.replay_record(record)["parity"] is True  # reproducing the break passes


def test_make_record_missing_dependency_is_valid_evidence():
    record = sp.make_record(
        "runs/missing/receipt.json",
        [
            _train_nodes(),
            _ft_nodes("consumer", "consume", deps=[["ghost", "0" * 64]]),
        ],
    )
    dag = record["recorded_report"]["dag"]
    assert dag["ok"] is False
    assert dag["first_break"]["kind"] == "missing_dependency"
    assert dag["node_results"] == {}
    assert dag["order"] == []
    assert sp.replay_record(record)["parity"] is True


def test_make_record_cycle_is_valid_evidence():
    record = sp.make_record(
        "runs/cycle/receipt.json",
        [
            _ft_nodes("a", "step-a", deps=[["b", None]]),
            _ft_nodes("b", "step-b", deps=[["a", None]]),
        ],
    )
    dag = record["recorded_report"]["dag"]
    assert dag["ok"] is False
    assert dag["first_break"]["kind"] == "cycle"
    assert sp.replay_record(record)["parity"] is True


def test_make_record_blocked_surfaced_not_dropped():
    record = sp.make_record(
        "runs/blocked/receipt.json",
        [
            _train_nodes(),
            _ft_nodes("eval", "evaluate", deps=[["train", None]], verdict="BLOCKED"),
        ],
    )
    dag = record["recorded_report"]["dag"]
    assert dag["ok"] is True  # honest-BLOCKED does not fail the DAG
    assert dag["blocked_nodes"] == ["eval"]
    assert dag["node_results"]["eval"]["verdict"] == "BLOCKED"
    assert sp.replay_record(record)["parity"] is True


def test_make_record_empty_nodes_is_measured_zero():
    record = sp.make_record("runs/empty/receipt.json", [])
    report = record["recorded_report"]
    assert report["state"] == "MEASURED"
    assert report["dag"]["ok"] is True
    assert report["dag"]["node_count"] == 0
    assert report["dag"]["order"] == []
    assert report["statements"] == {}
    assert sp.replay_record(record)["parity"] is True  # honest zero, parity PASS


def test_make_record_emit_refused_is_valid_evidence(monkeypatch):
    class RefusingChain:
        def emit(self, kernel, op, attrs):
            raise ValueError("receipt attrs refused by engine under test")

    monkeypatch.setattr(sp, "UnifiedReceiptChain", RefusingChain)
    record = sp.make_record("runs/refused/receipt.json", [_train_nodes()])
    report = record["recorded_report"]
    assert report["state"] == "EMIT_REFUSED"
    assert report["error"] == "ValueError"
    assert report["detail"] == "receipt attrs refused by engine under test"
    assert sp.replay_record(record)["parity"] is True  # reproducing the refusal passes


def test_make_record_refuses_nonfinite_attrs():
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record(
            "runs/x/receipt.json",
            [
                {
                    "node_id": "n",
                    "ops": [["energy_core", "measure_energy", {"label": "ESTIMATED", "joules": float("inf")}]],
                    "deps": [],
                    "verdict": "ALLOWED",
                }
            ],
        )
    assert "OPS_NONFINITE_REFUSED" in str(caught.value)


def test_make_record_refuses_non_list_nodes():
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", "not-a-list")
    assert "NODES_MALFORMED" in str(caught.value)


def test_make_record_refuses_non_dict_node():
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [_train_nodes(), 42])
    assert "NODE_MALFORMED" in str(caught.value)


def test_make_record_refuses_missing_node_field():
    node = _train_nodes()
    del node["verdict"]
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "NODE_MISSING_FIELD:verdict" in str(caught.value)


def test_make_record_refuses_bad_verdict():
    node = _train_nodes()
    node["verdict"] = "MAYBE"
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "VERDICT_MALFORMED" in str(caught.value)


def test_make_record_refuses_duplicate_node_id():
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [_train_nodes(), _train_nodes()])
    assert "DUPLICATE_NODE_ID" in str(caught.value)


def test_make_record_refuses_empty_node_id():
    node = _train_nodes()
    node["node_id"] = ""
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "NODE_ID_MALFORMED" in str(caught.value)


def test_make_record_refuses_bad_ops_shape():
    node = _train_nodes()
    node["ops"] = "not-a-list"
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "OPS_MALFORMED" in str(caught.value)


def test_make_record_refuses_bad_ops_entry():
    node = _train_nodes()
    node["ops"] = [["governed_norm", "rms_norm"], 42]
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "OPS_ENTRY_MALFORMED" in str(caught.value)


def test_make_record_refuses_bad_deps_shape():
    node = _ft_nodes("finetune", "finetune", deps=[["train", None]])
    node["deps"] = "not-a-list"
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "DEPS_MALFORMED" in str(caught.value)


def test_make_record_refuses_bad_dep_entry():
    node = _ft_nodes("finetune", "finetune", deps=[["train"]])
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "DEP_ENTRY_MALFORMED" in str(caught.value)


def test_make_record_refuses_bad_dep_head():
    node = _ft_nodes("finetune", "finetune", deps=[["train", "xyz"]])
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "DEP_HEAD_MALFORMED" in str(caught.value)


def test_make_record_refuses_non_bool_tamper():
    node = _train_nodes()
    node["tamper"] = 1
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "TAMPER_NOT_BOOL" in str(caught.value)


def test_make_record_refuses_tamper_on_empty_node():
    node = {
        "node_id": "empty",
        "ops": [],
        "deps": [],
        "verdict": "ALLOWED",
        "tamper": True,
    }
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "TAMPER_EMPTY_REFUSED" in str(caught.value)


def test_make_record_refuses_unresolved_dep_head():
    node = _ft_nodes("consumer", "consume", deps=[["ghost", None]])
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/receipt.json", [node])
    assert "DEP_HEAD_UNRESOLVED" in str(caught.value)


def test_make_record_normalizes_relpath():
    record = sp.make_record("runs\\clean\\receipt.json", _clean_nodes())
    assert record["relpath"] == "runs/clean/receipt.json"


def test_make_record_deterministic():
    one = _clean_record()
    two = _clean_record()
    assert sp.canonical(one) == sp.canonical(two)


def test_make_record_explicit_head_mismatch_is_valid_evidence():
    record = sp.make_record(
        "runs/mismatch/receipt.json",
        [
            _train_nodes(),
            _ft_nodes("finetune", "finetune", deps=[["train", "f" * 64]]),
        ],
    )
    dag = record["recorded_report"]["dag"]
    assert dag["ok"] is False
    assert dag["first_break"]["kind"] == "edge_mismatch"
    assert sp.replay_record(record)["parity"] is True


# --- replay / record_id ----------------------------------------------------


def test_replay_parity_pass_on_honest_record():
    assert sp.replay_record(_clean_record())["parity"] is True


def test_replay_parity_fail_on_tampered_report():
    record = _clean_record()
    record["recorded_report"]["dag"]["ok"] = False  # forged break = forgery
    assert sp.replay_record(record)["parity"] is False


def test_replay_parity_fail_on_tampered_ops():
    record = _clean_record()
    record["nodes"][0]["ops"][0][2]["step"] = "forged"
    assert sp.replay_record(record)["parity"] is False


def test_replay_parity_fail_on_upgraded_state():
    record = sp.make_record(
        "runs/tampered/receipt.json",
        [
            _train_nodes(),
            _ft_nodes("finetune", "finetune", tamper=True, deps=[["train", None]]),
        ],
    )
    record["recorded_report"]["dag"]["ok"] = True  # break upgraded = forgery
    assert sp.replay_record(record)["parity"] is False


def test_replay_rejects_missing_fields():
    record = _clean_record()
    del record["recorded_report"]
    with pytest.raises(sp.ChainError) as caught:
        sp.replay_record(record)
    assert "RECORD_MISSING_FIELD" in str(caught.value)


def test_record_id_changes_on_tamper():
    record = _clean_record()
    before = sp.record_id(record)
    record["nodes"][0]["ops"][0][2]["step"] = "forged"
    assert sp.record_id(record) != before


# --- build_chain -----------------------------------------------------------


def test_build_chain_basic_fields():
    chain, _ = _chain_with_clean_record()
    assert chain["kind"] == sp.CHAIN_KIND
    assert chain["spec"] == SPEC_MIN
    assert chain["prev"] == sp.GENESIS == KERNEL_GENESIS
    assert chain["signature"] == sp.UNSIGNED_HONEST
    assert chain["production_admission"] == "NOT_EVALUATED"
    assert chain["lambda_status"] == sp.LAMBDA_STATUS
    assert chain["labels"] == sp.LABELS_HONESTY["labels"]
    assert len(chain["records"]) == 1


def test_build_chain_inputs_are_record_hashes():
    chain, record = _chain_with_clean_record()
    assert chain["inputs"]["runs/clean/receipt.json"] == sp.record_id(record)


def test_build_chain_refuses_empty_records():
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([], SPEC_MIN)
    assert "BUILD:NO_RECORDS" in str(caught.value)


def test_build_chain_refuses_non_bool_spec():
    spec = dict(SPEC_MIN)
    spec["clean_dag"] = 1
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([_clean_record()], spec)
    assert "SPEC_FLAG_NOT_BOOL" in str(caught.value)


def test_build_chain_refuses_unknown_spec_flag():
    spec = dict(SPEC_MIN)
    spec["extra_flag"] = True
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([_clean_record()], spec)
    assert "SPEC_UNKNOWN_FLAG" in str(caught.value)


def test_build_chain_refuses_missing_spec_flag():
    spec = dict(SPEC_MIN)
    del spec["clean_dag"]
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([_clean_record()], spec)
    assert "SPEC_MISSING_FLAG" in str(caught.value)


def test_build_chain_refuses_duplicate_relpath():
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([_clean_record(), _clean_record()], SPEC_MIN)
    assert "BUILD:DUPLICATE_RELPATH" in str(caught.value)


def test_build_chain_prev_linking():
    chain1, _ = _chain_with_clean_record()
    record2 = sp.make_record("runs/second/receipt.json", _clean_nodes())
    chain2 = sp.build_chain([record2], SPEC_MIN, prev=chain1["self_hash"])
    assert chain2["prev"] == chain1["self_hash"]


def test_build_chain_self_hash_blank_idiom():
    chain, _ = _chain_with_clean_record()
    recomputed = copy.deepcopy(chain)
    recomputed["self_hash"] = ""
    expected = sp._sha256_hex(sp._strict_canon(recomputed))
    assert chain["self_hash"] == expected


def test_build_chain_refuses_nonfinite_record():
    record = _clean_record()
    record["recorded_report"]["smuggled"] = float("nan")
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([record], SPEC_MIN)
    assert "NONFINITE_REFUSED" in str(caught.value)


def test_build_chain_seals_break_as_honest_evidence():
    record = sp.make_record(
        "runs/tampered/receipt.json",
        [
            _train_nodes(),
            _ft_nodes("finetune", "finetune", tamper=True, deps=[["train", None]]),
        ],
    )
    chain = sp.build_chain([record], SPEC_MIN)
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "VERIFIED"
    assert verdict["parity_pass"] == 1  # honest breaks verify by parity


# --- verify_receipts -------------------------------------------------------


def test_verify_honest_chain_verified():
    chain, _ = _chain_with_clean_record()
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "VERIFIED"
    assert verdict["fail_reasons"] == []
    assert verdict["n_audited"] == 1
    assert verdict["parity_pass"] == 1
    assert verdict["production_admission"] == "NOT_EVALUATED"
    assert verdict["lambda_status"] == sp.LAMBDA_STATUS


def test_verify_tampered_record_rejects():
    chain, _ = _chain_with_clean_record()
    chain["records"][0]["recorded_report"]["dag"]["ok"] = False
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    # tampering a sealed record breaks the input hash before parity is reached
    assert any("INPUT_HASH_MISMATCH" in r for r in verdict["fail_reasons"])
    assert any("SELF_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_parity_fail_with_consistent_hash():
    # parity-fail path: report tampered but the input hash re-rendered to
    # match, so verification reaches the replay and computes parity False
    chain, _ = _chain_with_clean_record()
    record = chain["records"][0]
    record["recorded_report"]["dag"]["ok"] = False
    chain["inputs"][record["relpath"]] = sp._sha256_hex(sp._strict_canon(record))
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("PARITY_FAIL" in r for r in verdict["fail_reasons"])
    assert verdict["parity_pass"] == 0


def test_verify_tampered_inputs_rejects():
    chain, _ = _chain_with_clean_record()
    chain["records"][0]["nodes"][0]["ops"][0][2]["step"] = "forged"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("INPUT_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_orphan_input_rejects():
    chain, _ = _chain_with_clean_record()
    chain["inputs"]["runs/ghost/receipt.json"] = "0" * 64
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("INPUT_ORPHAN" in r for r in verdict["fail_reasons"])


def test_verify_missing_record_input_rejects():
    chain, _ = _chain_with_clean_record()
    del chain["inputs"]["runs/clean/receipt.json"]
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("INPUT_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_wrong_kind_raises():
    chain, _ = _chain_with_clean_record()
    chain["kind"] = "other/v9"
    with pytest.raises(sp.ChainError) as caught:
        sp.verify_receipts(chain)
    assert "KIND_MISMATCH" in str(caught.value)


def test_verify_forged_signature_rejects():
    chain, _ = _chain_with_clean_record()
    chain["signature"] = "MERKLE_SIGNED_BY_SOMEONE"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("SIGNATURE_NOT_UNSIGNED_HONEST" in r for r in verdict["fail_reasons"])


def test_verify_self_hash_mismatch_rejects():
    chain, _ = _chain_with_clean_record()
    chain["self_hash"] = "f" * 64
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("SELF_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_lambda_status_tamper_rejects():
    chain, _ = _chain_with_clean_record()
    chain["lambda_status"] = "Conjecture 2 (upgraded by this chain)"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("SELF_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_bad_prev_rejects():
    chain, _ = _chain_with_clean_record()
    chain["prev"] = "xyz"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("PREV_MALFORMED" in r for r in verdict["fail_reasons"])


def test_verify_non_dict_raises():
    with pytest.raises(sp.ChainError) as caught:
        sp.verify_receipts(["not", "a", "chain"])
    assert "VERIFY:CHAIN_MALFORMED" in str(caught.value)


def test_verify_production_admission_stays_not_evaluated():
    chain, _ = _chain_with_clean_record()
    chain["production_admission"] = "ADMIT"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    # the honest verdict itself never carries admission
    assert verdict["production_admission"] == "NOT_EVALUATED"


def test_verify_wall_ms_reported_never_gates():
    chain, _ = _chain_with_clean_record()
    verdict = sp.verify_receipts(chain)
    assert verdict["wall_ms"] is None or isinstance(verdict["wall_ms"], (int, float))
    assert verdict["decision"] == "VERIFIED"  # timing never influenced it


def test_verify_rejects_records_without_list():
    chain, _ = _chain_with_clean_record()
    chain["records"] = {"relpath": "runs/clean/receipt.json"}
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("RECORDS_MALFORMED" in r for r in verdict["fail_reasons"])


def test_verify_shape_error_recorded_and_not_audited():
    # a structurally broken record is recorded as a fail reason and never
    # counted as audited; the input hash is re-rendered to match so the
    # verdict comes from the record-shape refusal itself
    chain, _ = _chain_with_clean_record()
    record = chain["records"][0]
    record["nodes"] = "not-a-list"
    record["recorded_report"] = {"state": "FAKE"}
    chain["inputs"][record["relpath"]] = sp._sha256_hex(sp._strict_canon(record))
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("NODES_MALFORMED" in r for r in verdict["fail_reasons"])
    assert verdict["n_audited"] == 0


def test_verify_nonfinite_chain_recorded_not_crashed():
    chain, _ = _chain_with_clean_record()
    chain["records"][0]["recorded_report"]["smuggled"] = float("nan")
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("NONFINITE" in r or "CHAIN_NONFINITE" in r for r in verdict["fail_reasons"])


# --- synth fixtures --------------------------------------------------------


def test_synth_fixture_set_deterministic():
    one = sp.synth_fixture_set(SPEC_ALL)
    two = sp.synth_fixture_set(SPEC_ALL)
    assert sp.canonical(one) == sp.canonical(two)


def test_synth_all_flags_fixture_names():
    names = [name for name, _ in sp.synth_fixture_set(SPEC_ALL)]
    assert names == ["clean", "tampered", "mismatch", "missing", "cycle", "blocked", "empty", "diamond"]


def test_synth_no_fixtures_selected_raises():
    spec = {flag: False for flag in sp.SYNTH_SPEC_FLAGS}
    with pytest.raises(sp.ChainError) as caught:
        sp.synth_fixture_set(spec)
    assert "SYNTH:NO_FIXTURES_SELECTED" in str(caught.value)


def test_synth_fixture_statuses_honest():
    for name, nodes in sp.synth_fixture_set(SPEC_ALL):
        record = sp.make_record("runs/%s/receipt.json" % name, nodes)
        report = record["recorded_report"]
        dag = report["dag"]
        if name == "clean":
            assert report["state"] == "MEASURED"
            assert dag["ok"] is True
            assert dag["node_count"] == 3
        elif name == "tampered":
            assert dag["ok"] is False
            assert dag["first_break"]["kind"] == "chain_integrity"
        elif name == "mismatch":
            assert dag["ok"] is False
            assert dag["first_break"]["kind"] == "edge_mismatch"
        elif name == "missing":
            assert dag["ok"] is False
            assert dag["first_break"]["kind"] == "missing_dependency"
        elif name == "cycle":
            assert dag["ok"] is False
            assert dag["first_break"]["kind"] == "cycle"
        elif name == "blocked":
            assert dag["ok"] is True
            assert dag["blocked_nodes"] == ["eval"]
        elif name == "empty":
            assert dag["ok"] is True
            assert dag["node_count"] == 0
        elif name == "diamond":
            assert dag["ok"] is True
            assert dag["node_count"] == 4
            assert dag["order"] == ["train", "left", "right", "join"]
        # every fixture replays to the same honest report
        assert sp.replay_record(record)["parity"] is True


def test_build_synth_rundir_writes_canonical_files(tmp_path):
    records, relpaths = sp.build_synth_rundir(str(tmp_path), SPEC_ALL)
    assert len(records) == 8
    assert "runs/clean/nodes.json" in relpaths
    assert "runs/empty/nodes.json" in relpaths
    nodes_path = os.path.join(str(tmp_path), "runs", "clean", "nodes.json")
    with open(nodes_path, "r", encoding="utf-8") as handle:
        loaded = json.load(handle)
    assert [n["node_id"] for n in loaded] == ["train", "finetune", "eval"]


def test_synth_rundir_records_replay_parity(tmp_path):
    records, _ = sp.build_synth_rundir(str(tmp_path), SPEC_ALL)
    for record in records:
        assert sp.replay_record(record)["parity"] is True


def test_synth_chain_round_trip_verified(tmp_path):
    records, _ = sp.build_synth_rundir(str(tmp_path), SPEC_ALL)
    chain = sp.build_chain(records, SPEC_ALL)
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "VERIFIED"
    assert verdict["n_audited"] == 8
    assert verdict["parity_pass"] == 8


def test_synth_rundir_refuses_bad_root():
    with pytest.raises(sp.ChainError) as caught:
        sp.build_synth_rundir("", SPEC_ALL)
    assert "SYNTH:ROOT_MALFORMED" in str(caught.value)


# --- probes ----------------------------------------------------------------


def test_probe_engines_measures_ten_controls():
    result = sp.probe_engines()
    assert result["n_total"] == 10
    assert [p["probe"] for p in result["probes"]][0] == "c1_emit_determinism"
    assert [p["probe"] for p in result["probes"]][-1] == "c10_kernel_surface_complete"


def test_probe_engines_all_ok():
    result = sp.probe_engines()
    assert result["all_ok"] is True
    assert result["n_ok"] == 10


def test_probe_engines_deterministic():
    one = sp.probe_engines()
    two = sp.probe_engines()
    assert sp.canonical(one) == sp.canonical(two)


def test_probe_machine_cpu_number_or_unavailable():
    machine = sp.probe_machine()
    assert isinstance(machine["cpu"], int) or machine["cpu"] == "UNAVAILABLE"


def test_probe_machine_ram_number_or_unavailable():
    machine = sp.probe_machine()
    assert isinstance(machine["ram"], int) or machine["ram"] == "UNAVAILABLE"


def test_labels_honesty_map():
    labels = sp.LABELS_HONESTY["labels"]
    for key in (
        "recorded_report",
        "parity",
        "inputs",
        "self_hash",
        "signature",
        "wall_ms",
        "production_admission",
        "lambda_status",
    ):
        assert key in labels
    assert "NOT_EVALUATED" in labels["production_admission"]
    assert "Conjecture 1" in labels["lambda_status"]


def test_engine_doctrine_untouched_by_port():
    # the port must not have changed the engine it replays
    chain = UnifiedReceiptChain()
    for kernel, op, attrs in _train_nodes()["ops"]:
        chain.emit(kernel, op, attrs)
    ok, depth, first_break = chain.verify()
    assert ok is True and depth == 2 and first_break == -1
    tampered = json.loads(chain.to_json())
    tampered[0]["attrs"]["step"] = "tampered"
    ok2, _, _ = UnifiedReceiptChain.verify_json(
        json.dumps(tampered, sort_keys=True, separators=(",", ":"), allow_nan=False)
    )
    assert ok2 is False  # engine still fails closed on tamper
    dag = ProvenanceDAG()
    dag.add_node(ProvenanceNode("train", chain.to_json()))
    ft = UnifiedReceiptChain()
    ft.emit("governed_norm", "rms_norm", {"step": "finetune"})
    dag.add_node(ProvenanceNode("finetune", ft.to_json(), deps=[("train", "f" * 64)]))
    res = dag.verify_dag()
    assert res["ok"] is False and res["first_break"]["kind"] == "edge_mismatch"
    stmt = statement_from_chain(chain, decision="ALLOWED")
    assert stmt["_type"] == IN_TOTO_STATEMENT_TYPE
    assert stmt["predicateType"] == "https://szl.holdings/governance/v1"
    assert stmt["predicate"]["lambda"]["proven_trust"] is False  # still locked
    assert SLSA_PROVENANCE_TYPE == "https://slsa.dev/provenance/v1"


def test_statements_bind_subject_to_engine_head():
    record = _clean_record()
    chain = UnifiedReceiptChain()
    for kernel, op, attrs in _train_nodes()["ops"]:
        chain.emit(kernel, op, attrs)
    assert record["recorded_report"]["statements"]["train"]["subject"] == chain.head()
