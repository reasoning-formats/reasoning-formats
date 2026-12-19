"""Semantic checks for DRF and CRF documents.

JSON Schema validates the shape of a single document. This module implements
the rules it cannot express: cross-document reference integrity, temporal
ordering, identifier uniqueness, acyclicity, the write path from decisions back
into the context graph, and the advisory DRF-to-CRF consistency checks.

Rule identifiers match the `RULE:` names in drf/spec/validation-rules.md.
Severity follows the table in that document:

    ERROR     document is invalid                  -> always fails a run
    WARNING   valid but problematic                -> fails only with --strict
    ADVISORY  best-practice recommendation         -> reported, never fails

Every check assumes its input has already passed schema validation.

Used by scripts/validate-semantics.py (the repository corpus),
scripts/validate.py (arbitrary paths), and scripts/test-semantics.py.
"""

import copy
import re
from collections import defaultdict
from datetime import datetime, timezone

ERROR, WARNING, ADVISORY, OFF = "ERROR", "WARNING", "ADVISORY", "OFF"
SEVERITIES = (ERROR, WARNING, ADVISORY)
ORDER = {ERROR: 0, WARNING: 1, ADVISORY: 2}

INVERSE = {
    "owns": "owned_by", "owned_by": "owns",
    "depends_on": "dependency_of", "dependency_of": "depends_on",
    "constrains": "constrained_by", "constrained_by": "constrains",
    "invalidates": "invalidated_by", "invalidated_by": "invalidates",
    "part_of": "contains", "contains": "part_of",
    "produces": "produced_by", "produced_by": "produces",
    "related_to": "related_to",
}

# Section 5: each DRF relationship read as a directed edge between decisions.
# `forward` relationships point from this decision to the target; `reverse`
# ones state the same edge from the other end. Normalising both spellings onto
# one edge is what lets `A depends_on B` plus `A dependency_of B` be seen as
# the cycle it is.
DECISION_EDGES = {
    "depends_on": ("depends", "forward"), "dependency_of": ("depends", "reverse"),
    "supersedes": ("supersedes", "forward"), "superseded_by": ("supersedes", "reverse"),
    "triggers": ("triggers", "forward"), "triggered_by": ("triggers", "reverse"),
}

# Section 2: how far cognitive_state.confidence may sit above the least
# confident assumption before the gap is worth pointing out.
CONFIDENCE_GAP_THRESHOLD = 30

DECISION_PREFIX = "decision:"


class Report:
    """Collects findings. `overrides` maps rule -> severity (or OFF).

    ERROR rules cannot be overridden: an ERROR means the document is invalid,
    and a configuration switch does not make it valid. Everything else can be
    raised, lowered, or switched off, as validation-rules.md requires.
    """

    def __init__(self, overrides=None):
        self.findings = []
        self.overrides = overrides or {}

    def add(self, severity, rule, where, message):
        if severity != ERROR and rule in self.overrides:
            severity = self.overrides[rule]
            if severity == OFF:
                return
        if isinstance(where, str):
            where = (where,)
        self.findings.append((severity, rule, tuple(dict.fromkeys(where)), message))

    def count(self, severity):
        return sum(1 for f in self.findings if f[0] == severity)

    def sorted(self):
        return sorted(self.findings, key=lambda f: (ORDER[f[0]], f[1], f[2]))


def ts(value):
    """Parse an RFC 3339 timestamp into an aware datetime, or None.

    RFC 3339 allows a lowercase `t` and `z` and a leap second (`:60`); the
    schema accepts all three, so this parser must too. A timestamp it cannot
    read would silently switch off every ordering rule that depends on it.
    """
    if not isinstance(value, str):
        return None
    text = value.strip().upper().replace("Z", "+00:00")
    text = re.sub(r"(T\d{2}:\d{2}:)60", r"\g<1>59", text)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def is_uuid(value):
    """The same test the schemas apply: canonical 8-4-4-4-12 hex form."""
    return isinstance(value, str) and bool(UUID.match(value))


