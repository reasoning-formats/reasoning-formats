# DRF and CRF Validation Rules

**Version:** 0.3.1
**Status:** Draft

This document defines the semantic validation rules for DRF and CRF documents
beyond JSON Schema structural validation. Sections 1-11 cover DRF; section 12
covers CRF entities.

## How these rules are enforced

Each rule below is enforced by one of two mechanisms. Neither is optional in
this repository: both run in CI on every push and pull request.

| Mechanism | What it covers | Command |
|-----------|----------------|---------|
| **JSON Schema** | Shape of a single document: required fields, types, enumerations, conditional requirements | `python3 scripts/validate-examples.py` |
| **Semantic validator** | Everything JSON Schema cannot express: cross-document references, temporal ordering, identifier uniqueness, acyclicity, the context write path, advisory consistency | `python3 scripts/validate-semantics.py --strict` |

Both run on your own documents with `python3 scripts/validate.py <paths...>
[--context <dir>]`, which applies the schema and then every semantic rule below.

Every rule carries one of four markers:

| Marker | Meaning |
|--------|---------|
| **(schema)** | Structural; a document that breaks it fails schema validation |
| **(semantic)** | Checked by `scripts/_semantics.py`, whose rule identifiers match the `RULE:` names used here |
| **(stateful)** | Cannot be checked from a document corpus at all; needs a tool that observes documents changing over time |
| **(interpretive)** | Tells a reader how to interpret a field; there is nothing for a validator to check |

`scripts/test-schemas.py` asserts that the fixtures in `tests/invalid/` are
*rejected*, and `scripts/test-semantics.py` that every fixture in
`tests/semantic/` produces the rule and severity it names, so that neither the
schemas nor the semantic rules can be loosened by accident without failing the
build. `tests/valid/` pins documents that must keep passing.

---

## 1. Lifecycle State Transitions

DRF defines the following lifecycle. These transitions are **valid**:

```
draft       → review
draft       → archived      (abandoned before review)
review      → approved
review      → rejected
review      → draft         (sent back for revision)
approved    → superseded
approved    → archived
rejected    → draft         (reopened for revision)
rejected    → archived
superseded  → archived
```

### Invalid Transitions

The following transitions MUST be rejected:

- `draft → approved` (must go through review)
- `draft → superseded` (cannot supersede without approval)
- `archived → *` (archived is terminal)
- `approved → draft` (cannot demote approved decisions)
- `approved → rejected` (cannot reject after approval)

### Validation Rule

```
RULE: state_transition_valid                                       (stateful)
WHEN: meta.status changes from {old} to {new}
THEN: transition must exist in valid_transitions map
ERROR: "Invalid state transition from '{old}' to '{new}'"
```

> **A DRF document cannot be checked against this rule on its own.**
> A document records only its current `meta.status`; it carries no record of
> the status it held previously. This rule is therefore enforceable only by a
> system that observes the same `decision.id` over time - a document store, a
> review workflow, or a git history walk. A validator handed a single file has
> no way to know which transition, if any, just occurred.
>
> Tools that persist DRF documents SHOULD record the prior status alongside the
> document. A document does record *when* it reached its outcome, in
> `meta.decided_at`; a full `meta.status_history` was considered for 0.4.0 and
> deferred - see [DESIGN-NOTES.md](../../DESIGN-NOTES.md).

---

## 2. Confidence Scoring

### Range Validation (schema)

- `cognitive_state.confidence` MUST be integer in range [0, 100]
- `assumptions[].confidence` MUST be integer in range [0, 100]

### Semantic Guidelines (Advisory)

| Confidence | Interpretation |
|------------|----------------|
| 0-25       | High uncertainty; major unknowns |
| 26-50      | Moderate uncertainty; some validation needed |
| 51-75      | Reasonable confidence; minor unknowns |
| 76-90      | High confidence; well-validated |
| 91-100     | Very high confidence; thoroughly validated |

### Consistency Rule

