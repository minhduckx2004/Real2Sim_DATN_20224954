"""Human confirmation operations over candidate records."""

from dataclasses import replace

from src.models.contracts.artifacts import JsonObject, ProductArtifactRef
from src.services.scene.candidates.models import CandidateAuditEvent, CandidateObject, CandidateState


def confirm_candidate(candidate: CandidateObject, actor_id: str) -> tuple[CandidateObject, CandidateAuditEvent]:
    """Mark one candidate as confirmed for decomposition."""
    _require_reviewable(candidate)
    updated = replace(candidate, state=CandidateState.CONFIRMED)
    return updated, _event("confirm", actor_id, candidate.candidate_id)


def ignore_candidate(candidate: CandidateObject, actor_id: str) -> tuple[CandidateObject, CandidateAuditEvent]:
    """Mark one candidate as ignored without deleting its provenance."""
    _require_reviewable(candidate)
    updated = replace(candidate, state=CandidateState.IGNORED)
    return updated, _event("ignore", actor_id, candidate.candidate_id)


def rename_candidate(
    candidate: CandidateObject,
    new_name: str,
    actor_id: str,
) -> tuple[CandidateObject, CandidateAuditEvent]:
    """Rename a candidate while preserving identity."""
    if not new_name.strip():
        raise ValueError("candidate name cannot be empty")
    updated = replace(candidate, name=new_name.strip())
    return updated, _event("rename", actor_id, candidate.candidate_id)


def merge_candidates(
    primary: CandidateObject,
    secondary: CandidateObject,
    actor_id: str,
) -> tuple[CandidateObject, CandidateAuditEvent]:
    """Merge source masks into the primary candidate and ignore the secondary."""
    if primary.candidate_id == secondary.candidate_id:
        raise ValueError("cannot merge a candidate into itself")
    mask_ids = tuple(dict.fromkeys((*primary.mask_ids, *secondary.mask_ids)))
    provenance = {**primary.provenance, "merged_candidate_id": secondary.candidate_id}
    merged = replace(primary, mask_ids=mask_ids, provenance=provenance)
    return merged, _event("merge", actor_id, primary.candidate_id, secondary.candidate_id)


def create_missing_candidate(
    candidate_id: str,
    name: str,
    mask_ids: tuple[str, ...],
    geometry_ref: ProductArtifactRef,
    actor_id: str,
    provenance: JsonObject | None = None,
) -> tuple[CandidateObject, CandidateAuditEvent]:
    """Create a human-specified missing object candidate with explicit provenance."""
    candidate = CandidateObject(
        candidate_id=candidate_id,
        name=name.strip(),
        state=CandidateState.CONFIRMED,
        mask_ids=mask_ids,
        geometry_ref=geometry_ref,
        provenance={"source": "human_create_missing", **(provenance or {})},
    )
    return candidate, _event("create_missing", actor_id, candidate.candidate_id)


def reassign_masks(
    source: CandidateObject,
    target: CandidateObject,
    mask_ids: tuple[str, ...],
    actor_id: str,
) -> tuple[CandidateObject, CandidateObject, CandidateAuditEvent]:
    """Move selected masks from one candidate identity to another."""
    if source.candidate_id == target.candidate_id:
        raise ValueError("cannot reassign masks within the same candidate")
    if not mask_ids:
        raise ValueError("at least one mask_id is required")
    requested = set(mask_ids)
    source_masks = set(source.mask_ids)
    missing = requested - source_masks
    if missing:
        raise ValueError(f"mask_ids do not belong to source candidate: {sorted(missing)[0]}")
    remaining = tuple(mask_id for mask_id in source.mask_ids if mask_id not in requested)
    if not remaining:
        raise ValueError("reassign would leave source candidate empty")
    moved = tuple(mask_id for mask_id in source.mask_ids if mask_id in requested)
    updated_source = replace(
        source,
        mask_ids=remaining,
        provenance={**source.provenance, "reassigned_mask_ids": list(moved), "reassigned_to": target.candidate_id},
    )
    updated_target = replace(
        target,
        mask_ids=tuple(dict.fromkeys((*target.mask_ids, *moved))),
        provenance={**target.provenance, "received_mask_ids": list(moved), "reassigned_from": source.candidate_id},
    )
    return updated_source, updated_target, _event("reassign", actor_id, source.candidate_id, target.candidate_id)


def mark_needs_correction(candidate: CandidateObject, actor_id: str) -> tuple[CandidateObject, CandidateAuditEvent]:
    """Flag a candidate that needs correction before decomposition."""
    updated = replace(candidate, state=CandidateState.NEEDS_CORRECTION)
    return updated, _event("needs_correction", actor_id, candidate.candidate_id)


def unresolved_candidates(candidates: tuple[CandidateObject, ...]) -> tuple[CandidateObject, ...]:
    """Return candidates that still block decomposition or review handoff."""
    states = {CandidateState.UNREVIEWED, CandidateState.NEEDS_CORRECTION}
    return tuple(candidate for candidate in candidates if candidate.state in states)


def _require_reviewable(candidate: CandidateObject) -> None:
    if candidate.state == CandidateState.IGNORED:
        raise ValueError("ignored candidate cannot be reviewed again without correction")


def _event(operation: str, actor_id: str, *candidate_ids: str) -> CandidateAuditEvent:
    return CandidateAuditEvent(
        operation=operation,
        actor_id=actor_id,
        candidate_ids=tuple(candidate_ids),
        provenance={"source": "scene_candidate_operation"},
    )
