# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json
import uuid

import httpx
import respx
from authhelper import make_authed_client
from conftest import _env

from app.config import settings


def _client(migrated_db):
    return make_authed_client(migrated_db)


def _mk_client(c):
    return c.post("/v1/clients", json={"identifier": "C1", "name": "T"}).json()["id"]


def _note_from_ndjson(body: str) -> str:
    """Reconstruct the note text from the NDJSON generate stream."""
    text = ""
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        evt = json.loads(line)
        if evt["type"] == "chunk":
            text += evt["text"]
    return text


def test_create_generate_persists_and_streams(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client reports anxiety.", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    with respx.mock:
        note = "**Problem**\nAnxiety.\n**Intervention**\nCBT.\n**Response**\nReceptive.\n**Plan**\nContinue."
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("CBT"), _env("engaged"), _env(note),
            _env("NONE"),
        ])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            body = "".join(r.iter_text())
    assert "**Problem**" in _note_from_ndjson(body)
    got = c.get(f"/v1/activities/{a['id']}").json()
    assert got["ai_draft"] and got["provenance"]["prompt_version"]


def test_format_override_flows_and_adheres(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    # workspace default is PIRP but this note overrides to SOAP; output must carry SOAP sections
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "SOAP",
        "inputs": {"text": "x", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    with respx.mock:
        soap = "**Subjective**\nx\n**Objective**\nx\n**Assessment**\nx\n**Plan**\nx"
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"), _env(soap),
            _env("NONE"),
        ])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            body = "".join(r.iter_text())
    from app.generation.formats import note_contains_all_sections
    assert note_contains_all_sections(_note_from_ndjson(body), "SOAP")


def test_autosave_then_sign_makes_immutable(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "x", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    assert c.put(f"/v1/activities/{a['id']}", json={"final_content": "edited"}).status_code == 200
    assert c.post(f"/v1/activities/{a['id']}/sign").json()["status"] == "signed"
    assert c.put(f"/v1/activities/{a['id']}", json={"final_content": "again"}).status_code == 409  # immutable


def test_amend_creates_new_version(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "x", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    c.put(f"/v1/activities/{a['id']}", json={"final_content": "v1"})
    c.post(f"/v1/activities/{a['id']}/sign")
    amended = c.post(f"/v1/activities/{a['id']}/amend").json()
    assert amended["id"] != a["id"] and amended["status"] == "draft"
    assert amended["provenance"]["amends_id"] == a["id"]


def test_amend_recomputes_provenance_and_verification(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "I have not slept in three days.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = "**Problem**\nClient reported that they have not slept in three days.\n**Intervention**\nx\n**Response**\nx\n**Plan**\nx"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"), _env(note),
            # grounding judge (M1d.2 D2, on by default): the note paraphrases the session
            # input ("I have not slept in three days." -> third person), a faithful
            # paraphrase that fails exact+tolerant and falls to the judge, which says yes.
            _env("VERDICT: yes\nCONFIDENCE: high"),
            _env("NONE")])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())
    c.post(f"/v1/activities/{a['id']}/sign")
    amended = c.post(f"/v1/activities/{a['id']}/amend").json()

    assert amended["provenance"]["amends_id"] == a["id"]
    assert "provenance_map" in amended["provenance"]
    got = c.get(f"/v1/activities/{amended['id']}").json()
    assert got["verification"]["counts"]["total"] >= 1  # re-verified, not dropped


def test_generate_handles_gateway_error_without_writing_audit(migrated_db):
    from app.db import SessionLocal
    from app.models import AuditEvent

    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client reports anxiety.", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()

    with SessionLocal() as s:
        before = s.query(AuditEvent).filter_by(action="inference", target=a["id"]).count()

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=httpx.Response(500, text="boom")
        )
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            assert r.status_code == 200
            body = "".join(r.iter_text())
    assert "unavailable" in body

    got = c.get(f"/v1/activities/{a['id']}").json()
    assert got["ai_draft"] is None

    with SessionLocal() as s:
        after = s.query(AuditEvent).filter_by(action="inference", target=a["id"]).count()
    assert after == before