```
RULE: confidence_phase_consistency                                 (semantic)
WHEN: cognitive_state.phase = "decision"
ADVISORY: cognitive_state.confidence SHOULD be >= 50
RATIONALE: Decisions made with <50% confidence should remain in earlier phases

RULE: phase_status_consistency                                     (semantic)
WHEN: meta.status is "approved", "rejected", or "superseded"
ADVISORY: cognitive_state.phase SHOULD NOT still be "exploration" or "analysis"
RATIONALE: A document whose outcome has been ruled on but whose reasoning is
           still exploring was usually not updated after the ruling
```

### The Weakest Assumption

`cognitive_state.confidence` is one number for a whole decision, so it cannot
show that the decision rests on a premise far weaker than itself. A document at
confidence 85 whose load-bearing assumption sits at 30 reads as solid to anyone
- human or agent - who looks only at `cognitive_state`.

```
RULE: confidence_rests_on_weakest_assumption                       (semantic)
WHEN: assumptions[] contains at least one entry with a confidence
ADVISORY: cognitive_state.confidence - min(assumptions[].confidence) SHOULD be <= 30
RATIONALE: A decision is not more solid than the premise it rests on
```

The threshold is a heuristic and the check is deliberately advisory, because
confidence alone does not say whether an assumption is load-bearing: a decision
can be robust to a weak premise it does not depend on. The gap may also be
negative, which is not a finding - an assumption more confident than the
decision around it is unremarkable.

Tooling MUST NOT derive a field from this comparison. A stored
`weakest_assumption_confidence` would go stale the moment an assumption is
edited; validators compute the gap when they run.

---

## 3. Reasoning Pattern Constraints

### Valid Patterns (Enumeration)

**Analytical Patterns:**
- `operational` - How does this work in practice?
- `risk_based` - What could go wrong?
- `counterfactual` - What if we chose differently?
- `comparative` - How does this compare to alternatives?
- `cost_benefit` - What are the trade-offs?

**Cognitive Patterns:**
- `intuitive` - Gut feeling / pattern recognition
- `deliberative` - Careful step-by-step analysis
- `heuristic` - Rule-of-thumb shortcuts
- `systematic` - Comprehensive evaluation
- `creative` - Novel / divergent thinking

**Decision Patterns:**
- `consensus` - Group agreement reached
- `authority` - Decided by designated authority
- `delegation` - Deferred to specialist/team
- `voting` - Majority/weighted vote
- `escalation` - Elevated to higher authority

> **Deprecated spelling.** Releases up to 0.2.0 spelled `counterfactual` as
> `contrafactual`. The misspelling remains a valid enumeration value so that
> existing documents keep validating, and will be removed in 1.0.0. New
> documents MUST use `counterfactual`.

```
RULE: deprecated_pattern_spelling                                  (semantic)
WHEN: reasoning.patterns_applied contains "contrafactual"
ADVISORY: use "counterfactual"; the old spelling is removed in 1.0.0
```

### Order Semantics

```
RULE: patterns_order_meaningful                                    (interpretive)
WHEN: reasoning.patterns_applied contains multiple entries
THEN: first entry = primary pattern, subsequent = supporting
```

---

## 4. Intervention Type Semantics

| Type | Definition | Expected Content |
|------|------------|------------------|
| `question` | Inquiry that prompted exploration | Interrogative statement |
| `challenge` | Objection or counterargument raised | Critical statement with basis |
| `constraint` | New limitation discovered or imposed | Constraint description |
| `insight` | Key realization or discovery | Declarative finding |
| `external_input` | Information from outside the decision process | Citation or reference |

### Validation Rule

```
RULE: intervention_has_impact                                      (semantic)
WHEN: an intervention is present
ADVISORY: impact field SHOULD be populated
RATIONALE: Interventions without documented impact may indicate incomplete reasoning capture
```

---

## 5. Related Decision Relationships

### Relationship Semantics

| Relationship | Meaning | Reciprocal |
|--------------|---------|------------|
| `supersedes` | This decision replaces the referenced one | `superseded_by` |
| `superseded_by` | This decision was replaced by the referenced one | `supersedes` |
| `depends_on` | This decision requires the referenced one | `dependency_of` |
| `dependency_of` | Referenced decision depends on this one | `depends_on` |
| `triggers` | This decision causes or necessitates the referenced one | `triggered_by` |
| `triggered_by` | This decision was caused or necessitated by the referenced one | `triggers` |
| `related_to` | General association (symmetric) | `related_to` |
| `conflicts_with` | Decisions are in tension (symmetric) | `conflicts_with` |