def validation_moment(doc):
    """When the decision's context validation was performed (section 11)."""
    meta = doc["meta"]
    cv = doc.get("context_validation") or {}
    return (ts(cv.get("validated_at")) or ts(meta.get("decided_at"))
            or ts(meta.get("updated_at")) or ts(meta.get("created_at")))


def effective_moment(doc):
    """When an approved decision's context outputs take effect (CRF spec)."""
    meta = doc["meta"]
    return ts(meta.get("decided_at")) or ts(meta.get("updated_at")) or ts(meta.get("created_at"))


def merge_patch(target, patch):
    """Apply a CRF `updates` patch: key-by-key at every level, arrays replaced."""
    result = copy.deepcopy(target)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_patch(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def contains_null(node):
    if node is None:
        return True
    if isinstance(node, dict):
        return any(contains_null(v) for v in node.values())
    if isinstance(node, list):
        return any(contains_null(v) for v in node)
    return False


def first_error(validator, instance):
    errors = sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path))
    if not errors:
        return None
    e = errors[0]
    location = "/".join(str(p) for p in e.absolute_path) or "<root>"
    return f"{location}: {e.message[:160]}"


# ---------------------------------------------------------------------------
# Section 10: identifiers


def check_uniqueness(rep, drf, crf):
    """RULE: unique_decision_id, unique_entity_id, unique_intervention_ids."""
    by_id = defaultdict(list)
    for where, doc in drf:
        by_id[doc["decision"]["id"].lower()].append(where)
    for value, places in by_id.items():
        if len(places) > 1:
            rep.add(ERROR, "unique_decision_id", places,
                    f"decision.id {value} is reused across {len(places)} documents")

    by_entity = defaultdict(list)
    for where, doc in crf:
        by_entity[doc["entity"]["id"].lower()].append(where)
    for value, places in by_entity.items():
        if len(places) > 1:
            rep.add(ERROR, "unique_entity_id", places,
                    f"entity.id {value} is reused across {len(places)} documents")

    for where, doc in drf:
        seen = defaultdict(int)
        for item in doc.get("interventions", []):
            seen[item["id"]] += 1
        for key, count in seen.items():
            if count > 1:
                rep.add(ERROR, "unique_intervention_ids", where,
                        f"intervention id {key!r} appears {count} times in one document")


# ---------------------------------------------------------------------------
# Section 8: temporal consistency


def check_temporal(rep, drf, crf):
    for where, doc in drf:
        meta = doc["meta"]
        created, updated = ts(meta.get("created_at")), ts(meta.get("updated_at"))
        decided = ts(meta.get("decided_at"))
        if created and updated and updated < created:
            rep.add(ERROR, "created_before_updated", where,
                    f"meta.updated_at ({meta['updated_at']}) is before meta.created_at ({meta['created_at']})")
        if created and decided and decided < created:
            rep.add(ERROR, "decided_at_ordered", where,
                    f"meta.decided_at ({meta['decided_at']}) is before meta.created_at ({meta['created_at']})")

        status = meta["status"]
        if decided and status in {"draft", "review"}:
            rep.add(ADVISORY, "decided_at_status_consistency", where,
                    f"meta.decided_at is set but status is {status!r}: no outcome has been reached")
        if not decided and status in {"approved", "rejected"}:
            rep.add(ADVISORY, "decided_at_recommended", where,
                    f"{status} decision does not record meta.decided_at")

        stamps = [ts(i.get("timestamp")) for i in doc.get("interventions", [])]
        known = [s for s in stamps if s]
        if known != sorted(known):
            rep.add(ADVISORY, "intervention_timestamps_ordered", where,
                    "interventions are not in chronological order")

        validated_at = ts((doc.get("context_validation") or {}).get("validated_at"))
        if validated_at and created and validated_at < created:
            rep.add(WARNING, "validated_at_consistency", where,
                    "context_validation.validated_at precedes meta.created_at")

    for where, doc in crf:
        entity = doc["entity"]
        validity = entity.get("validity") or {}
        start, end = ts(validity.get("valid_from")), ts(validity.get("valid_until"))
        if start and end and end <= start:
            rep.add(ERROR, "validity_window_ordered", where,
                    f"validity.valid_until ({validity['valid_until']}) is not after valid_from ({validity['valid_from']})")

        prov = entity["provenance"]
        created, updated = ts(prov.get("created_at")), ts(prov.get("updated_at"))
        if created and updated and updated < created:
            rep.add(ERROR, "created_before_updated", where,
                    "provenance.updated_at is before provenance.created_at")