def test_generate_streams_ndjson_error_on_gateway_failure(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "x", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    with respx.mock:
        # first infer (modalities) fails -> gateway error
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=httpx.Response(500, text="boom"))
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            body = "".join(r.iter_text())
    lines = [json.loads(x) for x in body.splitlines() if x.strip()]
    assert lines[-1]["type"] == "error" and "unavailable" in lines[-1]["message"]
    # no draft / no rows persisted on failure
    got = c.get(f"/v1/activities/{a['id']}").json()
    assert got["ai_draft"] is None


def test_activity_isolation_no_bleed(migrated_db):
    # two clients; generating for one must not attach content to the other's activity
    c = _client(migrated_db)
    c1 = _mk_client(c)
    c2 = c.post("/v1/clients", json={"identifier": "C2"}).json()["id"]
    a1 = c.post("/v1/activities", json={
        "client_id": c1, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "one", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    a2 = c.post("/v1/activities", json={
        "client_id": c2, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "two", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    assert a1["client_id"] == c1 and a2["client_id"] == c2 and a1["id"] != a2["id"]


def test_generate_persists_verification_rows_and_header_audit(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "I stopped taking my medication last week.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = ('**Problem**\nClient reported: "I stopped taking my medication last week."\n'
            '**Intervention**\nTherapist provided psychoeducation.\n'
            '**Response**\nReceptive.\n**Plan**\nContinue.')
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"),
            _env("e"),
            _env(note, headers={
                "X-TN-Tier": "1", "X-TN-Provider": "local",
                "X-TN-Egress": "false", "X-TN-Anonymization": "not_applicable_local"}),
            _env("NONE"),
        ])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())

    import uuid as _uuid

    from app.db import SessionLocal
    from app.models import AuditEvent, QuotationVerification
    with SessionLocal() as s:
        rows = s.query(QuotationVerification).filter_by(activity_id=_uuid.UUID(a["id"])).all()
        # the "stopped taking my medication" claim is grounded in the session input
        assert any(r.result == "verified" for r in rows)
        audit = (s.query(AuditEvent).filter_by(action="inference", target=a["id"])
                 .order_by(AuditEvent.timestamp.desc()).first())
        assert audit.tier == 1 and audit.provider == "local" and audit.egress is False


def test_amend_does_not_launder_fabricated_attribution_to_green(migrated_db):
    # P0-1 regression (C1): a fabricated attribution that is RED at generation
    # (grounded in nothing — not the session input, not the empty profile, not
    # any prior note) must stay RED after amend. Before the fix, `amend`'s prior-
    # corpus query excluded `new.id` (a still-"draft" activity that never matches
    # the signed/amended filter — a no-op guard), while leaving `src` itself IN
    # the corpus even though `content = src.final_content or src.ai_draft` was
    # copied FROM src. So the fabricated quote would exact-match its own source
    # text and flip to verified/green: a false-green laundered through amend.
    c = _client(migrated_db)
    cid = _mk_client(c)  # empty profile: no field can ground the fabricated quote
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client reports feeling stable this week.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    # The mocked note attributes a quote to the client that appears nowhere in
    # the session input and has no grounding anywhere in the (empty) record.
    fabricated = 'Client stated "I have been hearing voices for years."'
    note = f"**Problem**\n{fabricated}\n**Intervention**\nx\n**Response**\nx\n**Plan**\nx"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"), _env(note),
            # grounding judge (M1d.2 D2, on by default): the fabrication is detected as
            # TWO overlapping attribution spans (a "quote" span and a "cue_verb" span
            # around "Client stated ..."), both of which fail exact+tolerant (grounded
            # in nothing) and fall to the judge — one call per span, both correctly say
            # no. The P0-1 anti-laundering guarantee below must hold WITH the judge in
            # the loop, not just at the deterministic stages.
            _env("VERDICT: no\nCONFIDENCE: high"),
            _env("VERDICT: no\nCONFIDENCE: high"),
            _env("NONE")])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())

    # Before: fabrication is correctly RED at generation time.
    before = c.get(f"/v1/activities/{a['id']}").json()["verification"]
    assert before["pill_state"] == "red"
    assert before["counts"]["unverified"] >= 1

    c.post(f"/v1/activities/{a['id']}/sign")
    amended = c.post(f"/v1/activities/{a['id']}/amend").json()

    # After: same fabrication, now inside the amended draft, must STILL be RED —
    # not laundered to green by re-verifying against its own source activity.
    after = c.get(f"/v1/activities/{amended['id']}").json()["verification"]
    assert after["pill_state"] == "red"
    assert after["counts"]["unverified"] >= 1