A relationship and its reciprocal state the same edge from opposite ends:
`A depends_on B` and `B dependency_of A` are one dependency. The rules below
read both spellings, so a cycle or a supersession is found whichever end
recorded it.

### Consistency Rules

```
RULE: supersedes_state_consistency                                 (semantic)
WHEN: decision A supersedes decision B (A supersedes B, or B superseded_by A)
WARNING: decision B status SHOULD be "superseded" (or "archived")

RULE: superseded_without_successor                                 (semantic)
WHEN: meta.status = "superseded"
WARNING: some decision SHOULD supersede it - at minimum, the document itself
         SHOULD carry a superseded_by link naming its successor

RULE: circular_dependency_prevention                               (semantic)
WHEN: evaluating depends_on / dependency_of relationships
THEN: no circular dependency chains allowed
ERROR: "circular depends_on chain: {chain}"

RULE: circular_supersession_prevention                             (semantic)
WHEN: evaluating supersedes / superseded_by relationships
THEN: no circular supersession chains allowed
ERROR: "circular supersession chain: {chain}"

RULE: related_decisions_consistent                                 (semantic)
WHEN: one document lists the same target more than once with the same
      relationship, or with both directions of one relationship
      (supersedes + superseded_by, depends_on + dependency_of,
      triggers + triggered_by)
WARNING: each related decision SHOULD be listed once, in one direction

RULE: related_decision_resolves                                    (semantic)
WHEN: a related_decisions[].id is not a decision in the corpus
ADVISORY: expected when the decision lives elsewhere; reported so that a
          mistyped id is visible
```

---

## 6. Assumption Validation

### Required Fields

- `description` - REQUIRED
- `validated` - REQUIRED (boolean)
- `confidence` - OPTIONAL but recommended
- `source` - OPTIONAL but recommended

### Semantic Rules

```
RULE: validated_assumption_confidence                              (semantic)
WHEN: assumption.validated = true
ADVISORY: assumption.confidence SHOULD be >= 60
RATIONALE: Validated assumptions with low confidence indicate validation quality issues

RULE: unvalidated_critical_assumptions                             (semantic)
WHEN: assumption.validated = false AND assumption.confidence >= 80
ADVISORY: High-confidence unvalidated assumptions should be flagged for validation
```

---

## 7. Synthesis Completeness

### When synthesis is required

`synthesis` is not required for every document. A decision still in the
`exploration` or `analysis` phase legitimately has no outcome yet, and forcing
one produces placeholder text that is worse than an absent field.

```
RULE: synthesis_required_when_concluded                            (schema)
WHEN: cognitive_state.phase is "synthesis" or "decision",
      OR meta.status is "approved", "rejected", or "superseded"
THEN: synthesis MUST be present
ERROR: "'synthesis' is a required property"
```

See `drf/examples/draft-vector-database-evaluation.drf.yaml` for a document that
legitimately omits it.

### Required for Approved Decisions

When `meta.status = "approved"`:

```
RULE: approved_synthesis_complete                                  (semantic)
REQUIRED: synthesis.decision (non-empty string)          (schema)
REQUIRED: synthesis.rationale (non-empty string)         (schema)
ADVISORY: synthesis.follow_ups SHOULD have at least one entry
ADVISORY: synthesis.alternatives SHOULD have at least one entry

RULE: approved_without_approver                                    (semantic)
WHEN: meta.status = "approved"
ADVISORY: meta.actors SHOULD name at least one actor with role "approver"
RATIONALE: An approval nobody is recorded as giving cannot be audited
```

### Rejected Decisions

A rejected document still carries a `synthesis` (the schema requires it), and
its fields mean something specific: `synthesis.decision` is the proposal as it
stood when it was rejected, and `synthesis.rationale` is why it was rejected.
The reasons that had been made *for* the proposal stay where they were
recorded - in `reasoning`, `assumptions`, and the interventions.

### Alternatives Ranking