# ---------------------------------------------------------------------------
# Section 11: context validation


def invalidations(drf):
    """entity id -> [(moment, decision id)] for every approved `invalidates`."""
    result = defaultdict(list)
    for _, doc in drf:
        # Outputs take effect on approval; a superseded decision was approved
        # once, and what it did to the graph was not undone by superseding it.
        if doc["meta"]["status"] not in {"approved", "superseded"}:
            continue
        moment = effective_moment(doc)
        for out in (doc.get("context_validation") or {}).get("context_outputs", []):
            if out["action"] == "invalidates" and moment:
                result[out["entity_id"].lower()].append((moment, doc["decision"]["id"].lower()))
    return result


def supersessions(crf):
    """superseded entity id -> [(moment or None, successor where, successor entity)]."""
    result = defaultdict(list)
    for where, doc in crf:
        entity = doc["entity"]
        sup = entity.get("supersedes")
        if sup:
            moment = ts(sup.get("superseded_at")) or ts(entity["provenance"].get("created_at"))
            result[sup["entity_id"].lower()].append((moment, where, entity))
    return result


def check_context_refs(rep, drf, crf, now):
    """RULE: context_ref_resolves, context_ref_type_match, context_ref_duplicate,
    context_not_yet_valid, context_temporal_validity, context_since_expired,
    context_changed_since_validation, superseded_entity_inactive,
    violated_requires_notes, approved_with_violations.

    `now` is used only for the forward-looking `context_since_expired`
    advisory; everything else is anchored to the moment of validation, so that
    results do not change as wall-clock time passes.
    """
    entities = {doc["entity"]["id"].lower(): (where, doc["entity"]) for where, doc in crf}
    invalidated = invalidations(drf)
    superseded = supersessions(crf)

    for where, doc in drf:
        me = doc["decision"]["id"].lower()
        cv = doc.get("context_validation") or {}
        refs = cv.get("context_refs", [])
        as_of = validation_moment(doc)
        own_writes = {o["entity_id"].lower() for o in cv.get("context_outputs", [])
                      if o.get("entity_id")}

        counts = defaultdict(list)
        for ref in refs:
            counts[ref["context_id"].lower()].append(ref["validation_status"])
        for cid, statuses in counts.items():
            if len(statuses) > 1:
                rep.add(WARNING, "context_ref_duplicate", where,
                        f"context_id {cid} is referenced {len(statuses)} times "
                        f"(statuses: {', '.join(statuses)}); one reference per entity")

        for ref in refs:
            cid = ref["context_id"].lower()
            name = ref.get("context_name", ref["context_id"])
            target = entities.get(cid)
            if target is None:
                rep.add(WARNING, "context_ref_resolves", where,
                        f"context_id {ref['context_id']} ({name}) is not an entity in this corpus")
            else:
                entity_where, entity = target
                if entity["type"] != ref["context_type"]:
                    rep.add(WARNING, "context_ref_type_match", where,
                            f"context_type declared {ref['context_type']!r} but entity "
                            f"{ref['context_id']} is {entity['type']!r}")

                validity = entity.get("validity") or {}
                start = ts(validity.get("valid_from"))
                end, ended_by = ts(validity.get("valid_until")), f"expired on {validity.get('valid_until')}"
                for moment, decision_id in invalidated.get(cid, []):
                    if decision_id != me and (end is None or moment < end):
                        end, ended_by = moment, f"was invalidated by decision {decision_id} on {moment.date()}"

                if as_of and start and as_of < start:
                    rep.add(WARNING, "context_not_yet_valid", where,
                            f"validated against {entity['name']!r} on {as_of.date()}, "
                            f"before it came into force on {validity['valid_from']}")
                if end and as_of and end < as_of:
                    rep.add(WARNING, "context_temporal_validity", where,
                            f"validated against {entity['name']!r} on {as_of.date()}, after it {ended_by}")
                elif end and end < now and doc["meta"]["status"] in {"approved", "draft", "review"}:
                    rep.add(ADVISORY, "context_since_expired", where,
                            f"{entity['name']!r} {ended_by}, after this decision was validated; "
                            "consider revalidating")

                changed = ts(entity["provenance"].get("updated_at"))
                if changed and as_of and changed > as_of and cid not in own_writes:
                    rep.add(ADVISORY, "context_changed_since_validation", where,
                            f"{entity['name']!r} was updated on {changed.date()}, after this decision "
                            f"validated against it on {as_of.date()}; the reference may describe an "
                            "older state")

                for moment, successor_where, successor in superseded.get(cid, []):
                    if as_of and (moment is None or moment <= as_of):
                        rep.add(ADVISORY, "superseded_entity_inactive", where,
                                f"{entity['name']!r} had already been superseded by "
                                f"{successor['name']!r} ({successor['id']}) when this decision "
                                "validated against it; reference the successor")

            if ref["validation_status"] == "violated" and not ref.get("advisory_notes"):
                rep.add(ADVISORY, "violated_requires_notes", where,
                        f"violated reference to {name} has no advisory_notes")
            if ref["validation_status"] == "violated" and doc["meta"]["status"] == "approved":
                rep.add(WARNING, "approved_with_violations", where,
                        f"approved decision still marks {name!r} as 'violated'; an accepted "
                        "exception belongs in 'acknowledged'")