def test_get_activity_surfaces_verification_field(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "I stopped taking my medication last week.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()

    # A freshly-created activity has no verification rows yet: grey, zero total,
    # through the real GET endpoint (grey != green).
    fresh = c.get(f"/v1/activities/{a['id']}").json()
    assert fresh["verification"]["pill_state"] == "grey"
    assert fresh["verification"]["counts"]["total"] == 0

    note = ('**Problem**\nClient reported: "I stopped taking my medication last week."\n'
            '**Intervention**\nTherapist provided psychoeducation.\n'
            '**Response**\nReceptive.\n**Plan**\nContinue.')
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"),
            _env("e"),
            _env(note, headers={
                "X-TN-Tier": "1", "X-TN-Provider": "local",
                "X-TN-Egress": "false", "X-TN-Anonymization": "not_applicable_local"}),
            _env("NONE"),
        ])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())

    got = c.get(f"/v1/activities/{a['id']}").json()
    verification = got["verification"]
    assert isinstance(verification, dict)
    assert isinstance(verification["pill_state"], str) and verification["pill_state"]
    assert verification["counts"]["total"] >= 1
    assert isinstance(verification["attributions"], list)


def test_get_activity_surfaces_safety_field(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client reports feeling stable this week.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()

    # A freshly-created activity has no safety rows yet: grey/none, zero total,
    # through the real GET endpoint (grey != green, none != safe).
    fresh = c.get(f"/v1/activities/{a['id']}").json()
    assert fresh["safety"]["receipt_state"] == "none"
    assert fresh["safety"]["counts"]["total"] == 0

    a2 = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client stated she wants to die.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = ("**Problem**\nClient reported passive ideation.\n**Intervention**\nSafety planning.\n"
            "**Response**\nEngaged.\n**Plan**\nFollow up in 2 days.")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"),
            _env(note),
            _env("VERDICT: no\nCONFIDENCE: high"),  # judge (ungrounded attribution)
            _env("NONE"),  # safety model pass (lexicon still floors it)
        ])
        with c.stream("POST", f"/v1/activities/{a2['id']}/generate") as r:
            "".join(r.iter_text())

    got = c.get(f"/v1/activities/{a2['id']}").json()
    safety = got["safety"]
    assert safety["receipt_state"] == "needs-review"
    assert safety["counts"]["total"] >= 1
    assert isinstance(safety["detections"], list) and safety["detections"]
    for d in safety["detections"]:
        assert {"category", "span_text", "in_note", "acknowledged"} <= d.keys()
    assert got["safety"]["scan_incomplete"] is False


def test_generate_persists_safety_detections(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client stated she wants to die and has been counting her pills.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = ("**Problem**\nClient reported passive ideation.\n**Intervention**\nSafety planning.\n"
            "**Response**\nEngaged.\n**Plan**\nFollow up in 2 days.")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"),
            _env(note),
            _env("VERDICT: no\nCONFIDENCE: high"),  # judge (ungrounded attribution)
            _env("NONE"),  # safety model pass (lexicon still floors it)
        ])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())

    import uuid as _uuid

    from app.db import SessionLocal
    from app.models import SafetyDetection
    with SessionLocal() as s:
        rows = s.query(SafetyDetection).filter_by(activity_id=_uuid.UUID(a["id"])).all()
        cats = {r.category for r in rows}
        assert "suicidal_ideation" in cats and "plan_means_intent" in cats
        assert all(r.acknowledged is False for r in rows)

    got = c.get(f"/v1/activities/{a['id']}").json()
    assert got["safety"]["scan_incomplete"] is False


def test_amend_redetects_safety_lexicon_only(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client said he wants to die.", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = "**Problem**\nx\n**Intervention**\nx\n**Response**\nx\n**Plan**\nx"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"),
            _env(note), _env("NONE")])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())
    # acknowledge + sign the original
    got = c.get(f"/v1/activities/{a['id']}").json()
    for det in got["safety"]["detections"]:
        c.post(f"/v1/activities/{a['id']}/safety/{det['id']}/acknowledge")
    c.post(f"/v1/activities/{a['id']}/sign")

    amended = c.post(f"/v1/activities/{a['id']}/amend").json()  # no gateway call (lexicon-only)
    got2 = c.get(f"/v1/activities/{amended['id']}").json()
    assert got2["safety"]["counts"]["total"] >= 1  # re-detected
    assert got2["safety"]["receipt_state"] == "needs-review"  # fresh, not carried acks


