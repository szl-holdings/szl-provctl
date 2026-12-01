# LEADERS-STUDY: szl-provctl (tranche 7a, 2026-12-01)

Status: PROPOSE-ONLY research card. This file is a study proposal, not an approved plan and not an implementation. Nothing here authorizes any change to this repository. Merge or close is an owner decision. Scope: public-surface study (GitHub + published standards). Detection rule: every technique carries a source + an applicability test. Unverifiable claims are marked unverified and are not adopted.

## Repository under study (measured 2026-12-01)

szl-provctl: provenance control CLI (torch-ext + hf/ trees, build.toml, PyPI-style packaging). Fresh docs listing 2026-12-01: docs/ exists with no study of any name; zero open PRs at qualification.

## Domain leaders (provenance / package attestation)

L1. SLSA provenance levels. Source: https://slsa.dev/ . Absorb candidate: map the CLI's provenance generation and verification modes to SLSA build levels as vocabulary, not as certification. Test: every claim of level carries a MEASURED control, else UNAVAILABLE.
L2. in-toto attestation layout (bound artifact metadata). Source: https://github.com/in-toto/attestation . Absorb candidate: subject-digest binding conventions for artifacts the CLI handles. Test: digest mismatch fails closed.
L3. IETF RATS Attested Inference Receipt (AIR), COSE/CWT profile (drafts -00 to -02). Source: https://datatracker.ietf.org/doc/html/draft-tsyrulnikov-rats-attested-inference-receipt/ . Absorb candidate: AIR-shaped envelope alignment for inference provenance paths. Test: unmapped fields fail closed.
L4. PEP 740 package attestation + PyPI Trusted Publisher. Source: https://peps.python.org/pep-0740/ . Absorb candidate: PEP 740-style publish attestations for the estate PyPI surface. NOTE: PyPI Trusted Publisher grants are OWNER-CREDENTIAL and standing-held; this card proposes nothing that touches them.

## UNAPPROVED absorb candidates (none approved by this card)

A1. Verification-mode conformance vectors (tampered provenance, wrong subject, unsigned claim). A2. SLSA vocabulary crosswalk in docs (crosswalk not certification). A3. Publish-attestation checklist for future releases (owner-gated where credentials are involved). A4. HF-tree provenance notes aligned with the estate's MEASURED-only doctrine.

## Honest gaps

No adversarial audit exists. Admin resistance UNVERIFIED. Benchmarks: none. Energy/carbon: UNAVAILABLE (not measured). Release status at study time UNVERIFIED beyond packaging layout. This study is UNSIGNED and is not an authorization artifact, not Khipu, not a merge approval. Same-day observations can drift; re-verify before any use.

## Doctrine preserves

Provenance is evidence, never authorization. Fail-closed stays the default. Credential-touching operations remain owner-gated. MEASURED-only claims. Research pilot only; no obligation, no deadline.
