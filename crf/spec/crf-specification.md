# CRF - Context Reasoning Format

**Version:** 0.3.1
**Status:** Draft
**Companion to:** DRF (Decision Reasoning Format)

---

## Purpose

CRF (Context Reasoning Format) is a graph-based format for representing organizational context that informs and constrains decisions. It serves as a companion format to DRF (Decision Reasoning Format), enabling:

1. **Context-aware decisions** - Decisions can reference organizational policies, facts, and constraints
2. **Conflict detection** - Surface violations of policies or constraints (advisory, not blocking)
3. **Bidirectional updates** - Decisions can create new context or invalidate existing context
4. **Knowledge continuity** - Maintain organizational knowledge across decision cycles

---

## Conformance

The key words MUST, MUST NOT, SHOULD, SHOULD NOT, RECOMMENDED, MAY, and
OPTIONAL are to be interpreted as described in
[RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

| Document | Governs |
|----------|---------|
| [`crf-schema.json`](../schema/crf-schema.json) | The structure of a single CRF document. A document that fails it is not CRF |
| [Validation rules, section 12](../../drf/spec/validation-rules.md#12-crf-entity-validation) | Semantics the schema cannot express: references, acyclicity, provenance, temporal ordering. Shared with DRF, which is why it lives under `drf/spec/` |
| This document | The entity and relationship model, and what DRF context outputs do to the graph |

CRF shares DRF's [data model](../../drf/spec/drf-specification.md#data-model)
(JSON data, YAML read under the 1.2 core schema) and its
[versioning](../../drf/spec/drf-specification.md#versioning-and-compatibility):
both formats are released together and `crf_version` equals the `drf_version`
of the same release.

---

## Design Principles

### 1. Graph-Based Structure
CRF models organizational context as a knowledge graph where:
- **Entities** (nodes) represent discrete pieces of context
- **Relationships** (edges) connect entities with typed semantics
- **Traversal** enables discovery of relevant context for decisions

### 2. Advisory Validation
All validation between CRF and DRF is **advisory**:
- Conflicts are surfaced for human review
- Decisions are never automatically blocked
- Enables explicit acknowledgment of policy violations with justification

### 3. Bidirectional Flow
```
CRF ──────────────► DRF
     context_refs    │
     (validation)    │
                     │ context_outputs
                     │ (creates/updates/invalidates)
                     ▼
CRF ◄────────────── DRF
```

### 4. Evolution via Supersession
When what an entity says stops being true, it is replaced, not rewritten:
- New entities can `supersede` old ones
- Full history maintained through supersession chains
- No explicit version numbers

An entity can still be corrected or refined in place - its owner changes, a
missing attribute is filled in - with an `updates` output or a direct edit
that bumps `provenance.updated_at`. The line is whether the entity would
still describe the same thing: see
[Update or Supersede?](#update-or-supersede).

---

## Document Conventions

### One Entity per Document

A CRF document contains exactly one `entity`. This keeps each document independently validatable and addressable.

### Multiple Entities per File

Related entities MAY be stored in a single file as a **multi-document YAML stream**, with documents separated by `---`:

```yaml
crf_version: "0.3.1"
entity:
  id: "11111111-1111-1111-1111-111111111111"
  type: "organization"
  name: "ACME Corporation"
  provenance:
    source: "manual"
    created_at: "2024-01-01T00:00:00Z"
---
crf_version: "0.3.1"
entity:
  id: "22222222-2222-2222-2222-222222222222"
  type: "organization"
  name: "Platform Engineering"
  provenance:
    source: "manual"
    created_at: "2024-01-01T00:00:00Z"
```

Both documents above are complete and valid; every YAML block in this
specification is validated against the schema in CI by
`scripts/validate-docs.py`, so no example here can drift into something the
schema would reject.

Each document in the stream MUST validate independently against the CRF schema, including its own `crf_version` field. Validators MUST process every document in a stream, not just the first. The repository's [`scripts/validate-examples.py`](../../scripts/validate-examples.py) implements this behavior.

### File Naming

A CRF file SHOULD be named `<descriptive-name>.crf.yaml` (or `.crf.yml` /
`.crf.json`). As with DRF, this is a RECOMMENDATION rather than a conformance
requirement — it exists so editors and language servers can apply the schema
from the filename alone and offer completion and inline validation. A file that
holds a multi-document stream follows the same convention; the suffix describes
the file, not the individual documents inside it.

### Extension Fields

Fields not defined by this specification MUST use the `x_` prefix, and SHOULD
add a namespace: `x_acme_sla`, not `x_sla`. The prefix is accepted on every
object in the format - the document root, `entity`, `attributes`, `validity`,
`relationships[]`, `supersedes`, and `provenance` - and an unprefixed unknown
field is rejected on every one of them.

---

## Entity Types

### Organization
Represents organizational units: companies, divisions, teams.

```yaml
type: organization
attributes:
  org_type: company | division | department | team | squad | working_group
  size: startup | small | medium | large | enterprise
  headcount: integer
  location: string
  industry: string
  compliance_frameworks: [string]
```

**Use cases:**
- Track team structures and ownership
- Document compliance requirements
- Establish organizational constraints

### System
Represents technical systems, applications, and infrastructure.

```yaml
type: system
attributes:
  system_type: application | service | platform | infrastructure | database | integration | tool
  status: planned | development | staging | production | deprecated | decommissioned
  criticality: low | medium | high | critical
  technology_stack: [string]
  hosting: string
  license: string (SPDX identifier, or "proprietary")
  data_classification: public | internal | confidential | restricted
```

`license` records the terms the system is distributed under: an SPDX identifier
where one exists (`Apache-2.0`, `LGPL-3.0-only`, `CeCILL-C`), or `proprietary`
for software with no public license. It belongs here rather than inside
`technology_stack`, which lists technologies - a license buried in that array
corrupts a field consumers use to match on technology.

Licensing is frequently what a decision actually turns on, particularly for
third-party software an organization depends on but does not own, so it is a
first-class attribute rather than something to be inferred from tags or prose.

**Use cases:**
- Document the technical landscape
- Track system dependencies
- Establish data sensitivity constraints

### Policy
Represents rules, guidelines, and constraints.

```yaml
type: policy
attributes:
  policy_type: governance | security | compliance | architectural | operational | financial
  enforcement: mandatory | recommended | advisory
  scope: string (what this applies to)
  rationale: string (why this exists)
  exceptions_process: string
  owner: string
  review_cycle: string
```

**Use cases:**
- Document organizational policies
- Establish guardrails for decisions
- Track policy violations (advisory)

### Fact
Represents environmental facts: contracts, budgets, timelines.

```yaml
type: fact
attributes:
  fact_type: contract | budget | timeline | constraint | metric | event | status
  value: string | number | boolean | object
  unit: string
  confidence: integer (0-100)
  source_reference: string
  verified: boolean
  verified_at: datetime
```

**Use cases:**
- Track hard constraints (budgets, deadlines)
- Document external dependencies (contracts)
- Capture environmental factors

### Architecture
Represents architectural patterns, standards, and decisions.

```yaml
type: architecture
attributes:
  architecture_type: pattern | principle | standard | guideline | reference | decision
  domain: string (data, security, integration, infrastructure, etc.)
  maturity: emerging | established | mature | declining | deprecated
  adoption_status: proposed | pilot | adopted | standard | retiring
  alternatives: [string]
```

**Use cases:**
- Document architectural standards
- Track technology adoption
- Reference prior architectural decisions

### Capability
Represents team skills, tools, and processes.

```yaml
type: capability
attributes:
  capability_type: skill | tool | process | practice | certification
  proficiency: none | beginner | intermediate | advanced | expert
  coverage: integer (0-100, % of team with this capability)
  training_available: boolean
  strategic_importance: low | medium | high | critical
```

**Use cases:**
- Track team skills and gaps
- Document tool proficiency
- Inform resourcing decisions

---

## Relationship Types

| Relationship | Inverse | Description |
|--------------|---------|-------------|
| `owns` | `owned_by` | Ownership relationship |
| `depends_on` | `dependency_of` | Dependency relationship |
| `constrains` | `constrained_by` | A policy, standard, or fact limits the target |
| `invalidates` | `invalidated_by` | The source shows the target no longer holds - a measured fact contradicting an estimated one, an audit finding retiring a standard |
| `part_of` | `contains` | Composition relationship |
| `produces` | `produced_by` | The source generates the target - a system producing a metric, a process producing a report |
| `related_to` | `related_to` | General association (symmetric) |

Every relationship connects two **entities**: `target_id` names an entity, and
a target that is not one is reported (`relationship_target_exists`). A decision
is not an entity. The link from an entity to the decision that created it is
its `provenance.source` (`decision:{uuid}`), and the link from a decision to
the entities it touched is its `context_validation`. Releases before 0.4.0
described `produces` as "decision produces context" and `invalidates` as "fact
invalidates assumption"; neither could be expressed, because neither end is an
entity.

---

## Validation Status Values

When DRF decisions reference CRF context, they must specify a validation status:

| Status | Meaning |
|--------|---------|
| `satisfied` | Decision complies with this context, or touches it without conflicting |
| `violated` | Decision conflicts with this context and the conflict is **unresolved** |
| `acknowledged` | Decision conflicts with this context and the conflict has been **explicitly accepted** by someone with the authority to accept it. `advisory_notes` is required |
| `not_applicable` | Context referenced for completeness but not materially relevant |

What separates `violated` from `acknowledged` is *resolution*, not severity. A
serious exception that has been reviewed, justified, and signed off is
`acknowledged`. A minor conflict nobody has ruled on is `violated`.

`satisfied` is also the right status for context a decision merely affects - an
in-scope system, an owning team, an applicable standard it complies with.
Reaching for `acknowledged` there claims a conflict was accepted when none was
found.

---

## Temporal Validity

Entities may optionally specify temporal bounds:

```yaml
validity:
  valid_from: "2024-01-01T00:00:00Z"  # When this context becomes valid
  valid_until: "2024-12-31T23:59:59Z" # When this context expires
```

**Validation behaviour:**

- No temporal bounds means the entity is always valid.
- When both bounds are present, `valid_until` MUST be later than `valid_from`.
- Whether an entity counts as "expired" is judged **relative to the moment a
  decision validated against it**, not relative to the current date. A decision
  validated in February 2024 against a policy that ran to June 2024 was
  validated correctly, and stays correct however long ago that was.
- Validating against context that had *already* lapsed at the time is a warning
  (`context_temporal_validity`).
- Context that was in force at validation time but has expired *since* is an
  advisory to revalidate (`context_since_expired`), not an error. The decision
  was sound when made; the ground under it has moved.

`crf/examples/policy-no-kubernetes.crf.yaml` is the worked example: its moratorium
has genuinely lapsed, and the EKS decision that validated against it while it
was in force is still reported clean.

---

## Supersession

Context evolves through replacement:

```yaml
supersedes:
  entity_id: "44444444-4444-4444-4444-444444444444"
  reason: "Updated policy to reflect new compliance requirements"
  superseded_at: "2024-03-15T10:00:00Z"
```

**Rules:**
- Superseded entities remain in the graph (for history)
- Only the latest entity in a supersession chain is "active"
- Tooling SHOULD follow supersession chains for validation: a decision that
  validates against an entity which had already been superseded is reported
  (`superseded_entity_inactive`)
- An entity supersedes at most one other. Merging two entities into one is two
  `invalidates` and a `creates`, with the new entity's `description` saying so

### Update or Supersede?

| The change | Use |
|------------|-----|
| A correction, or a refinement that leaves the entity describing the same thing (new owner, a missing attribute, a re-verified value) | `updates`, or a direct edit; bump `provenance.updated_at` |
| What the entity asserts has stopped being true (a policy replaced, a standard retired, a contract renegotiated) | `invalidates` the old entity, `creates` a successor that `supersedes` it |
| A target or plan (proficiency the team aims for, a planned migration) | Neither: a target is not a fact. Record it as a DRF follow-up, or as its own entity whose name says it is a target |

Because `updates` changes an entity in place, a DRF reference records which
entity was checked but not the state it was in. Validators report a reference
to an entity updated after the decision validated against it
(`context_changed_since_validation`).

---

## Provenance

Every entity tracks its origin. The `provenance` field is **required** on every entity, and within it `source` and `created_at` are mandatory:

```yaml
provenance:
  source: "manual"              # or "decision:uuid", "import:system-name", or a URI
  created_at: "2024-01-15T09:00:00Z"
  created_by: "alice@example.com"
  updated_at: "2024-02-20T14:30:00Z"
  updated_by: "bob@example.com"
```

**Source types:**
- `manual` - Human-authored
- `decision:{uuid}` - Created by a DRF decision (via context_outputs)
- `import:{system}` - Imported from external system (CMDB, etc.)
- an absolute URI - the published document, dataset, or page the entity was
  read from, e.g. `https://essd.copernicus.org/articles/14/1707/2022/`

The first three forms are structured and tooling interprets them:
`decision:{uuid}` is resolved against the corpus by
`scripts/validate-semantics.py`. The URI form exists because an entity
describing something outside the organization usually has a citation rather
than an owner, and recording that citation in `source` is more useful than
flattening it to `manual`.

`source` is an open string, so these four forms are a registry rather than an
enumeration; a value outside them is conformant. Records that need more than a
single reference - several sources for one fact - belong in the entity's
`description` or an `x_` field until a future version addresses plurality
across every `source` field in both formats.

---

## Integration with DRF

### Referencing Context (DRF → CRF)

```yaml
# In DRF document
context_validation:
  validated_at: "2024-02-28T10:00:00Z"
  context_refs:
    - context_id: "44444444-4444-4444-4444-444444444444"
      context_type: "policy"
      context_name: "Kubernetes Migration Moratorium"
      validation_status: "acknowledged"
      advisory_notes: "Exception granted by VP Engineering due to business urgency"
```

Note the status. The conflict here has been reviewed and accepted by someone
with the authority to accept it, which makes it `acknowledged`, not `violated`.
`violated` is for conflicts nobody has ruled on yet. See
[Validation Status Values](#validation-status-values) above.

### Producing Context (DRF → CRF)

```yaml
# In DRF document
context_validation:
  context_outputs:
    - action: "creates"
      entity_type: "fact"
      entity_data:
        id: "99999999-9999-4999-8999-999999999999"
        type: "fact"
        name: "EKS Production Environment Live"
        attributes:
          fact_type: "status"
          value: "production"
          verified: true
        provenance:
          source: "decision:a1b2c3d4-e5f6-7890-abcd-ef1234567890"
          created_at: "2024-03-01T17:45:00Z"
      reason: "EKS migration decision establishes new production environment"
```

---

## Context Output Semantics

`context_outputs` is the write path from a decision back into the context graph.
Each action has a different payload and a different effect, and implementations
must agree on all three or the same document will mean different things in
different tools.

| Action | `entity_id` | `entity_data` | Effect |
|--------|-------------|---------------|--------|
| `creates` | **Must be absent** (the id is `entity_data.id`) | **Required**: a complete CRF entity | A new entity enters the graph |
| `updates` | **Required** | **Required**: a partial merge patch | Named fields on the existing entity are replaced |
| `invalidates` | **Required** | **Must be absent** | The existing entity stops applying |

The DRF schema enforces every cell of this table. The semantic validator adds
what a schema cannot see: that a created entity is a valid CRF entity with a
new id, that a patch leaves a valid entity behind, and that `entity_type`
matches.

### When outputs take effect

Outputs describe what the decision does to the graph **once it is made**:

- They take effect when the decision's `meta.status` becomes `approved`, as of
  `meta.decided_at` (falling back to `meta.updated_at`). A tool that applies
  outputs MUST NOT apply those of a `draft`, `review`, or `rejected` document,
  or of one `archived` without ever being approved.
- Superseding a decision does not undo its outputs. A successor that wants to
  reverse them says so with outputs of its own.
- An applied output is recorded in the graph: the entity's
  `provenance.updated_at` / `updated_by` are set to the moment of effect and
  the decision, as described for each action below.

### creates

`entity_data` holds everything that would appear under `entity:` in a
standalone CRF document - `id`, `type`, `name`, and `provenance` included. It is
a complete entity, and it MUST validate against the CRF entity definition. Do
not include `crf_version`: the entity is read under the CRF version equal to the
enclosing document's `drf_version`. Its `id` MUST NOT already exist in the
graph.

The new entity's `provenance.source` SHOULD be `decision:{uuid}` naming the
decision that produced it - this decision, not a related one - which is what
makes the write path auditable in both directions.

### updates

`entity_data` is a **partial merge patch**, not a replacement. Only the fields
present in the patch are changed; every field absent from the patch is left
exactly as it was. Merging is key-by-key at each level of the object:

```yaml
# doc-check: skip
# Existing entity                    Patch                     Result
attributes:                          attributes:               attributes:
  policy_type: "compliance"            owner: "New Owner"        policy_type: "compliance"
  owner: "Old Owner"                                             owner: "New Owner"
  review_cycle: "annually"                                       review_cycle: "annually"
```

Because a patch is not a whole entity, `entity_data` under `updates` will not
validate against the CRF entity definition, and is not expected to: it has no
`id`, `type`, or `name`. The entity being changed is named by `entity_id`.
Applying the patch also sets the entity's `provenance.updated_at` to the
moment of effect and `provenance.updated_by` to `decision:{uuid}`.

Consequences worth stating explicitly:

- **Arrays are replaced, not merged.** A patch that sets `tags` replaces the
  whole list. There is no element-wise array merge, and no way to express
  "append one tag" - send the intended final list.
- **There is no deletion syntax.** A patch cannot remove a field, and MUST NOT
  contain `null` anywhere: under RFC 7396 null would delete, and a value one
  tool deletes and another stores makes the document mean two things. If
  context has genuinely stopped applying, `invalidates` it and `creates` a
  successor that `supersedes` it. Supersession, not mutation, is how CRF
  records that something is no longer true.
- **`id` and `type` are fixed.** A patch MUST NOT contain them. Changing what
  an entity is, is replacing it.
- **The result must be valid.** The entity after the patch MUST still validate
  against the CRF schema.

### invalidates

The entity named by `entity_id` stops applying as of the decision's
`meta.decided_at`. It is not deleted: superseded and invalidated entities stay
in the graph so that past decisions remain interpretable. `entity_data` MUST
NOT be present, because invalidation carries no new data.

Applying an invalidation sets the entity's `validity.valid_until` to that
moment (if it was later or absent), so a reader of the CRF graph alone can see
it. Validators that are given the deciding DRF document treat the entity as
ended from that moment whether or not this has been done yet.

---

## Example Workflow

```
1. CRF contains: Policy "No Kubernetes until mid-2024"
                    │
                    ▼
2. DRF decision: "Migrate to EKS" references policy
                    │
                    ▼
3. Validation: status = "violated" (advisory)
                    │
                    ▼
4. Human review: Acknowledges violation with justification
                    │
                    ▼
5. DRF approved: context_outputs creates new CRF fact
                    │
                    ▼
6. CRF updated: New fact "EKS Production Live"
               Policy may be superseded by new policy
```

---

## Non-Goals

CRF is **not**:
- A CMDB (Configuration Management Database) - though it can integrate with one
- A workflow engine - validation is advisory, not blocking
- A replacement for existing systems - it's a reasoning-focused overlay
- Version control - it uses supersession, not branching/merging

---

## Future Considerations

1. **Query language** - For discovering applicable context
2. **Import adapters** - For popular CMDBs, cloud inventories
3. **Visualization** - Graph-based context exploration
4. **Conflict detection** - Today a decision's author records each conflict
   (`validation_status`); tooling checks references, types, and validity
   windows (`scripts/validate.py`), but does not decide whether a decision
   conflicts with a policy
5. **Conflict resolution** - Patterns for handling violated policies

Proposals already considered and declined, with what would reopen them, are
in [DESIGN-NOTES.md](../../DESIGN-NOTES.md).