def _mk_draft(c, cid, activity_type="session_note"):
    return c.post("/v1/activities", json={
        "client_id": cid, "type": activity_type, "format": "PIRP",
        "inputs": {"text": "Client reports anxiety.", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()["id"]


_NOTE = "**Problem**\nAnxiety.\n**Intervention**\nCBT.\n**Response**\nOk.\n**Plan**\nContinue."
_LOCAL_HEADERS = {"X-TN-Egress": "false", "X-TN-Tier": "1", "X-TN-Provider": "local"}
_CLOUD_HEADERS = {"X-TN-Egress": "true", "X-TN-Tier": "3", "X-TN-Provider": "ollama_cloud",
                  "X-TN-Entities-Redacted": "2"}


def test_generate_local_model_sends_local_body_no_entities(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)          # identifier "C1", name "T"
    aid = _mk_draft(c, cid)
    with respx.mock:
        route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("CBT", headers=_LOCAL_HEADERS),
            _env("engaged", headers=_LOCAL_HEADERS),
            _env(_NOTE, headers=_LOCAL_HEADERS),
            _env("no", headers=_LOCAL_HEADERS),  # judge, if reached
        ])
        with c.stream("POST", f"/v1/activities/{aid}/generate") as r:   # no model => default (local)
            _ = "".join(r.iter_text())
    body = json.loads(route.calls[0].request.content.decode())
    assert body["provider"] == "local"
    assert body["model"] == settings.default_model
    assert body.get("known_entities", []) == []


def test_generate_cloud_model_sends_entities_and_tier3(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    aid = _mk_draft(c, cid)
    with respx.mock:
        route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("CBT", headers=_CLOUD_HEADERS),
            _env("engaged", headers=_CLOUD_HEADERS),
            _env(_NOTE, headers=_CLOUD_HEADERS),
            _env("no", headers=_CLOUD_HEADERS),
        ])
        with c.stream("POST", f"/v1/activities/{aid}/generate?model=gpt-oss:120b-cloud") as r:
            _ = "".join(r.iter_text())
    body = json.loads(route.calls[0].request.content.decode())
    assert body["model"] == "gpt-oss:120b-cloud"
    assert body["minimum_inference_tier"] == 3
    assert "T" in body["known_entities"] and "C1" in body["known_entities"]
    got = c.get(f"/v1/activities/{aid}").json()
    assert got["provenance"]["model"] == "gpt-oss:120b-cloud"
    assert got["provenance"]["egress"] is True and got["provenance"]["tier"] == 3


def test_generate_cloud_409_surfaces_honest_error(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    aid = _mk_draft(c, cid)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=httpx.Response(409, headers={"X-TN-Refusal-Reason": "provider_unavailable"},
                                        json={"detail": "egress refused", "reason": "provider_unavailable"})
        )
        with c.stream("POST", f"/v1/activities/{aid}/generate?model=gpt-oss:120b-cloud") as r:
            assert r.status_code == 200  # stream committed to 200; error is an in-band event
            body = "".join(r.iter_text())
    events = [json.loads(ln) for ln in body.splitlines() if ln.strip()]
    err = [e for e in events if e.get("type") == "error"]
    assert err and "cloud" in err[0]["message"].lower()
    assert "local generation unavailable" not in err[0]["message"].lower()


def test_generate_cloud_409_residual_after_scrub_surfaces_firewall_message(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    aid = _mk_draft(c, cid)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=httpx.Response(409, headers={"X-TN-Refusal-Reason": "residual_after_scrub"},
                                        json={"detail": "egress refused", "reason": "residual_after_scrub"})
        )
        with c.stream("POST", f"/v1/activities/{aid}/generate?model=gpt-oss:120b-cloud") as r:
            assert r.status_code == 200  # stream committed to 200; error is an in-band event
            body = "".join(r.iter_text())
    events = [json.loads(ln) for ln in body.splitlines() if ln.strip()]
    err = [e for e in events if e.get("type") == "error"]
    assert err
    msg = err[0]["message"].lower()
    assert "de-identify" in msg or "firewall" in msg
    assert "no api key" not in msg