def check_context_outputs(rep, drf, crf, crf_validator):
    """RULE: output_creates_entity_valid, output_creates_id_unique,
    output_creates_provenance, output_entity_type_match, output_target_resolves,
    output_patch_immutable_fields, output_patch_no_null, output_patch_result_valid,
    output_reason_recommended."""
    entities = {doc["entity"]["id"].lower(): (where, doc["entity"]) for where, doc in crf}
    created_by = defaultdict(list)

    for where, doc in drf:
        me = doc["decision"]["id"]
        version = doc["drf_version"]
        for index, out in enumerate((doc.get("context_validation") or {}).get("context_outputs", [])):
            label = f"context_outputs[{index}] ({out['action']})"
            data = out.get("entity_data") or {}

            if out["action"] == "creates":
                problem = first_error(crf_validator, {"crf_version": version, "entity": data})
                if problem:
                    rep.add(ERROR, "output_creates_entity_valid", where,
                            f"{label}: entity_data is not a valid CRF entity - {problem}")
                if isinstance(data.get("type"), str) and data["type"] != out["entity_type"]:
                    rep.add(WARNING, "output_entity_type_match", where,
                            f"{label}: entity_type is {out['entity_type']!r} but entity_data.type "
                            f"is {data['type']!r}")
                new_id = data.get("id")
                if isinstance(new_id, str):
                    created_by[new_id.lower()].append(where)
                    if new_id.lower() in entities:
                        rep.add(ERROR, "output_creates_id_unique", [where, entities[new_id.lower()][0]],
                                f"{label}: creates entity {new_id}, which already exists")
                source = (data.get("provenance") or {}).get("source")
                if isinstance(source, str) and source.lower() != f"{DECISION_PREFIX}{me}".lower():
                    rep.add(ADVISORY, "output_creates_provenance", where,
                            f"{label}: created entity's provenance.source is {source!r}, "
                            f"not 'decision:{me}' (this decision)")
            else:
                target_id = out["entity_id"].lower()
                target = entities.get(target_id)
                if target is None:
                    rep.add(WARNING, "output_target_resolves", where,
                            f"{label} targets {out['entity_id']}, which is not an entity in this corpus")
                elif target[1]["type"] != out["entity_type"]:
                    rep.add(WARNING, "output_entity_type_match", where,
                            f"{label}: entity_type is {out['entity_type']!r} but entity "
                            f"{out['entity_id']} is {target[1]['type']!r}")

                if out["action"] == "updates":
                    fixed = sorted(k for k in ("id", "type") if k in data)
                    if fixed:
                        rep.add(ERROR, "output_patch_immutable_fields", where,
                                f"{label}: a patch cannot change {', '.join(fixed)}; replace the entity "
                                "with invalidates + creates (supersedes) instead")
                    if contains_null(data):
                        rep.add(ERROR, "output_patch_no_null", where,
                                f"{label}: the patch contains null; CRF patches have no deletion syntax")
                    if target is not None and not fixed and not contains_null(data):
                        merged = merge_patch(target[1], data)
                        problem = first_error(crf_validator, {"crf_version": version, "entity": merged})
                        if problem:
                            rep.add(ERROR, "output_patch_result_valid", where,
                                    f"{label}: applying the patch to {out['entity_id']} yields an "
                                    f"invalid entity - {problem}")

            if not out.get("reason"):
                rep.add(ADVISORY, "output_reason_recommended", where, f"{label} has no reason")

    for new_id, places in created_by.items():
        if len(places) > 1:
            rep.add(ERROR, "output_creates_id_unique", places,
                    f"entity {new_id} is created by {len(places)} context outputs")