```
RULE: alternatives_ranked                                          (interpretive)
WHEN: synthesis.alternatives contains multiple entries
THEN: order represents ranking (first = highest-ranked alternative)
```

### Retracted Positions

An alternative carrying `retracted_by` claims that a named intervention in the
same document withdrew a position that was actually held. A dangling reference
makes that claim unfollowable, which defeats the purpose of recording it as a
field rather than as prose.

```
RULE: retracted_by_resolves                                        (semantic)
WHEN: synthesis.alternatives[].retracted_by is present
THEN: it MUST equal the id of an intervention in the same document
ERROR: "retracted_by ... is not an intervention in this document"
```

Retraction is scoped to one document by design. A position abandoned across
documents is supersession, and belongs in `decision.related_decisions` with
`supersedes` / `superseded_by` (section 5). See
`drf/examples/build-vs-buy-observability.drf.yaml` for the field in use.

---

## 8. Temporal Consistency

```
RULE: created_before_updated                                       (semantic)
WHEN: meta.updated_at is present (DRF), or provenance.updated_at (CRF)
THEN: created_at <= updated_at
ERROR: "updated_at cannot be before created_at"

RULE: decided_at_ordered                                           (semantic)
WHEN: meta.decided_at is present
THEN: created_at <= decided_at
ERROR: "meta.decided_at is before meta.created_at"

RULE: decided_at_status_consistency                                (semantic)
WHEN: meta.decided_at is present and meta.status is "draft" or "review"
ADVISORY: no outcome has been reached, so there is nothing for decided_at to date

RULE: decided_at_recommended                                       (semantic)
WHEN: meta.status is "approved" or "rejected"
ADVISORY: meta.decided_at SHOULD record when that outcome was reached

RULE: validity_window_ordered                                      (semantic)
WHEN: a CRF entity sets both validity.valid_from and validity.valid_until
THEN: valid_until MUST be later than valid_from
ERROR: "validity.valid_until is not after valid_from"

RULE: intervention_timestamps_ordered                              (semantic)
ADVISORY: interventions SHOULD be ordered chronologically by timestamp
```

Timestamps are RFC 3339, which permits a lowercase `t` and `z` and a leap
second. The semantic validator reads all of them; a timestamp it could not
read would silently switch off every ordering rule that depends on it.

> **Timestamps are only checked when the tooling can check them.**
> `jsonschema` silently skips every `"format": "date-time"` assertion unless the
> `rfc3339-validator` package is installed, which turns a passing validation run
> into a false negative. `scripts/validate-examples.py` refuses to run if that
> support is missing rather than reporting a success it cannot back up. Install
> the pinned dependencies with `pip install -r requirements-dev.txt`.

---

## 9. Extension Field Rules

### Naming Convention

```
RULE: extension_prefix                                             (schema)
WHEN: field name starts with "x_"
THEN: field is treated as extension (permissive validation)
FORMAT: x_{namespace}_{field_name} (RECOMMENDED; the schema only checks "x_")
EXAMPLES: x_acme_audit_id, x_acme_security_classification

RULE: unknown_field_rejected                                       (schema)
WHEN: an unrecognized field does not start with "x_"
THEN: the field is rejected, at every level of both formats: every object in
      both schemas is closed
ERROR: "'{field}' does not match any of the regexes: '^x_'"
```

### Extension Isolation

Extensions MUST NOT:
- Override core field semantics
- Use reserved field names without prefix
- Introduce circular dependencies on core fields

---

## 10. Document Integrity

### UUID Uniqueness

```
RULE: unique_decision_id                                           (semantic)
SCOPE: within a DRF repository/system
THEN: decision.id MUST be globally unique
```

```
RULE: unique_entity_id                                             (semantic)
SCOPE: within a CRF repository/system
THEN: entity.id MUST be globally unique
```

> Two documents describing the same decision - for instance a standalone
> version and a context-aware version - are still two documents and MUST NOT
> share an id. Link them with `related_decisions` instead. The pairs in
> `drf/examples/` and `integration/examples/` demonstrate this.

### Intervention ID Uniqueness

```
RULE: unique_intervention_ids                                      (semantic)
SCOPE: within a single DRF document
THEN: interventions[].id MUST be unique within the document
```

