# DRF — Decision Reasoning Format

**Draft Specification v0.4.0**

---

## Purpose

DRF (Decision Reasoning Format) is a vendor-neutral, machine-readable format for representing technical and strategic decisions together with their explicit reasoning.

It is designed to:

- **Capture how and why** a decision was made, not just the outcome
- **Enable auditability**, traceability, and post-hoc analysis
- **Be usable by humans**, automation, and AI systems
- **Remain independent** from any specific LLM, tool, or platform

> **DRF is not a prompt format.**
> It is a structured artifact representing a completed (or in-progress) decision process.

---

## Conformance

The key words MUST, MUST NOT, REQUIRED, SHALL, SHOULD, SHOULD NOT, RECOMMENDED,
MAY, and OPTIONAL in this document and in the companion documents listed under
[See Also](#see-also) are to be interpreted as described in
[RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

Normative content is split across three documents, and it is worth being precise
about which one governs what:

| Document | Governs |
|----------|---------|
| [`drf-schema.json`](../schema/drf-schema.json) | The structure of a single document: which fields exist, their types, which are required. A document that fails this schema is not DRF |
| [`validation-rules.md`](./validation-rules.md) | Semantics the schema cannot express: lifecycle transitions, cross-document references, temporal ordering, uniqueness |
| [CRF specification](../../crf/spec/crf-specification.md), "Context Output Semantics" | What `context_validation.context_outputs` does to the context graph, and when |
| This document | Purpose, the data model, versioning, document identity, and how DRF relates to adjacent formats |

Where this document and the schema appear to disagree, the schema wins, and the
disagreement is a bug worth reporting.

The schema uses JSON Schema draft-07, in which `format` is an annotation that a
validator may or may not check. Every constraint conformance depends on is
therefore also stated with `pattern`, `type`, or `enum`: a document that
passes any draft-07 validator, with or without format checking, has the
structure DRF requires. Validators SHOULD still enable format checking, which
additionally checks timestamps and dates. A per-field reference is maintained in
the [DRF README](../README.md#field-reference).

---

## Design Principles

### Reasoning First
Decisions must expose assumptions, tensions, and reasoning paths explicitly.

### Separation of Concerns
- DRF defines **representation**
- Engines, tools, or AI systems define **generation**

### Deterministic Structure
The same decision should serialize into a predictable structure.

### Human + Machine Readable
YAML/JSON first, natural language only where unavoidable.

### Domain-Agnostic Core
Domain-specific reasoning can be layered without changing the core spec.

---

## Core Concepts

A DRF document represents a **decision session**, composed of:

| Component | Description |
|-----------|-------------|
| **Decision Context** | What is being decided, under which constraints and goals |
| **Cognitive State** | The current phase of reasoning (exploration, analysis, synthesis, decision) |
| **Reasoning Applied** | Explicit reasoning patterns used (operational, risk-based, counterfactual, etc.) |
| **Interventions** | Key questions, challenges, or prompts that shaped the reasoning |
| **Assumptions** | Explicit or implicit premises accepted during the decision |
| **Unresolved Tensions** | Known trade-offs or risks left open or accepted |
| **Synthesis** | The consolidated outcome: decision, rationale, and next steps |

---

## High-Level Structure

```yaml
# doc-check: skip
# A field-name skeleton, not a valid document: every value is intentionally blank.
drf_version:              # required

decision:
  id:
  title:
  domain:
  intent:

context:
  constraints:
  objectives:
  environment:

cognitive_state:
  phase:
  confidence:

reasoning:
  patterns_applied:
  notes:

interventions:
  - id:
    type:
    content:

assumptions:
  - description:
    confidence:

unresolved_tensions:
  - description:
    impact:

synthesis:                # required once the phase reaches synthesis/decision
  decision:
  rationale:
  follow_ups:
  alternatives:

context_validation:       # optional; links the decision to CRF entities
  validated_at:
  context_refs:
  context_outputs:

meta:
  created_at:
  decided_at:             # when the outcome was reached
  updated_at:
  status:
  actors:
  source:
```

This structure is illustrative; the [JSON Schema](../schema/drf-schema.json)
defines required vs optional fields, and the
[field reference](../README.md#field-reference) documents each one.

---

## Data Model

A DRF document is **JSON data**: objects, arrays, strings, numbers, booleans,
and null. YAML is the usual way to write it, and is read under the YAML 1.2
core schema, so that a document means the same thing in every parser:

- Only `true` and `false` are booleans. An unquoted `yes`, `no`, `on`, or `off`
  is a string - which, in a boolean field, is a schema error.
- Timestamps and dates are **strings** in RFC 3339 form. An unquoted timestamp
  is still a string under YAML 1.2; a YAML 1.1 parser (PyYAML, for one) would
  turn it into a date object instead, so timestamps SHOULD be quoted.
- YAML tags, and any construct with no JSON equivalent, MUST NOT be used.

Quoting every string value, as the examples in this repository do, makes a
document read the same under YAML 1.1 and 1.2. The repository's tooling parses
with a YAML 1.2 core-schema loader.

---

## Versioning and Compatibility

DRF and CRF are versioned **together**: a given release defines both, and
`drf_version` and `crf_version` carry the same version number. A CRF entity
embedded in a DRF document (`context_outputs[].entity_data`) is interpreted
under the CRF version equal to the document's `drf_version`.

Versions follow [Semantic Versioning](https://semver.org/). Before 1.0.0, a
**minor** release may break documents valid under the previous minor (0.3 to
0.4); a patch release does not. Accordingly:

- Each schema accepts only its own minor line: the 0.4 schema requires
  `drf_version` to match `0.4.x`. A 0.3.x document is validated with the 0.3
  schema, never with the 0.4 one, and is migrated by following the changelog
  and changing its version field.
- A consumer selects the schema by the document's `major.minor`, and SHOULD
  report a document whose version is newer than any it supports rather than
  validating it against an older schema.
- Every released schema is published at a URL that never changes:
  `https://raw.githubusercontent.com/reasoning-formats/reasoning-formats/v{version}/drf/schema/drf-schema.json`,
  which is also its `$id`.
- A document MAY name its schema in a root `$schema` field, so that editors
  and generic validators apply the right version without guessing from the
  filename.

---

## Document Identity and Revisions

`decision.id` identifies a **decision**, not a revision of a file. Editing a
document - adding an intervention, moving it from `review` to `approved`,
fixing a typo - keeps its id; `meta.updated_at` records the edit. This is what
lets the lifecycle in the validation rules be observed over time.

Once a decision is `approved`, its outcome does not change in place. A
different outcome is a different decision: a new document with a new id, that
`supersedes` the old one, which becomes `superseded`. Corrections that leave
the outcome as it was are ordinary edits.

Two documents describing the same decision - a standalone version and a
context-aware version, say - are still two documents, with two ids, linked by
`related_to`.

### Timestamps

| Field | Meaning |
|-------|---------|
| `meta.created_at` | When the document was started |
| `meta.decided_at` | When the outcome was reached: the decision was approved or rejected. Context outputs take effect as of this moment |
| `meta.updated_at` | The last edit, which may postdate the decision (a correction, a link to a successor) |
| `context_validation.validated_at` | When the decision was checked against its context |

### Rejected Decisions

A `rejected` document still records a `synthesis`. Its `decision` is the
proposal as it stood when it was rejected, and its `rationale` is why it was
rejected; the case that had been made *for* it stays in `reasoning`,
`assumptions`, and the interventions.

---

## Retracted Positions

An entry in `synthesis.alternatives[]` normally records an option that was
evaluated and not chosen. Some entries are different in kind: they are
positions the author actually held during the session and then abandoned when
something in the reasoning defeated them. That is not the same epistemic event,
and conflating the two loses the most informative part of the record.

DRF distinguishes them with `retracted_by`, which names the intervention that
withdrew the position:

```yaml
interventions:
  - id: "int-obs-002"
    type: "challenge"
    content: "Self-hosted means we become our own observability vendor. With 2 platform engineers, who observes the observers?"
    source: "VP Engineering"
    impact: "Shifted preference from self-hosted to managed; operational risk too high for team size"

synthesis:
  alternatives:
    - decision: "Self-host the observability stack"
      rationale_against: "A 2-person team cannot sustain the operational burden."
      retracted_by: "int-obs-002"
```

Rules:

- `retracted_by` MUST be the `id` of an intervention in the **same** document.
  Retraction across documents is supersession, and belongs in
  `decision.related_decisions` with `supersedes` / `superseded_by`.
- Its presence is what marks the entry as a position once held. An alternative
  without it makes no claim either way.
- Who held the position is not repeated here: it follows from the
  `source` and `impact` of the referenced intervention.

The dangling-reference check is `retracted_by_resolves` in the
[validation rules](./validation-rules.md).

---

## Constraint Sources

`context.constraints[].source` is deliberately an **open string**, not an
enumeration. The examples in this repository use `technical`, `regulatory`,
`business`, and `budget` consistently, and that consistency is a convention of
the examples rather than a rule of the format.

The following vocabulary is RECOMMENDED, and is a registry rather than a
constraint - a document that uses other values is fully conformant:

| Value | Origin of the constraint |
|-------|--------------------------|
| `technical` | Properties of the systems or technologies involved |
| `regulatory` | Law, regulation, or a compliance regime |
| `legal` | Contracts, licensing, intellectual property |
| `budget` | Money available |
| `business` | Commercial strategy or commitments |
| `organizational` | Team size, skills, structure, capacity |
| `temporal` | Deadlines and sequencing |
| `security` | Threat model or security posture |
| `physical` | Laws of nature, or an irreducible property of the domain |
| `evidence` | The state of what is known or measurable |

Two reasons the field stays open. Constraints in a scientific, regulatory, or
industrial domain do not decompose into a fixed set - a snow-modelling decision
constrained by atmospheric predictability is not usefully filed under
`technical`. And an enumeration would fix the vocabulary in English, while the
rest of a document's prose is written in whatever language its authors work in.

Tooling SHOULD treat unknown values as valid, and MAY report a document whose
constraint sources are inconsistent with each other.

---

## File Naming

A DRF document SHOULD be stored in a file named `<descriptive-name>.drf.yaml`
(or `.drf.yml` / `.drf.json`). The descriptive part is free-form; the
`.drf` infix is what identifies the file as a DRF document without parsing it.

This is a RECOMMENDATION, not a conformance requirement. A document that
validates against the schema is a valid DRF document whatever its filename, and
no validator rejects a file for being named otherwise.

The reason to follow it is tooling. Editors and language servers decide which
schema to apply from the filename, so a distinctive suffix is what makes
field-name completion, enum suggestions, and inline validation work while the
document is being written. A generic `*.yaml` pattern cannot be used for this,
because it would claim every YAML file in the project.

---

## Intended Use Cases

- Technical architecture decisions
- Infrastructure and platform design
- Security and risk reviews
- Post-mortems and design retrospectives
- AI-assisted decision support
- Audio/meeting transcription → structured decision artifacts

---

## Non-Goals

- Replacing human decision-making
- Acting as a chat or conversational format
- Encoding proprietary business logic
- Enforcing a single reasoning methodology
- **Blocking anything.** Validation against organizational context is advisory
  by design. DRF records that a conflict was found and what was decided about
  it; it never arbitrates the conflict
- **Judging decision quality.** A document can be perfectly valid and describe a
  terrible decision. DRF makes reasoning inspectable so that humans can judge
  it; it has no opinion of its own

---

## Related Work

DRF is informed by but intentionally distinct from existing formats:

### Knowledge Graph Standards (RDF, OWL, JSON-LD)

These W3C standards excel at representing facts and relationships in a semantically interoperable way. DRF chose YAML/JSON over JSON-LD because:

- **Simplicity**: Developers can read/write DRF without learning RDF semantics
- **AI-native**: LLMs can generate and consume DRF more reliably than RDF triples
- **Focus**: DRF captures reasoning processes, not general knowledge

### Decision Ontologies (W3C DO, DecPROV)

The W3C Decision Ontology (2012) and DecPROV extension provide OWL vocabularies for decision modeling. DRF differs in:

- **Cognitive modeling**: DRF explicitly tracks reasoning phases and confidence
- **Intervention capture**: DRF records questions/challenges that shaped thinking
- **Tension preservation**: DRF documents unresolved trade-offs, not just outcomes
- **Prospective use**: DRF supports in-progress decisions, not just retrospective analysis

### Architecture Decision Records (ADRs)

ADRs are prose-based markdown documents popularized by Michael Nygard. DRF provides:

- **Machine-readable structure**: Every field is typed and validatable
- **Reasoning patterns**: Explicit vocabulary for how decisions were reasoned
- **Context integration**: CRF links decisions to organizational facts and policies

### Mapping from ADR and MADR

A team with existing ADRs - [Nygard's format](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions)
or [MADR](https://adr.github.io/madr/) - can carry each section into DRF:

| ADR / MADR | DRF | Notes |
|------------|-----|-------|
| Title | `decision.title` | |
| Status: proposed | `meta.status: review` (or `draft`) | |
| Status: accepted | `meta.status: approved` | |
| Status: rejected | `meta.status: rejected` | |
| Status: deprecated | `meta.status: archived` | DRF has no separate "deprecated"; an outcome that stopped applying without a successor is archived |
| Status: superseded by ADR-N | `meta.status: superseded` + `related_decisions` `superseded_by` | |
| Date / `date` | `meta.decided_at` | `meta.created_at` is when the record was started |
| `decision-makers` | `meta.actors[]` with role `approver` | |
| `consulted` / `informed` | `meta.actors[]` with role `contributor` / `stakeholder` | |
| Context and Problem Statement | `decision.intent`, `context.environment` | |
| Decision Drivers | `context.constraints[]` (hard) and `context.objectives[]` (goals, with priority) | |
| Considered Options | the chosen option in `synthesis.decision`; the others in `synthesis.alternatives[]` | |
| Decision Outcome | `synthesis.decision` + `synthesis.rationale` | |
| Pros and Cons of the Options | `synthesis.alternatives[].rationale_against`, `unresolved_tensions[]` | DRF records why each option lost, not a symmetric pros/cons table |
| Consequences (negative) | `unresolved_tensions[]` | With `impact` and `mitigation` |
| Consequences (follow-up work) | `synthesis.follow_ups[]` | |
| Confirmation | `synthesis.follow_ups[]` | |
| More Information / links to ADRs | `decision.related_decisions[]` | |

What has no ADR counterpart is the reasoning itself: `cognitive_state`,
`reasoning.patterns_applied`, `interventions`, and `assumptions` with their
confidence. A migrated ADR is valid DRF without them, but those are the fields
the format exists for. Positive consequences have no field of their own; they
belong in `synthesis.rationale`.

### Decision Model and Notation (DMN)

DMN (OMG standard) models decision **logic** (rules, tables). DRF models decision **reasoning**—the cognitive process and justification, not the execution logic.

---

## Design Choice: AI-Native Over Semantic Web

DRF prioritizes consumption and generation by AI systems over interoperability with semantic web tooling. This means:

- **Simple YAML/JSON** over RDF triples
- **Explicit field structure** over ontological inference
- **Human + AI readability** over SPARQL queryability

This trade-off enables:
- Direct LLM generation without RDF serialization complexity
- Easy validation with standard JSON Schema tools
- Simpler adoption for development teams

---

## Evolution

DRF is expected to evolve through:

- Public RFC-style discussion
- Reference implementations
- Domain-specific extensions (without breaking core compatibility)

**Backward compatibility and clarity take precedence over rapid expansion.**

---

## Status

This document represents **DRF Draft v0.4.0**.

The goal of this phase is to stabilize the core concepts and structure before formal versioning.

---

## See Also

- [DRF JSON Schema](../schema/drf-schema.json)
- [Validation Rules](./validation-rules.md)
- [CRF Specification](../../crf/spec/crf-specification.md) - Companion format for organizational context
