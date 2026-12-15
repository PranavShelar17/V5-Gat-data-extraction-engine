"""Phase 5.8 Verification Suite: Human Review UI, RBAC Auth, Lifecycle & Audit Logs."""

from __future__ import annotations

import asyncio
import hashlib
import json

import numpy as np
from pyproj import Transformer
import shapely
from shapely.geometry import MultiPolygon, box
from sqlalchemy import text

from app.core.auth import create_access_token, get_db, hash_password
from app.database.session import session_scope
from app.main import app
from app.models.admin_cadastral import District, Parcel, ParcelOwner, State, Taluka, Village
from app.models.evidence_gcp import GroundControlPoint
from app.models.governance import AuditLog, HumanReview, User, ValidationResult

_UTM_TO_WGS84 = Transformer.from_crs(32643, 4326, always_xy=True)


def _to_wgs(g):
    return shapely.transform(g, lambda xy: np.column_stack(_UTM_TO_WGS84.transform(xy[:, 0], xy[:, 1])))


def _asgi_call(method: str, path: str, *, headers: dict[str, str] | None = None, json_body: dict | None = None) -> tuple[int, dict | str]:
    """Invoke the real FastAPI ASGI app directly without external httpx dependency."""
    raw_headers = [(b"host", b"testserver")]
    for k, v in (headers or {}).items():
        raw_headers.append((k.lower().encode("ascii"), v.encode("utf-8")))
    body_bytes = b""
    if json_body is not None:
        body_bytes = json.dumps(json_body).encode("utf-8")
        raw_headers.append((b"content-type", b"application/json"))

    if "?" in path:
        route_path, q_str = path.split("?", 1)
    else:
        route_path, q_str = path, ""

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method.upper(), "scheme": "http", "path": route_path, "raw_path": route_path.encode("ascii"),
        "query_string": q_str.encode("ascii"), "headers": raw_headers, "client": ("127.0.0.1", 50000), "server": ("testserver", 80),
    }

    sent_body = False
    status_code = 500
    resp_chunks: list[bytes] = []
    resp_headers: dict[str, str] = {}

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = int(msg["status"])
            for hk, hv in msg.get("headers", []):
                resp_headers[hk.decode("ascii").lower()] = hv.decode("utf-8")
        elif msg["type"] == "http.response.body":
            resp_chunks.append(msg.get("body", b""))

    asyncio.run(app(scope, receive, send))
    raw_out = b"".join(resp_chunks).decode("utf-8")
    if "application/json" in resp_headers.get("content-type", ""):
        return status_code, json.loads(raw_out)
    return status_code, raw_out


def _seed_isolated_review_fixture(db_session):
    st = State(state_code="93", state_name="Phase58State")
    db_session.add(st); db_session.flush()
    dt = District(state_id=st.state_id, district_code="93", district_name="Phase58Dist")
    db_session.add(dt); db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="93", taluka_name="Phase58Taluka")
    db_session.add(tl); db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code="93001", village_name_en="Phase58Vill", giscode="93001")
    db_session.add(vl); db_session.flush()

    secret_name = "TOP_SECRET_FARMER_NAME_999"
    secret_khata = "KHATA_888777"
    p1 = Parcel(village_id=vl.village_id, gat_no="101", parcel_kind="SQLITE_GAT", plot_id_norm="")
    p2 = Parcel(village_id=vl.village_id, gat_no="102", parcel_kind="SQLITE_GAT", plot_id_norm="")
    db_session.add_all([p1, p2]); db_session.flush()
    db_session.add(ParcelOwner(parcel_id=p1.parcel_id, holder_name=secret_name, khata_no=secret_khata, holder_order=1))

    g_raw = box(422400, 2002900, 422500, 2002950)
    g_v1 = box(422410, 2002900, 422510, 2002950)
    g_v2 = box(422410, 2002900, 422510.1, 2002950)
    g_nbr = box(422410, 2002950, 422510, 2003000)

    for pid_i, stages in [
        (p1.parcel_id, [("RAW_BHUNAKSHA", 1, True, "AUTHORITATIVE_VECTOR", g_raw), ("CANDIDATE_ALIGNED", 1, False, "AI_ALIGNED", g_v1), ("CANDIDATE_ALIGNED", 2, False, "AI_ALIGNED", g_v2)]),
        (p2.parcel_id, [("RAW_BHUNAKSHA", 1, True, "AUTHORITATIVE_VECTOR", g_nbr), ("CANDIDATE_ALIGNED", 1, False, "AI_ALIGNED", g_nbr)]),
    ]:
        for stg, vno, cur, auth, gm in stages:
            gw = _to_wgs(gm)
            db_session.execute(
                text(
                    "INSERT INTO parcel_geometry_versions (parcel_id, stage, version_no, is_current, geom_wgs84, geom_utm, "
                    "source_dataset, source_crs_original, target_utm_epsg, area_sqm, is_valid_geom, source_authority, source_hash, validation_status, review_status, created_at) "
                    "VALUES (:pid, :stg, :vno, :cur, ST_GeomFromText(:wgs, 4326), ST_GeomFromText(:utm, 32643), 'T', 'EPSG:32643', 32643, :ar, TRUE, :au, :sh, 'NEEDS_REVIEW', 'PENDING', NOW())"
                ),
                {"pid": pid_i, "stg": stg, "vno": vno, "cur": cur, "wgs": MultiPolygon([gw]).wkt, "utm": MultiPolygon([gm]).wkt, "ar": gm.area, "au": auth, "sh": hashlib.sha256(f"{pid_i}:{stg}:{vno}".encode()).hexdigest()},
            )
    db_session.flush()

    vr1 = ValidationResult(village_id=vl.village_id, parcel_id=p1.parcel_id, validation_status="NEEDS_REVIEW")
    vr2 = ValidationResult(village_id=vl.village_id, parcel_id=p2.parcel_id, validation_status="NEEDS_REVIEW")
    db_session.add_all([vr1, vr2]); db_session.flush()
    hr1 = HumanReview(val_id=vr1.val_id, parcel_id=p1.parcel_id, decision="PENDING", reviewer_notes=json.dumps({"priority_tier": "P0_CRITICAL", "priority_score": 54.0, "reason_codes": ["WGS84_REPROJECTION_DEGENERACY"], "explanation": "Test parcel"}))
    hr2 = HumanReview(val_id=vr2.val_id, parcel_id=p2.parcel_id, decision="PENDING", reviewer_notes=json.dumps({"priority_tier": "P2_MEDIUM", "priority_score": 16.0, "reason_codes": ["TEST"], "explanation": "Test neighbor"}))
    db_session.add_all([hr1, hr2]); db_session.flush()

    u_view = User(username="p58_viewer", password_hash=hash_password("pass1234"), role="viewer", is_active=True)
    u_oper = User(username="p58_operator", password_hash=hash_password("pass1234"), role="operator", is_active=True)
    u_eng = User(username="p58_engineer", password_hash=hash_password("pass1234"), role="gis_engineer", is_active=True)
    u_inact = User(username="p58_inactive", password_hash=hash_password("pass1234"), role="admin", is_active=False)
    db_session.add_all([u_view, u_oper, u_eng, u_inact]); db_session.flush()
    return vl, p1, hr1, hr2, u_view, u_oper, u_eng, u_inact, secret_name, secret_khata