Note that `interventions[].id` is a free-form slug (`int-sec-001`), not a UUID.
It only has to be unique inside its own document.

### Self-Reference

```
RULE: no_self_reference                                            (semantic)
THEN: decision.related_decisions[].id MUST NOT equal decision.id
      entity.relationships[].target_id MUST NOT equal entity.id
      entity.supersedes.entity_id MUST NOT equal entity.id
ERROR: "document references itself"
```

---

## Validation Severity Levels

| Level | Meaning | Behavior |
|-------|---------|----------|
| `ERROR` | Document is invalid | MUST reject |
| `WARNING` | Document is valid but problematic | SHOULD warn |
| `ADVISORY` | Recommendation for best practice | MAY inform |

Validators MUST let a user change the severity of WARNING and ADVISORY rules,
including switching a rule off. ERROR rules are not configurable: they mean the
document is invalid, and a setting does not make it valid. The repository's
tools take `--severity RULE=WARNING|ADVISORY|OFF`.

---

## 11. Context Validation (CRF Integration)

DRF documents may reference CRF (Context Reasoning Format) entities for validation. All context validation is **advisory** - conflicts are surfaced but do not block decisions.

### Context Reference Rules

```
RULE: context_ref_valid_uuid                                       (schema)
WHEN: context_validation.context_refs[].context_id is present
THEN: value MUST be valid UUID format
ERROR: "'{context_id}' does not match '^[0-9a-fA-F]{8}-...'"

RULE: context_ref_resolves                                         (semantic)
WHEN: context_validation.context_refs[] is present
WARNING: context_id SHOULD name an entity in the context graph

RULE: context_ref_type_match                                       (semantic)
WHEN: context_validation.context_refs[] references a CRF entity
WARNING: context_type SHOULD match the actual entity type in CRF

RULE: context_ref_duplicate                                        (semantic)
WHEN: two context_refs[] in one document name the same context_id
WARNING: each entity SHOULD be referenced once, with one validation_status
RATIONALE: Two statuses for one entity leave the result of the validation
           undefined
```

### Validation Status Semantics

| Status | Meaning | Required Fields |
|--------|---------|-----------------|
| `satisfied` | Decision complies with this context, or the context is relevant and raises no conflict | None additional |
| `violated` | Decision conflicts with this context and the conflict is **unresolved** | `advisory_notes` SHOULD explain |
| `acknowledged` | Decision conflicts with this context and the conflict has been **explicitly accepted** by someone with the authority to accept it | `advisory_notes` MUST provide justification |
| `not_applicable` | Context referenced for completeness but not materially relevant | None additional |

The line between `violated` and `acknowledged` is *resolution*, not severity. A
conflict that has been reviewed, justified, and signed off is `acknowledged`
even if it remains a serious exception. A conflict nobody has ruled on yet is
`violated`, even if it looks minor.

`satisfied` is also the correct status for context that a decision affects
without conflicting with - an in-scope system, an owning team. Reaching for
`acknowledged` there overstates the situation: it claims a conflict was
accepted when none was found.

```
RULE: acknowledged_requires_justification                          (schema)
WHEN: context_validation.context_refs[].validation_status = "acknowledged"
THEN: advisory_notes MUST be present
ERROR: "'advisory_notes' is a required property"
RATIONALE: An acceptance with no recorded justification is not an acceptance

RULE: violated_requires_notes                                      (semantic)
WHEN: context_validation.context_refs[].validation_status = "violated"
ADVISORY: advisory_notes SHOULD be populated
RATIONALE: Violations without explanation reduce audit value
```

### Context Output Rules