# ---------------------------------------------------------------------------
# Section 5: relationships between decisions


def check_decision_graph(rep, drf):
    known = {doc["decision"]["id"].lower(): (where, doc) for where, doc in drf}
    edges = {"depends": defaultdict(set), "supersedes": defaultdict(set)}
    declared = defaultdict(list)  # (kind, src, dst) -> [where]
    unresolved = set()

    for where, doc in drf:
        me = doc["decision"]["id"].lower()
        per_target = defaultdict(list)
        for link in doc["decision"].get("related_decisions", []):
            target, relationship = link["id"].lower(), link["relationship"]
            if target == me:
                rep.add(ERROR, "no_self_reference", where,
                        f"decision references itself via {relationship!r}")
                continue
            per_target[target].append(relationship)
            if target not in known and (where, target) not in unresolved:
                unresolved.add((where, target))
                rep.add(ADVISORY, "related_decision_resolves", where,
                        f"{relationship} -> {link['id']} is not in this corpus "
                        "(expected when the decision lives elsewhere)")
            if relationship in DECISION_EDGES:
                kind, direction = DECISION_EDGES[relationship]
                src, dst = (me, target) if direction == "forward" else (target, me)
                if kind in edges:
                    edges[kind][src].add(dst)
                declared[(kind, src, dst)].append(where)

        for target, relationships in per_target.items():
            duplicates = sorted({r for r in relationships if relationships.count(r) > 1})
            kinds = defaultdict(set)
            for r in relationships:
                if r in DECISION_EDGES:
                    kinds[DECISION_EDGES[r][0]].add(DECISION_EDGES[r][1])
            contradictions = sorted(k for k, d in kinds.items() if len(d) > 1)
            if duplicates:
                rep.add(WARNING, "related_decisions_consistent", where,
                        f"{', '.join(duplicates)} -> {target} is listed more than once")
            if contradictions:
                rep.add(WARNING, "related_decisions_consistent", where,
                        f"{target} is related in both directions of {', '.join(contradictions)}: "
                        f"{', '.join(relationships)}")

    def places(nodes):
        return [known[n][0] for n in nodes if n in known] or ["corpus"]

    for cycle in find_cycles(edges["depends"]):
        rep.add(ERROR, "circular_dependency_prevention", places(cycle),
                "circular depends_on chain: " + " -> ".join(cycle))
    for cycle in find_cycles(edges["supersedes"]):
        rep.add(ERROR, "circular_supersession_prevention", places(cycle),
                "circular supersession chain: " + " -> ".join(cycle))

    superseded_targets = set()
    for (kind, new, old), wheres in declared.items():
        if kind != "supersedes":
            continue
        superseded_targets.add(old)
        if old in known:
            old_where, old_doc = known[old]
            if old_doc["meta"]["status"] not in {"superseded", "archived"}:
                rep.add(WARNING, "supersedes_state_consistency", [old_where] + wheres,
                        f"{old} is superseded by {new}, but its status is "
                        f"{old_doc['meta']['status']!r} rather than 'superseded'")

    for me, (where, doc) in known.items():
        if doc["meta"]["status"] == "superseded" and me not in superseded_targets:
            rep.add(WARNING, "superseded_without_successor", where,
                    "status is 'superseded' but no decision supersedes it; add a "
                    "superseded_by link naming the successor")