def test_put_inputs_updates_draft_and_is_draft_only(migrated_db):
    """M2b-1: the recorded-session flow creates the activity at record-start and persists the
    typed capture onto it at generate-time via PUT inputs."""
    from authhelper import make_authed_client

    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": f"PUTI-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post(
        "/v1/activities",
        json={"client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": ""}},
    ).json()["id"]
    r = c.put(f"/v1/activities/{aid}", json={"inputs": {"text": "typed later", "session_date": "2026-07-22"}})
    assert r.status_code == 200
    from app.db import SessionLocal
    from app.models import Activity

    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).inputs["text"] == "typed later"
    # draft-only: sign, then a PUT with inputs must refuse
    c.put(f"/v1/activities/{aid}", json={"final_content": "note body"})
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert c.put(f"/v1/activities/{aid}", json={"inputs": {"text": "sneak"}}).status_code == 409


def test_amend_of_a_purged_note_does_not_claim_a_lexicon_scan(migrated_db):
    """spec §7: with the source gone, detect_lexicon has nothing to scan. Claiming
    'lexicon_only' would assert a floor that never ran — grey, never green.

    "not_run" (not "source_absent"): the status must claim only what amend actually
    knows — the lexicon floor did not run — without asserting why. Reviewer-flagged:
    the source can also be missing from `user_input` for reasons OTHER than deletion
    (a recorded note's retained transcript lives on SessionRecording, not
    inputs["text"] — amend never joins it in). "not_run" reads true either way."""
    import uuid as _uuid

    from authhelper import make_authed_client

    from app.db import SessionLocal
    from app.models import Activity, Client

    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": f"ABS-{_uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "she mentioned wanting to hurt herself"},
    }).json()["id"]
    with SessionLocal() as s:
        s.get(Client, _uuid.UUID(cid)).retain_therapist_source = False
        a = s.get(Activity, _uuid.UUID(aid))
        a.final_content = "Client reported distress. Safety plan reviewed."
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    with SessionLocal() as s:  # NON-VACUOUS: the source really is gone
        assert "text" not in (s.get(Activity, _uuid.UUID(aid)).inputs or {})

    new = c.post(f"/v1/activities/{aid}/amend")
    assert new.status_code == 201  # amend is NEVER blocked (D6)
    assert new.json()["provenance"]["safety"]["scan_status"] == "not_run"


def test_amend_with_the_source_present_still_reports_lexicon_only(migrated_db):
    """The present-branch loop must actually run (not just skip to the same label
    "not_run" would produce): text that trips a lexicon pattern, then assert both
    the 201 and that a SafetyDetection row was really written — text that never
    matches anything couldn't tell a working loop from a silently-skipped one."""
    import uuid as _uuid

    from authhelper import make_authed_client

    from app.db import SessionLocal
    from app.models import Activity, SafetyDetection

    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": f"PRS-{_uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "she said she wanted to hurt herself"},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, _uuid.UUID(aid))
        a.final_content = "Signed note body."
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    new = c.post(f"/v1/activities/{aid}/amend")
    assert new.status_code == 201
    assert new.json()["provenance"]["safety"]["scan_status"] == "lexicon_only"
    new_id = new.json()["id"]
    with SessionLocal() as s:  # NON-VACUOUS: the loop really ran and wrote a row
        rows = s.query(SafetyDetection).filter_by(activity_id=_uuid.UUID(new_id)).all()
        assert len(rows) >= 1
        assert rows[0].category == "self_harm"


def test_amend_of_a_whitespace_only_source_reports_not_run(migrated_db):
    """A capture of '   ' is no more scannable than an empty one."""
    import uuid as _uuid

    from authhelper import make_authed_client

    from app.db import SessionLocal
    from app.models import Activity

    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": f"WSP-{_uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "   "},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, _uuid.UUID(aid))
        a.final_content = "Signed note body."
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    new = c.post(f"/v1/activities/{aid}/amend")
    assert new.json()["provenance"]["safety"]["scan_status"] == "not_run"