```
RULE: output_creates_requires_data                                 (schema)
WHEN: context_validation.context_outputs[].action = "creates"
THEN: entity_data MUST be present, holding a complete CRF entity,
      and entity_id MUST NOT be present (the new id is entity_data.id)
ERROR: "'entity_data' is a required property"

RULE: output_updates_requires_id                                   (schema)
WHEN: context_validation.context_outputs[].action in ["updates", "invalidates"]
THEN: entity_id MUST be present; for "updates", entity_data (the patch) too
ERROR: "'entity_id' is a required property"

RULE: output_invalidates_forbids_data                              (schema)
WHEN: context_validation.context_outputs[].action = "invalidates"
THEN: entity_data MUST NOT be present
ERROR: "'entity_data' should not be valid under the given schema"
RATIONALE: Invalidation ends an entity's applicability; it carries no new data

RULE: output_creates_entity_valid                                  (semantic)
WHEN: action = "creates"
THEN: entity_data MUST validate as a CRF entity, under the CRF version equal to
      the document's drf_version
ERROR: "entity_data is not a valid CRF entity"

RULE: output_creates_id_unique                                     (semantic)
WHEN: action = "creates"
THEN: entity_data.id MUST NOT already be an entity in the graph, nor be
      created by another output
ERROR: "creates entity {id}, which already exists"

RULE: output_creates_provenance                                    (semantic)
WHEN: action = "creates"
ADVISORY: entity_data.provenance.source SHOULD be "decision:{decision.id}" -
          this decision, not a related one

RULE: output_entity_type_match                                     (semantic)
WHEN: any output
WARNING: entity_type SHOULD equal entity_data.type (creates) or the type of
         the entity named by entity_id (updates, invalidates)

RULE: output_target_resolves                                       (semantic)
WHEN: context_validation.context_outputs[].entity_id is present
WARNING: the referenced entity SHOULD exist in the context graph

RULE: output_patch_immutable_fields                                (semantic)
WHEN: action = "updates"
THEN: entity_data MUST NOT contain id or type
ERROR: "a patch cannot change id, type"
RATIONALE: Changing what an entity is, is replacing it: invalidates it and
           creates a successor that supersedes it

RULE: output_patch_no_null                                         (semantic)
WHEN: action = "updates"
THEN: entity_data MUST NOT contain null anywhere
ERROR: "the patch contains null"
RATIONALE: Under RFC 7396 null deletes a field; CRF patches have no deletion
           syntax, and a null that one tool deletes and another stores is a
           document that means two things

RULE: output_patch_result_valid                                    (semantic)
WHEN: action = "updates" and the target entity is in the graph
THEN: the entity after applying the patch MUST still be a valid CRF entity
ERROR: "applying the patch to {id} yields an invalid entity"

RULE: output_reason_recommended                                    (semantic)
WHEN: context_validation.context_outputs[] is present
ADVISORY: reason SHOULD be populated
RATIONALE: Documenting why decisions affect context improves traceability
```

The payload shape differs by action, and the difference matters for
interoperability. See "Context Output Semantics" in the
[CRF specification](../../crf/spec/crf-specification.md) for the normative
definition of what `creates`, `updates`, and `invalidates` do to an entity.

### Temporal Validation

```
RULE: context_temporal_validity                                    (semantic)
WHEN: a referenced CRF entity had stopped applying before the moment the
      validation was performed (context_validation.validated_at, falling
      back to meta.decided_at, meta.updated_at, then meta.created_at).
      An entity stops applying at validity.valid_until, or when an approved
      decision invalidates it (as of that decision's meta.decided_at),
      whichever is earlier
WARNING: "Validated against '{context_name}' after it expired on {valid_until}"
RATIONALE: Validating against context that had already lapsed is an error at
           the time it was made, and stays an error forever

RULE: context_not_yet_valid                                        (semantic)
WHEN: a referenced CRF entity has validity.valid_from later than the moment
      the validation was performed
WARNING: "Validated against '{context_name}' before it came into force"

RULE: context_since_expired                                        (semantic)
WHEN: a referenced CRF entity was valid at validation time but has expired since
ADVISORY: "'{context_name}' expired on {valid_until}; consider revalidating"
RATIONALE: The decision was correct when made and does not become retroactively
           wrong, but the ground it stood on has moved

RULE: context_changed_since_validation                             (semantic)
WHEN: a referenced CRF entity's provenance.updated_at is later than the moment
      the validation was performed, and this decision did not itself update
      or invalidate that entity
ADVISORY: "'{context_name}' was updated after this decision validated against
          it; the reference may describe an older state"
RATIONALE: `updates` changes an entity in place, so a reference records an
           entity id but not the state of the entity that was checked

RULE: validated_at_consistency                                     (semantic)
WHEN: context_validation.validated_at is present
WARNING: validated_at SHOULD NOT precede meta.created_at
```