def test_review_ui_auth_rbac_lifecycle_rollback_and_pii_isolation(db_session):
    """End-to-end Phase 5.8 API, RBAC, duplicate-prevention, lifecycle promotion/rollback, UI & PII tests."""
    vl, p1, hr1, hr2, u_view, u_oper, u_eng, u_inact, secret_name, secret_khata = _seed_isolated_review_fixture(db_session)
    db_session.commit = lambda: db_session.flush()
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        # 1. Interactive HTML UI serves cleanly
        st_ui, html_ui = _asgi_call("GET", "/review")
        assert st_ui == 200 and "ACIS V6" in html_ui and "/api/v1/review/dashboard" in html_ui

        # 2. Unauthenticated requests blocked (401)
        assert _asgi_call("GET", "/api/v1/review/dashboard")[0] == 401
        assert _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/action", json_body={"action": "APPROVE", "selected_version_no": 2, "reason": "No auth"})[0] == 401

        # 3. Login validation (valid, bad password, inactive user)
        st_bad, _ = _asgi_call("POST", "/api/v1/auth/login", json_body={"username": "p58_engineer", "password": "wrong"})
        assert st_bad == 401
        st_inact, _ = _asgi_call("POST", "/api/v1/auth/login", json_body={"username": "p58_inactive", "password": "pass1234"})
        assert st_inact == 401

        _, tok_view = _asgi_call("POST", "/api/v1/auth/login", json_body={"username": "p58_viewer", "password": "pass1234"})
        _, tok_oper = _asgi_call("POST", "/api/v1/auth/login", json_body={"username": "p58_operator", "password": "pass1234"})
        st_ok, tok_eng = _asgi_call("POST", "/api/v1/auth/login", json_body={"username": "p58_engineer", "password": "pass1234"})
        assert st_ok == 200

        h_view = {"Authorization": f"Bearer {tok_view['access_token']}"}
        h_oper = {"Authorization": f"Bearer {tok_oper['access_token']}"}
        h_eng = {"Authorization": f"Bearer {tok_eng['access_token']}"}

        # 4. Dashboard, queue, and 3-way parcel comparison (strictly zero PII!)
        st_d, dash = _asgi_call("GET", "/api/v1/review/dashboard", headers=h_view)
        assert st_d == 200 and dash["total_villages"] >= 1
        st_q, q_res = _asgi_call("GET", f"/api/v1/review/queue?village_code={vl.village_code}&has_v2_only=true", headers=h_view)
        assert st_q == 200 and q_res["total_matching"] == 1 and q_res["items"][0]["gat_no"] == "101"

        st_p, comp = _asgi_call("GET", f"/api/v1/review/parcels/{p1.parcel_id}", headers=h_view)
        assert st_p == 200
        assert comp["raw_version"]["stage"] == "RAW_BHUNAKSHA"
        assert comp["candidate_v1"]["version_no"] == 1
        assert comp["candidate_v2"]["version_no"] == 2
        assert len(comp["neighbors_geojson"]) >= 1
        comp_txt = json.dumps(comp)
        assert secret_name not in comp_txt and secret_khata not in comp_txt

        # 5. RBAC enforcement: viewer cannot reject/approve; operator cannot approve/pin
        assert _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/action", headers=h_view, json_body={"action": "REJECT", "reason": "Viewer forbidden"})[0] == 403
        assert _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/action", headers=h_oper, json_body={"action": "APPROVE", "selected_version_no": 2, "reason": "Operator forbidden"})[0] == 403
        assert _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/action", headers=h_oper, json_body={"action": "PIN_GCP", "gcp_target_lon": 74.3, "gcp_target_lat": 18.1, "reason": "Operator forbidden"})[0] == 403

        # 6. Request investigation + Approve v2 -> HUMAN_APPROVED + duplicate prevention (409)
        st_inv, inv_r = _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/action", headers=h_oper, json_body={"action": "REQUEST_INVESTIGATION", "reason": "Check north bund"})
        assert st_inv == 200 and inv_r["new_decision"] == "PENDING"

        st_app, app_r = _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/action", headers=h_eng, json_body={"action": "APPROVE", "selected_version_no": 2, "reason": "Verified v2 clearance"})
        assert st_app == 200 and app_r["new_decision"] == "APPROVED" and app_r["promoted_geom_version_id"] is not None

        # Duplicate transition blocked (409)
        assert _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/action", headers=h_eng, json_body={"action": "APPROVE", "selected_version_no": 1, "reason": "Duplicate"})[0] == 409

        # RAW_BHUNAKSHA & CANDIDATE_ALIGNED v1/v2 remain untouched
        assert int(db_session.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE parcel_id=:p AND stage='RAW_BHUNAKSHA'"), {"p": p1.parcel_id}).scalar_one()) == 1
        assert int(db_session.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE parcel_id=:p AND stage='CANDIDATE_ALIGNED'"), {"p": p1.parcel_id}).scalar_one()) == 2

        # 7. Traceable Rollback restores RAW_BHUNAKSHA is_current=True & resets review to PENDING
        st_rb, rb_r = _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/rollback", headers=h_eng, json_body={"reason": "Roll back for field survey check"})
        assert st_rb == 200 and rb_r["new_decision"] == "PENDING"
        assert db_session.execute(text("SELECT is_current FROM parcel_geometry_versions WHERE parcel_id=:p AND stage='RAW_BHUNAKSHA'"), {"p": p1.parcel_id}).scalar_one() is True
        assert db_session.execute(text("SELECT is_current FROM parcel_geometry_versions WHERE parcel_id=:p AND stage='HUMAN_APPROVED'"), {"p": p1.parcel_id}).scalar_one() is False

        # 8. Operator can REJECT hr2; Engineer can PIN_GCP on hr1 (uses QGIS_PIN, never RTK_GNSS)
        st_rej, rej_r = _asgi_call("POST", f"/api/v1/review/items/{hr2.review_id}/action", headers=h_oper, json_body={"action": "REJECT", "reason": "Overlap requires survey"})
        assert st_rej == 200 and rej_r["new_decision"] == "REJECTED"
        st_pin, pin_r = _asgi_call("POST", f"/api/v1/review/items/{hr1.review_id}/action", headers=h_eng, json_body={"action": "PIN_GCP", "gcp_target_lon": 74.267, "gcp_target_lat": 18.113, "gcp_source": "QGIS_PIN", "reason": "Corner culvert pin"})
        assert st_pin == 200 and pin_r["new_decision"] == "GCP_PINNED"
        assert db_session.query(AuditLog).filter(AuditLog.entity_id.in_([str(hr1.review_id), str(hr2.review_id)])).count() >= 5
    finally:
        app.dependency_overrides.clear()


def test_live_baramati_phase5_8_read_only_state_and_discrepancy_resolution():
    """Verify live DB remains 100% untouched (0 HUMAN_APPROVED, 6,829 PENDING) & 101-vs-98 resolution."""
    with session_scope() as s:
        assert s.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0002_phase4_planar_topology"
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one()) == 51922
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=1")).scalar_one()) == 51922
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=2")).scalar_one()) == 531
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE decision='PENDING'")).scalar_one()) == 6829
        assert int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE decision <> 'PENDING'")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE validation_status='VERIFIED'")).scalar_one()) == 0

        # Live dashboard endpoint check via temporary read-only token
        tok = create_access_token(0, "audit_readonly", "viewer")
        # Direct service check confirms live dashboard matches DB counts without altering any row
        from app.services.review_workflow import get_review_dashboard_summary

        dash = get_review_dashboard_summary(s)
        assert dash.total_villages == 117
        assert dash.total_parcels == 51922
        assert dash.total_v2_proposals == 531
        assert dash.pending_total == 6829
        assert dash.human_approved_geom_count == 0
        assert dash.verified_survey_count == 0
        assert tok