# ---------------------------------------------------------------------------
# Section 12: the context graph


def check_entity_graph(rep, crf, drf):
    entities = {doc["entity"]["id"].lower(): (where, doc["entity"]) for where, doc in crf}
    decisions = {doc["decision"]["id"].lower() for _, doc in drf}
    edges = set()
    supersedes = defaultdict(set)

    for where, doc in crf:
        entity = doc["entity"]
        me = entity["id"].lower()

        for rel in entity.get("relationships", []):
            target = rel["target_id"].lower()
            if target == me:
                rep.add(ERROR, "no_self_relationship", where,
                        f"entity relates to itself via {rel['type']!r}")
                continue
            if target not in entities:
                hint = (" - it is a decision; relationships connect entities, and the link to "
                        "the decision that produced an entity is provenance.source "
                        "'decision:{uuid}'") if target in decisions else ""
                rep.add(WARNING, "relationship_target_exists", where,
                        f"{entity['name']!r} --{rel['type']}--> {rel['target_id']} does not resolve{hint}")
                continue
            edges.add((me, rel["type"], target))

        sup = entity.get("supersedes")
        if sup:
            target = sup["entity_id"].lower()
            if target == me:
                rep.add(ERROR, "no_circular_supersession", where, "entity supersedes itself")
            elif target not in entities:
                rep.add(WARNING, "supersedes_creates_chain", where,
                        f"supersedes {sup['entity_id']}, which is not in this corpus")
            else:
                supersedes[me].add(target)

        source = entity["provenance"]["source"]
        if source[:len(DECISION_PREFIX)].lower() == DECISION_PREFIX:
            remainder = source[len(DECISION_PREFIX):]
            if not is_uuid(remainder):
                rep.add(ERROR, "decision_provenance_format", where,
                        f"provenance.source {source!r}: 'decision:' must be followed by a UUID")
            elif remainder.lower() not in decisions:
                rep.add(WARNING, "decision_provenance_resolves", where,
                        f"provenance.source references decision {remainder}, which is not in this corpus")

    for source, rel_type, target in sorted(edges):
        if (target, INVERSE[rel_type], source) not in edges:
            rep.add(ADVISORY, "relationship_inverse_consistency", entities[source][0],
                    f"{entities[source][1]['name']!r} --{rel_type}--> "
                    f"{entities[target][1]['name']!r} has no {INVERSE[rel_type]} edge back")

    for cycle in find_cycles(supersedes):
        rep.add(ERROR, "no_circular_supersession", [entities[n][0] for n in cycle if n in entities],
                "circular supersession chain: " + " -> ".join(cycle))


# ---------------------------------------------------------------------------
# Sections 2, 3, 6, 7: advisories about a single decision