> **Expiry is judged as of the validation, not as of today.**
> A decision made in February 2024 and validated against a policy that ran to
> June 2024 was validated correctly, and a validator run in 2030 must still say
> so. Anchoring the check to wall-clock time instead would make every archived
> decision in the corpus decay into a warning as time passed - a result that
> tells the reader nothing about the decision's quality, only about the date.
> `crf/examples/policy-no-kubernetes.crf.yaml` is the corpus's worked example of
> context that has since expired.

### Policy Violation Handling

All policy violations are advisory. The recommended workflow:

1. **Detection** - Tooling identifies `validation_status: violated`
2. **Review** - Human reviews the conflict
3. **Resolution** - Either:
   - Modify decision to achieve `satisfied`
   - Change status to `acknowledged` with justification
   - Update CRF to supersede the policy
4. **Audit** - All violations (including acknowledged) are logged

```
RULE: approved_with_violations                                     (semantic)
WHEN: meta.status = "approved" AND any context_refs has validation_status = "violated"
WARNING: All violations SHOULD be resolved to "satisfied" or accepted as
         "acknowledged" before approval
RATIONALE: An approved decision that still carries an unresolved violation means
           either the conflict was never ruled on, or it was ruled on and the
           document was not updated to say so. Both are process gaps.
```

---

## 12. CRF Entity Validation

Rules for validating CRF (Context Reasoning Format) documents.

### Entity Type Consistency

```
RULE: attributes_match_type                                        (schema)
WHEN: entity.type is specified
THEN: entity.attributes MUST only contain fields defined for that type,
      or extension fields prefixed with "x_"
ERROR: "Attribute '{field}' not defined for entity type '{type}'"
NOTE: Enforced structurally by the CRF schema (conditional attribute
      definitions selected by entity.type)
```

### Relationship Consistency

```
RULE: relationship_target_exists                                   (semantic)
WHEN: entity.relationships[].target_id is specified
WARNING: Target entity SHOULD exist in the context graph
NOTE: Relationships connect entities. A decision is not an entity; the link
      from an entity to the decision that produced it is
      provenance.source "decision:{uuid}"

RULE: no_self_relationship                                         (semantic)
WHEN: entity.relationships[].target_id equals entity.id
ERROR: "entity relates to itself"

RULE: relationship_inverse_consistency                             (semantic)
WHEN: entity A has relationship R to entity B
ADVISORY: entity B SHOULD have the inverse relationship to A
RATIONALE: Bidirectional relationships improve graph traversability
```

The inverse of each relationship type is fixed; see the table in the
[CRF specification](../../crf/spec/crf-specification.md#relationship-types).
Every edge in `crf/examples/` has its inverse recorded, so the reference corpus
demonstrates the practice it recommends.

### Supersession Rules

```
RULE: supersedes_creates_chain                                     (semantic)
WHEN: entity.supersedes.entity_id is specified
WARNING: Referenced entity SHOULD exist in the context graph
NOTE: A WARNING rather than an ERROR because the superseded entity may live in
      a graph the validator was not given

RULE: no_circular_supersession                                     (semantic)
WHEN: following supersession chain
THEN: Chain MUST be acyclic
ERROR: "circular supersession chain: {chain}"

RULE: superseded_entity_inactive                                   (semantic)
WHEN: a decision validates against entity B after entity A superseded it
      (supersedes.superseded_at, falling back to A's provenance.created_at)
ADVISORY: reference the successor A instead
RATIONALE: Only the latest entity in a chain is active
```

### Provenance Rules

```
RULE: provenance_required                                          (schema)
WHEN: entity is created
THEN: provenance.source and provenance.created_at MUST be present
ERROR: "'provenance' is a required property"

RULE: decision_provenance_format                                   (semantic)
WHEN: provenance.source starts with "decision:"
THEN: Remainder MUST be a valid UUID
ERROR: "'decision:' must be followed by a UUID"

RULE: decision_provenance_resolves                                 (semantic)
WHEN: provenance.source is "decision:{uuid}"
WARNING: the referenced DRF decision SHOULD exist in the corpus
```
