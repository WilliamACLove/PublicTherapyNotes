# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Mindmap Slice 1 API: owner-scoped generate/list/patch for per-client grounded-insight
nodes. Generation re-runs the extraction pipeline against an activity's completed note but
NEVER duplicates or resets a node the clinician has already curated (confirmed/edited/
dismissed) — dedupe is keyed on (category, quote) within the activity. PHI-safe logging
only: status/type/counts, never label or quote text."""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_session
from app.generation.attribution import AttributedSpan
from app.generation.mindmap import extract_grounded_nodes
from app.generation.mindmap_connections import ConnectionNode, canonical_pair, suggest_connections
from app.generation.mindmap_frameworks import ALL_CATEGORIES, framework_categories
from app.generation.mindmap_reinforcements import ReinforceTarget, extract_reinforcements
from app.generation.targets import build_target, is_cloud_model
from app.generation.verification import SourceDoc, verify_deterministic
from app.models import (
    Activity,
    Client,
    MindmapConnection,
    MindmapNode,
    MindmapNodeGrounding,
    MindmapReinforcement,
    SessionRecording,
    User,
)
from app.retention import source_absence as compute_source_absence
from app.schemas import (
    MindmapConnectionOut,
    MindmapConnectionPatch,
    MindmapGenerateOut,
    MindmapManualConnectionCreate,
    MindmapManualNodeCreate,
    MindmapNodeOut,
    MindmapNodePatch,
    MindmapReinforcementOut,
    MindmapReinforcementPatch,
)
from app.scoping import (
    owned_activity_or_404,
    owned_client_or_404,
    owned_mindmap_connection_or_404,
    owned_mindmap_node_or_404,
    owned_mindmap_reinforcement_or_404,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["mindmap"])

_VALID_STATES = {"unconfirmed", "confirmed", "dismissed"}
_VALID_CONNECTION_STATES = {"confirmed", "rejected"}
_VALID_REINFORCEMENT_STATES = {"confirmed", "rejected"}


def _append_model_audit(activity: Activity, audit_acc: list) -> None:
    """Append mindmap model-audit records to the activity's trail, but ONLY while it is a
    DRAFT. On sign, ``activities.sign()`` nulls ``model_audit`` and ``get_audit`` serves audit
    only for drafts; re-populating it on a signed/amended note would silently re-write PHI (the
    prompt's node labels/quotes) onto the signed row with no path to purge it again. The mindmap
    stays available on signed notes (a reflection aid, never sign-gated) — we simply do not
    re-capture its audit trail there. Extend, never clobber, on a draft. Shared by both mindmap
    POSTs so the invariant is defined once."""
    if audit_acc and activity.status == "draft":
        activity.model_audit = (activity.model_audit or []) + audit_acc


def _aggregate_provenance(audit_acc: list) -> dict:
    """Slice 5c: fold the mindmap model calls' provenance into one truthful summary.
    egress = any call egressed; provider/tier = the egressed call's (else local/1);
    entities_redacted = total masked across the calls. An empty trail is a truthful local
    summary (nothing ran/egressed) — never a false-green guess."""
    egress = any(r.get("egress") for r in audit_acc)
    provider = next((r["provider"] for r in audit_acc if r.get("egress")), "local")
    tier = next((int(r.get("tier", 1)) for r in audit_acc if r.get("egress")), 1)
    entities = sum(int(r.get("entities_redacted", 0)) for r in audit_acc)
    return {"egress": egress, "provider": provider, "tier": tier, "entities_redacted": entities}


def _node_grounding(db: Session, node_id: uuid.UUID) -> MindmapNodeGrounding | None:
    return db.scalars(
        select(MindmapNodeGrounding)
        .where(MindmapNodeGrounding.node_id == node_id)
        .order_by(MindmapNodeGrounding.created_at)
    ).first()


def _groundings(db: Session, node_id: uuid.UUID) -> list[MindmapNodeGrounding]:
    return list(db.scalars(
        select(MindmapNodeGrounding)
        .where(MindmapNodeGrounding.node_id == node_id)
        .order_by(MindmapNodeGrounding.created_at)
    ).all())


def _session_date(activity: Activity | None) -> str | None:
    return (activity.inputs or {}).get("session_date") if activity is not None else None


def _out(db: Session, node: MindmapNode, session_date: str | None = None) -> dict:
    gs = _groundings(db, node.id)
    primary = gs[0] if gs else None
    quote = primary.quote if primary is not None else ""
    return {
        "id": node.id,
        "category": node.category,
        "ai_label": node.ai_label,
        "clinician_label": node.clinician_label,
        "state": node.state,
        "origin": node.origin,
        "quote": quote,
        "verification_stage": primary.verification_stage if primary is not None else "",
        "pos_x": node.pos_x,
        "pos_y": node.pos_y,
        "source_activity_id": node.source_activity_id,
        "session_date": session_date,
        "session_count": len({g.source_activity_id for g in gs}),
        "groundings": [
            {
                "quote": g.quote,
                "session_date": _session_date(db.get(Activity, g.source_activity_id)),
                "verification_stage": g.verification_stage,
            }
            for g in gs
        ],
        # Only meaningful for an AI-suggested node whose quote is gone: a clinician-authored
        # node never had one (reporting a deletion there would fabricate an event that never
        # happened), and a surviving quote has nothing to explain.
        "source_absence": (
            compute_source_absence(db, node.source_activity_id)
            if node.origin != "clinician" and not quote
            else None
        ),
    }


def _list_with_grounding(db: Session, activity_id: uuid.UUID) -> list[dict]:
    activity = db.get(Activity, activity_id)
    session_date = _session_date(activity)
    client_id = activity.client_id if activity is not None else None
    # This session's nodes PLUS the client's standing manual nodes (Slice 5d: origin=clinician,
    # not tied to a session), so a manual node added anywhere shows in both views.
    nodes = db.scalars(
        select(MindmapNode).where(
            (MindmapNode.source_activity_id == activity_id)
            | (
                (MindmapNode.client_id == client_id)
                & (MindmapNode.origin == "clinician")
                & (MindmapNode.source_activity_id.is_(None))
            )
        )
    ).all()
    # A manual node carries no session date (it isn't from this session); a session node does.
    return [
        _out(db, n, session_date if n.source_activity_id == activity_id else None)
        for n in nodes
    ]


@router.post(
    "/v1/activities/{activity_id}/mindmap",
    response_model=MindmapGenerateOut,
    status_code=status.HTTP_201_CREATED,
)
async def generate_mindmap(
    activity_id: uuid.UUID, model: str | None = None,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> dict:
    activity = owned_activity_or_404(db, user, activity_id)
    # The mindmap grounds on the COMPLETED NOTE — the artifact the therapist reviewed and
    # signed (final_content), or the draft note (ai_draft) — not the raw typed capture. A
    # recorded session leaves the capture empty (its content is in the transcript, which is
    # purged at sign), so grounding on the capture produced nothing; the note is the durable,
    # validated ground truth. verify_deterministic still drops any quote the model fabricates
    # (a quote not verbatim in the note), so grounding on the note stays anti-fabrication-safe.
    source_text = activity.final_content or activity.ai_draft or ""
    user_scope = str(user.id)

    # C-2 (NFR-SEC-1): the recorded-session Tier-1 pin covers EVERY egress path off the note,
    # not just generate. A recorded note's content DERIVES FROM the session transcript, so a
    # cloud mindmap call would ship transcript-derived text. Same predicate as generate:
    # rec-exists (pre-sign) OR transcript_derived (survives the recording row's purge — the
    # amended-note case). Refused before any target/model work, same honest detail as generate.
    rec = db.scalar(select(SessionRecording).where(SessionRecording.activity_id == activity_id))
    if (rec is not None or activity.transcript_derived) and model and is_cloud_model(model):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "this note is built from a session recording — it stays on equipment you "
            "control, so cloud models are unavailable",
        )

    # Real accumulator (not a throwaway []): both mindmap model calls below must land in the
    # activity's model_audit trail so they are visible via GET .../audit, same as every
    # other model call ("What the AI saw"). Lifecycle: on a draft this is served as-is;
    # on sign, model_audit is nulled (activities.sign()) and the audit endpoint only
    # ever serves drafts — mindmap-extract follows that same purge-on-sign behavior by
    # construction, no special-casing needed here.
    audit_acc: list = []

    # Slice 5c: an explicit cloud model builds a boundary-clean target (attaches the client's
    # known_entities for the firewall). No model -> target=None -> today's local Tier-1 call,
    # byte-identical. settings.default_model is deliberately NOT consulted (no silent egress).
    client = db.get(Client, activity.client_id)
    target = None
    if model:
        client_dict = {c.name: getattr(client, c.name) for c in Client.__table__.columns} if client else {}
        target = build_target(model, activity.type, client_dict)

    # Reinforcement TARGETS = the client's existing non-dismissed nodes, captured BEFORE we create
    # this session's new nodes (a node from this same session must not be a reinforcement target for
    # itself). Each target carries its primary (earliest) grounded quote for the model's context.
    targets = [
        ReinforceTarget(
            id=n.id, category=n.category, label=(n.clinician_label or n.ai_label),
            quote=(_node_grounding(db, n.id).quote if _node_grounding(db, n.id) is not None else ""),
        )
        for n in _client_nodes(db, activity.client_id).values()
        if n.state != "dismissed"
    ]

    # 1) new-node extraction, parameterized by the client's chosen framework (Slice 5b)
    cats = framework_categories(client.mindmap_framework if client else None)
    candidates = await extract_grounded_nodes(
        source_text, categories=cats, target=target, user_scope=user_scope, audit=audit_acc
    )
    existing = db.scalars(
        select(MindmapNode).where(MindmapNode.source_activity_id == activity_id)
    ).all()
    existing_pairs = set()
    for n in existing:
        g = _node_grounding(db, n.id)
        if g is not None:
            existing_pairs.add((n.category, g.quote))
    created = 0
    for cnd in candidates:
        key = (cnd.category, cnd.quote)
        if key in existing_pairs:
            continue  # preserve prior curation — never duplicate or reset it
        node = MindmapNode(
            client_id=activity.client_id, source_activity_id=activity_id,
            category=cnd.category, ai_label=cnd.label, state="unconfirmed",
        )
        db.add(node)
        db.flush()  # assign node.id before writing its grounding row
        db.add(MindmapNodeGrounding(
            node_id=node.id, source_activity_id=activity_id, quote=cnd.quote,
            verification_stage=cnd.stage, verification_confidence=cnd.confidence,
        ))
        existing_pairs.add(key)
        created += 1

    # 2) reinforcement extraction (delta): the model proposes fresh quotes from THIS session that
    #    reinforce an existing theme; each quote is deterministically grounded against THIS session's
    #    text (dropped if ungrounded) and deduped (target,quote) across ALL states (reject-remembered).
    reinforce_created = 0
    reinf_candidates = await extract_reinforcements(
        source_text, targets, target=target, user_scope=user_scope, audit=audit_acc
    )
    if reinf_candidates:
        source = SourceDoc(label="This note", text=source_text)
        target_ids = [t.id for t in targets]
        seen_reinf = {
            (r.target_node_id, r.quote)
            for r in db.scalars(
                select(MindmapReinforcement).where(MindmapReinforcement.target_node_id.in_(target_ids))
            ).all()
        }
        for rc in reinf_candidates:
            span = AttributedSpan(text=rc.quote, kind="quote", target_text=rc.quote)
            vr = verify_deterministic(span, [source])
            if vr is None or vr.result != "verified":
                continue  # ungrounded -> dropped, never persisted (grounding-analog)
            key = (rc.target_node_id, rc.quote)
            if key in seen_reinf:
                continue  # reject-remembered / already-suggested (target,quote) -> skip
            db.add(MindmapReinforcement(
                target_node_id=rc.target_node_id, source_activity_id=activity_id,
                quote=rc.quote, verification_stage=vr.stage, verification_confidence=vr.confidence,
                ai_reasoning=rc.reasoning, state="suggested",
            ))
            seen_reinf.add(key)
            reinforce_created += 1

    # Draft-only: extend the audit trail on a draft; never re-populate a signed row (see helper).
    _append_model_audit(activity, audit_acc)
    db.add(activity)
    db.commit()
    logger.info(
        "mindmap generate activity_type=%s candidates=%d created=%d reinforce_candidates=%d reinforce_created=%d",
        activity.type, len(candidates), created, len(reinf_candidates), reinforce_created,
    )
    return {
        "nodes": _list_with_grounding(db, activity_id),
        "provenance": _aggregate_provenance(audit_acc),
    }


@router.get("/v1/activities/{activity_id}/mindmap", response_model=list[MindmapNodeOut])
def list_mindmap(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    owned_activity_or_404(db, user, activity_id)
    return _list_with_grounding(db, activity_id)


@router.patch("/v1/mindmap/nodes/{node_id}", response_model=MindmapNodeOut)
def patch_node(
    node_id: uuid.UUID, body: MindmapNodePatch,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> dict:
    node = owned_mindmap_node_or_404(db, user, node_id)

    if body.state is not None:
        if body.state not in _VALID_STATES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid state")
        node.state = body.state
    if body.category is not None:
        if body.category not in ALL_CATEGORIES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid category")
        node.category = body.category
    if body.clinician_label is not None:
        node.clinician_label = body.clinician_label
    if body.pos_x is not None or body.pos_y is not None:
        for v in (body.pos_x, body.pos_y):
            if v is not None and not (0.0 <= v <= 1.0):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "position out of range")
        if body.pos_x is not None:
            node.pos_x = body.pos_x
        if body.pos_y is not None:
            node.pos_y = body.pos_y

    db.add(node)
    db.commit()
    db.refresh(node)
    logger.info("mindmap patch node_state=%s", node.state)
    return _out(db, node)


@router.delete("/v1/mindmap/nodes/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_node(
    node_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session),
) -> None:
    """Hard-delete a node. Cascades its groundings, connections, and reinforcements
    (ondelete=CASCADE). Distinct from dismiss (soft, remembered) — delete is permanent and NOT
    remembered (an AI node can be re-suggested later). Owner-scoped: cross-user -> 404."""
    node = owned_mindmap_node_or_404(db, user, node_id)
    db.delete(node)
    db.commit()
    logger.info("mindmap node delete")


@router.post(
    "/v1/activities/{activity_id}/mindmap/reset-layout",
    response_model=list[MindmapNodeOut],
)
def reset_mindmap_layout(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    """Clear every node's arranged position for this activity -> the client falls back to the
    computed layout. Owner-scoped; positions are geometry, not PHI."""
    owned_activity_or_404(db, user, activity_id)
    nodes = db.scalars(
        select(MindmapNode).where(MindmapNode.source_activity_id == activity_id)
    ).all()
    for n in nodes:
        n.pos_x = None
        n.pos_y = None
        db.add(n)
    db.commit()
    logger.info("mindmap reset-layout nodes=%d", len(nodes))
    return _list_with_grounding(db, activity_id)


def _conn_out(cn: MindmapConnection, from_node: MindmapNode, to_node: MindmapNode) -> dict:
    return {
        "id": cn.id,
        "from_node_id": cn.from_node_id,
        "to_node_id": cn.to_node_id,
        "from_label": from_node.clinician_label or from_node.ai_label,
        "to_label": to_node.clinician_label or to_node.ai_label,
        "ai_reasoning": cn.ai_reasoning,
        "ai_suggested": cn.ai_suggested,
        "state": cn.state,
    }


def _activity_nodes(db: Session, activity_id: uuid.UUID) -> dict[uuid.UUID, MindmapNode]:
    return {
        n.id: n
        for n in db.scalars(
            select(MindmapNode).where(MindmapNode.source_activity_id == activity_id)
        ).all()
    }


def _connections_for_node_set(db: Session, node_map: dict[uuid.UUID, MindmapNode]) -> list[dict]:
    """Connections whose BOTH endpoints are non-dismissed nodes in `node_map`, excluding rejected."""
    if not node_map:
        return []
    conns = db.scalars(
        select(MindmapConnection).where(MindmapConnection.from_node_id.in_(list(node_map.keys())))
    ).all()
    out: list[dict] = []
    for cn in conns:
        if cn.state == "rejected":
            continue
        f, t = node_map.get(cn.from_node_id), node_map.get(cn.to_node_id)
        if f is None or t is None or f.state == "dismissed" or t.state == "dismissed":
            continue
        out.append(_conn_out(cn, f, t))
    return out


def _client_nodes(db: Session, client_id: uuid.UUID) -> dict[uuid.UUID, MindmapNode]:
    return {
        n.id: n
        for n in db.scalars(select(MindmapNode).where(MindmapNode.client_id == client_id)).all()
    }


def _list_client_nodes_out(db: Session, client_id: uuid.UUID) -> list[dict]:
    node_map = _client_nodes(db, client_id)
    if not node_map:
        return []
    act_ids = {n.source_activity_id for n in node_map.values()}
    date_map = {
        a.id: _session_date(a)
        for a in db.scalars(select(Activity).where(Activity.id.in_(act_ids))).all()
    }
    return [
        _out(db, n, date_map.get(n.source_activity_id))
        for n in node_map.values()
    ]


def _list_connections(db: Session, activity_id: uuid.UUID) -> list[dict]:
    """Connections whose BOTH endpoints are non-dismissed nodes of this activity, excluding
    rejected (remembered in the DB, never shown)."""
    return _connections_for_node_set(db, _activity_nodes(db, activity_id))


@router.post(
    "/v1/activities/{activity_id}/mindmap/connections",
    response_model=list[MindmapConnectionOut],
    status_code=status.HTTP_201_CREATED,
)
async def suggest_mindmap_connections(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    activity = owned_activity_or_404(db, user, activity_id)
    nodes = _activity_nodes(db, activity_id)
    live = [n for n in nodes.values() if n.state != "dismissed"]
    cnodes = [
        ConnectionNode(
            id=n.id, category=n.category, label=(n.clinician_label or n.ai_label),
            quote=(_node_grounding(db, n.id).quote if _node_grounding(db, n.id) is not None else ""),
        )
        for n in live
    ]

    audit_acc: list = []
    candidates = await suggest_connections(cnodes, user_scope=str(user.id), audit=audit_acc)

    # Dedupe against EVERY existing connection among this activity's nodes, in ANY state
    # (suggested/confirmed/rejected). Stored canonical, so membership is direct.
    existing = db.scalars(
        select(MindmapConnection).where(MindmapConnection.from_node_id.in_(list(nodes.keys())))
    ).all()
    existing_pairs = {(cn.from_node_id, cn.to_node_id) for cn in existing}

    created = 0
    for cand in candidates:
        lo, hi = canonical_pair(cand.from_node_id, cand.to_node_id)
        if (lo, hi) in existing_pairs:
            continue  # rejected/confirmed/suggested pair -> never re-propose (incl. reversed)
        db.add(MindmapConnection(
            from_node_id=lo, to_node_id=hi, ai_suggested=True,
            ai_reasoning=cand.reasoning, state="suggested",
        ))
        existing_pairs.add((lo, hi))
        created += 1

    # Draft-only: extend the audit trail on a draft; never re-populate a signed row (see helper).
    _append_model_audit(activity, audit_acc)
    db.add(activity)
    db.commit()
    logger.info("mindmap connections suggest candidates=%d created=%d", len(candidates), created)
    return _list_connections(db, activity_id)


@router.get(
    "/v1/activities/{activity_id}/mindmap/connections",
    response_model=list[MindmapConnectionOut],
)
def list_mindmap_connections(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    owned_activity_or_404(db, user, activity_id)
    return _list_connections(db, activity_id)


@router.get("/v1/clients/{client_id}/mindmap", response_model=list[MindmapNodeOut])
def list_client_mindmap(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    owned_client_or_404(db, user, client_id)
    return _list_client_nodes_out(db, client_id)


@router.post(
    "/v1/clients/{client_id}/mindmap/nodes",
    response_model=MindmapNodeOut,
    status_code=status.HTTP_201_CREATED,
)
def add_manual_node(
    client_id: uuid.UUID, body: MindmapManualNodeCreate,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> dict:
    """Add a clinician-authored node (Slice 5d). No quote (the clinician's own assertion), no model
    call. Client-level (source_activity_id NULL). Category from the framework union (5b)."""
    owned_client_or_404(db, user, client_id)
    if body.category not in ALL_CATEGORIES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid category")
    if not body.label.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "label required")
    node = MindmapNode(
        client_id=client_id, source_activity_id=None, category=body.category,
        ai_label="", clinician_label=body.label, origin="clinician", state="confirmed",
    )
    db.add(node)
    db.commit()
    db.refresh(node)
    logger.info("mindmap manual node add category=%s", node.category)
    return _out(db, node, None)


@router.post(
    "/v1/clients/{client_id}/mindmap/connections/manual",
    response_model=MindmapConnectionOut,
    status_code=status.HTTP_201_CREATED,
)
def add_manual_connection(
    client_id: uuid.UUID, body: MindmapManualConnectionCreate,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> dict:
    """Add a clinician-authored connection (Slice 5d): ai_suggested=False, confirmed. Upserts over a
    prior pair (incl. a rejected AI one — the clinician's explicit link wins)."""
    owned_client_or_404(db, user, client_id)
    if body.from_node_id == body.to_node_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "cannot connect a node to itself")
    n_from = owned_mindmap_node_or_404(db, user, body.from_node_id)
    n_to = owned_mindmap_node_or_404(db, user, body.to_node_id)
    if n_from.client_id != client_id or n_to.client_id != client_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "node not found")
    lo, hi = canonical_pair(body.from_node_id, body.to_node_id)
    conn = db.scalars(
        select(MindmapConnection).where(
            MindmapConnection.from_node_id == lo, MindmapConnection.to_node_id == hi
        )
    ).first()
    if conn is None:
        conn = MindmapConnection(from_node_id=lo, to_node_id=hi, ai_suggested=False,
                                 ai_reasoning="", state="confirmed")
        db.add(conn)
    else:
        conn.state = "confirmed"
        conn.ai_suggested = False
        conn.ai_reasoning = ""
    db.commit()
    db.refresh(conn)
    f, t = db.get(MindmapNode, conn.from_node_id), db.get(MindmapNode, conn.to_node_id)
    logger.info("mindmap manual connection add state=%s", conn.state)
    return _conn_out(conn, f, t)


@router.get("/v1/clients/{client_id}/mindmap/connections", response_model=list[MindmapConnectionOut])
def list_client_connections(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    owned_client_or_404(db, user, client_id)
    return _connections_for_node_set(db, _client_nodes(db, client_id))


@router.post(
    "/v1/clients/{client_id}/mindmap/connections",
    response_model=list[MindmapConnectionOut],
    status_code=status.HTTP_201_CREATED,
)
async def suggest_client_connections(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    owned_client_or_404(db, user, client_id)
    node_map = _client_nodes(db, client_id)
    live = [n for n in node_map.values() if n.state != "dismissed"]
    cnodes = [
        ConnectionNode(
            id=n.id, category=n.category, label=(n.clinician_label or n.ai_label),
            quote=(_node_grounding(db, n.id).quote if _node_grounding(db, n.id) is not None else ""),
        )
        for n in live
    ]
    # audit=None: a client-level suggest has no single note to attach a receipt to; attaching one to
    # an unrelated note would be a FALSE receipt (worse than none). Documented honesty bound (spec).
    candidates = await suggest_connections(cnodes, user_scope=str(user.id), audit=None)

    existing = db.scalars(
        select(MindmapConnection).where(MindmapConnection.from_node_id.in_(list(node_map.keys())))
    ).all()
    existing_pairs = {(cn.from_node_id, cn.to_node_id) for cn in existing}
    created = 0
    for cand in candidates:
        lo, hi = canonical_pair(cand.from_node_id, cand.to_node_id)
        if (lo, hi) in existing_pairs:
            continue  # rejected/confirmed/suggested pair -> never re-propose (incl. reversed), client-wide
        db.add(MindmapConnection(
            from_node_id=lo, to_node_id=hi, ai_suggested=True,
            ai_reasoning=cand.reasoning, state="suggested",
        ))
        existing_pairs.add((lo, hi))
        created += 1
    db.commit()
    logger.info("mindmap client connections suggest candidates=%d created=%d", len(candidates), created)
    return _connections_for_node_set(db, _client_nodes(db, client_id))


@router.post("/v1/clients/{client_id}/mindmap/reset-layout", response_model=list[MindmapNodeOut])
def reset_client_layout(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    owned_client_or_404(db, user, client_id)
    for n in _client_nodes(db, client_id).values():
        n.pos_x = None
        n.pos_y = None
        db.add(n)
    db.commit()
    logger.info("mindmap client reset-layout")
    return _list_client_nodes_out(db, client_id)


def _reinf_out(db: Session, r: MindmapReinforcement, node: MindmapNode) -> dict:
    return {
        "id": r.id,
        "target_node_id": r.target_node_id,
        "target_label": node.clinician_label or node.ai_label,
        "category": node.category,
        "quote": r.quote,
        "ai_reasoning": r.ai_reasoning,
        "verification_stage": r.verification_stage,
        "session_date": _session_date(db.get(Activity, r.source_activity_id)),
        "state": r.state,
    }


@router.get(
    "/v1/clients/{client_id}/mindmap/reinforcements",
    response_model=list[MindmapReinforcementOut],
)
def list_client_reinforcements(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[dict]:
    """Suggested reinforcements for the client's non-dismissed nodes. Confirmed ones have already
    written their grounding (shown as node weight); rejected are remembered, never shown."""
    owned_client_or_404(db, user, client_id)
    node_map = _client_nodes(db, client_id)
    live_ids = [nid for nid, n in node_map.items() if n.state != "dismissed"]
    if not live_ids:
        return []
    rows = db.scalars(
        select(MindmapReinforcement).where(
            MindmapReinforcement.target_node_id.in_(live_ids),
            MindmapReinforcement.state == "suggested",
        )
    ).all()
    return [_reinf_out(db, r, node_map[r.target_node_id]) for r in rows]


@router.patch("/v1/mindmap/reinforcements/{reinforcement_id}", response_model=MindmapReinforcementOut)
def patch_mindmap_reinforcement(
    reinforcement_id: uuid.UUID, body: MindmapReinforcementPatch,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> dict:
    r = owned_mindmap_reinforcement_or_404(db, user, reinforcement_id)
    if body.state not in _VALID_REINFORCEMENT_STATES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid state")
    node = db.get(MindmapNode, r.target_node_id)
    if body.state == "confirmed":
        # Confirm ADDS a grounding to the target (theme strengthens across sessions). It copies the
        # already-grounded quote + stage/confidence; it NEVER touches the node's label/category/state.
        db.add(MindmapNodeGrounding(
            node_id=r.target_node_id, source_activity_id=r.source_activity_id,
            quote=r.quote, verification_stage=r.verification_stage,
            verification_confidence=r.verification_confidence,
        ))
    r.state = body.state
    db.add(r)
    db.commit()
    db.refresh(r)
    logger.info("mindmap reinforcement patch state=%s", r.state)
    return _reinf_out(db, r, node)


@router.patch("/v1/mindmap/connections/{connection_id}", response_model=MindmapConnectionOut)
def patch_mindmap_connection(
    connection_id: uuid.UUID, body: MindmapConnectionPatch,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> dict:
    conn = owned_mindmap_connection_or_404(db, user, connection_id)
    if body.state not in _VALID_CONNECTION_STATES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid state")
    conn.state = body.state
    db.add(conn)
    db.commit()
    db.refresh(conn)
    from_node = db.get(MindmapNode, conn.from_node_id)
    to_node = db.get(MindmapNode, conn.to_node_id)
    logger.info("mindmap connection patch state=%s", conn.state)
    return _conn_out(conn, from_node, to_node)