def check_advisories(rep, drf):
    for where, doc in drf:
        state, meta = doc["cognitive_state"], doc["meta"]
        if state["phase"] == "decision" and state["confidence"] < 50:
            rep.add(ADVISORY, "confidence_phase_consistency", where,
                    f"phase is 'decision' but confidence is {state['confidence']} (< 50)")
        if meta["status"] in {"approved", "rejected", "superseded"} and state["phase"] in {"exploration", "analysis"}:
            rep.add(ADVISORY, "phase_status_consistency", where,
                    f"status is {meta['status']!r} but cognitive_state.phase is still {state['phase']!r}")

        scored = [a for a in doc.get("assumptions", []) if a.get("confidence") is not None]
        if scored:
            weakest = min(scored, key=lambda a: a["confidence"])
            gap = state["confidence"] - weakest["confidence"]
            if gap > CONFIDENCE_GAP_THRESHOLD:
                rep.add(ADVISORY, "confidence_rests_on_weakest_assumption", where,
                        f"confidence is {state['confidence']} but rests on an assumption at "
                        f"{weakest['confidence']} (gap {gap} > {CONFIDENCE_GAP_THRESHOLD}): "
                        f"{weakest['description'][:60]}")

        for assumption in doc.get("assumptions", []):
            confidence = assumption.get("confidence")
            if confidence is None:
                continue
            if assumption["validated"] and confidence < 60:
                rep.add(ADVISORY, "validated_assumption_confidence", where,
                        f"validated assumption at confidence {confidence}: {assumption['description'][:60]}")
            if not assumption["validated"] and confidence >= 80:
                rep.add(ADVISORY, "unvalidated_critical_assumptions", where,
                        f"unvalidated assumption at confidence {confidence}: {assumption['description'][:60]}")

        if "contrafactual" in (doc.get("reasoning") or {}).get("patterns_applied", []):
            rep.add(ADVISORY, "deprecated_pattern_spelling", where,
                    "'contrafactual' is a deprecated spelling of 'counterfactual' and will be "
                    "removed in 1.0.0")

        for item in doc.get("interventions", []):
            if not item.get("impact"):
                rep.add(ADVISORY, "intervention_has_impact", where,
                        f"intervention {item['id']} records no impact")

        if meta["status"] == "approved":
            synthesis = doc["synthesis"]
            if not synthesis.get("follow_ups"):
                rep.add(ADVISORY, "approved_synthesis_complete", where, "approved decision has no follow_ups")
            if not synthesis.get("alternatives"):
                rep.add(ADVISORY, "approved_synthesis_complete", where, "approved decision records no alternatives")
            if not any(a["role"] == "approver" for a in meta.get("actors", [])):
                rep.add(ADVISORY, "approved_without_approver", where,
                        "approved decision names no actor with role 'approver'")


def check_retractions(rep, drf):
    """RULE: retracted_by_resolves (section 7)."""
    for where, doc in drf:
        known = {item["id"] for item in doc.get("interventions", [])}
        for alt in (doc.get("synthesis") or {}).get("alternatives", []):
            retracted_by = alt.get("retracted_by")
            if retracted_by and retracted_by not in known:
                rep.add(ERROR, "retracted_by_resolves", where,
                        f"alternative {alt['decision'][:40]!r} is retracted_by "
                        f"{retracted_by!r}, which is not an intervention in this document")


def find_cycles(graph):
    """Return each cycle in a directed adjacency map, as a list of node lists."""
    cycles, colour = [], {}

    def visit(node, stack):
        colour[node] = "grey"
        stack.append(node)
        for nxt in sorted(graph.get(node, ())):
            if colour.get(nxt) == "grey":
                cycles.append(stack[stack.index(nxt):] + [nxt])
            elif colour.get(nxt) is None:
                visit(nxt, stack)
        stack.pop()
        colour[node] = "black"

    for node in sorted(graph):
        if colour.get(node) is None:
            visit(node, [])
    return cycles


def run(drf, crf, crf_validator, now=None, overrides=None):
    """Run every semantic check over (where, document) pairs; return a Report."""
    now = now or datetime.now(timezone.utc)
    rep = Report(overrides)
    check_uniqueness(rep, drf, crf)
    check_temporal(rep, drf, crf)
    check_context_refs(rep, drf, crf, now)
    check_context_outputs(rep, drf, crf, crf_validator)
    check_decision_graph(rep, drf)
    check_entity_graph(rep, crf, drf)
    check_advisories(rep, drf)
    check_retractions(rep, drf)
    return rep


def parse_overrides(values):
    """Turn ['rule=LEVEL', ...] into a dict, rejecting unknown levels."""
    overrides = {}
    for value in values or []:
        rule, _, level = value.partition("=")
        level = level.strip().upper()
        if not rule or level not in (WARNING, ADVISORY, OFF):
            raise ValueError(f"--severity expects RULE=WARNING|ADVISORY|OFF, got {value!r}")
        overrides[rule.strip()] = level
    return overrides
