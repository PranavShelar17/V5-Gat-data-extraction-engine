"""Subphase 6.6 Survey / RTK-GNSS Control & Celery/Redis Async Diagnostic Tests."""

from __future__ import annotations

import asyncio
import json

from sqlalchemy import text

from app.core.auth import clear_revoked_token_cache, create_access_token, get_db, hash_password
from app.database.session import session_scope
from app.main import app
from app.models.governance import ProcessingJob, User
from app.services.survey_control import compute_independent_validation_metrics


def _asgi_call(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict | None = None,
) -> tuple[int, dict]:
    raw_headers = [(b"host", b"testserver")]
    for k, v in (headers or {}).items():
        raw_headers.append((k.lower().encode("ascii"), v.encode("utf-8")))
    body_bytes = b""
    if json_body is not None:
        body_bytes = json.dumps(json_body).encode("utf-8")
        raw_headers.append((b"content-type", b"application/json"))
    route_path, q_str = path.split("?", 1) if "?" in path else (path, "")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": route_path,
        "raw_path": route_path.encode("ascii"),
        "query_string": q_str.encode("ascii"),
        "headers": raw_headers,
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    sent = False
    status_code = 500
    chunks: list[bytes] = []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = int(msg["status"])
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    asyncio.run(app(scope, receive, send))
    return status_code, json.loads(b"".join(chunks).decode("utf-8"))


def test_independent_validation_metrics_separation():
    empty = compute_independent_validation_metrics([])
    assert empty["eligible_validate_count"] == 0
    assert empty["rmse_m"] is None and empty["p95_error_m"] is None

    stats = compute_independent_validation_metrics([0.2, 0.4, 0.6, 0.8, 1.0])
    assert stats["eligible_validate_count"] == 5
    assert stats["median_error_m"] == 0.6
    assert stats["max_error_m"] == 1.0
    assert stats["rmse_m"] > 0


def test_survey_validation_and_celery_async_diagnostics(monkeypatch):
    clear_revoked_token_cache()
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "true")

    with session_scope() as db:
        savepoint = db.begin_nested()
        orig_commit = db.commit
        db.commit = db.flush
        try:
            u_view = User(
                username="p66_viewer",
                password_hash=hash_password("ViewPass_123!", min_length=8),
                role="viewer",
                is_active=True,
            )
            u_eng = User(
                username="p66_eng",
                password_hash=hash_password("EngPass_123!", min_length=8),
                role="gis_engineer",
                is_active=True,
            )
            u_qa = User(
                username="p66_qa",
                password_hash=hash_password("QaPass_123!", min_length=8),
                role="qa_approver",
                is_active=True,
            )
            db.add_all([u_view, u_eng, u_qa])
            db.flush()

            def _override_get_db():
                yield db

            app.dependency_overrides[get_db] = _override_get_db
            h_view = {"Authorization": f"Bearer {create_access_token(int(u_view.user_id), u_view.username, u_view.role)}"}
            h_eng = {"Authorization": f"Bearer {create_access_token(int(u_eng.user_id), u_eng.username, u_eng.role)}"}
            h_qa = {"Authorization": f"Bearer {create_access_token(int(u_qa.user_id), u_qa.username, u_qa.role)}"}

            # 1. RBAC: viewer cannot validate import or submit jobs
            assert _asgi_call(
                "POST",
                "/api/v1/survey/validate-import",
                headers=h_view,
                json_body={"batch_label": "B1", "source_filename": "f.json", "points": []},
            )[0] in (403, 422)
            assert _asgi_call(
                "POST",
                "/api/v1/analysis/jobs",
                headers=h_view,
                json_body={"job_type": "GEOMETRY_VALIDITY_AUDIT", "scope_type": "TALUKA"},
            )[0] == 403

            # 2. Survey dry-run validation: valid RTK + valid visual + quarantined invalid/conflict rows
            st_sv, sv = _asgi_call(
                "POST",
                "/api/v1/survey/validate-import",
                headers=h_eng,
                json_body={
                    "batch_label": "P66_DRY_RUN",
                    "source_filename": "rtk_sample.json",
                    "points": [
                        {
                            "point_id": "RTK_1",
                            "source_type": "RTK_GNSS",
                            "split_role": "VALIDATE",
                            "crs": "EPSG:4326",
                            "x": 74.5025,
                            "y": 18.2085,
                            "stated_accuracy_m": 0.05,
                            "instrument_or_method": "Trimble R12i",
                            "survey_date": "2026-12-16",
                        },
                        {
                            "point_id": "VIS_1",
                            "source_type": "IMAGERY_REFERENCE",
                            "split_role": "FIT",
                            "crs": "EPSG:4326",
                            "x": 74.5100,
                            "y": 18.2100,
                            "stated_accuracy_m": 1.5,
                        },
                        {
                            "point_id": "RTK_1",
                            "source_type": "RTK_GNSS",
                            "split_role": "FIT",
                            "crs": "EPSG:4326",
                            "x": 74.5025,
                            "y": 18.2085,
                            "stated_accuracy_m": 0.05,
                            "instrument_or_method": "Trimble R12i",
                            "survey_date": "2026-12-16",
                        },
                        {
                            "point_id": "BAD_CRS",
                            "source_type": "RTK_GNSS",
                            "split_role": "AUDIT",
                            "crs": "EPSG:3857",
                            "x": 0.0,
                            "y": 0.0,
                            "stated_accuracy_m": 0.05,
                        },
                    ],
                },
            )
            assert st_sv == 200
            assert sv["geometry_mutated"] is False and sv["auto_approved"] is False
            assert sv["validated_count"] == 2
            assert sv["quarantined_count"] == 2
            assert sv["survey_grade_validated_count"] == 1
            assert sv["visual_reference_validated_count"] == 1

            # 3. Eager Celery diagnostic execution across allowlisted job types
            for jtype in (
                "GEOMETRY_VALIDITY_AUDIT",
                "TOPOLOGY_AND_ADJACENCY_AUDIT",
                "VILLAGE_SEAM_AUDIT",
                "GCP_DISTRIBUTION_AUDIT",
            ):
                st_j, job = _asgi_call(
                    "POST",
                    "/api/v1/analysis/jobs",
                    headers=h_eng,
                    json_body={"job_type": jtype, "scope_type": "TALUKA"},
                )
                assert st_j == 201
                assert job["status"] == "SUCCEEDED"
                assert job["progress_pct"] == 100
                assert job["read_only_geometry"] is True
                assert job["result_summary"] is not None
                if jtype == "GCP_DISTRIBUTION_AUDIT":
                    assert job["result_summary"]["rtk_survey_gcps"] == 0
                    assert job["result_summary"]["epistemic_status"] == "UNVERIFIED_NO_GCP"

                # Viewer cannot read engineer's job; QA approver can
                assert _asgi_call("GET", f"/api/v1/analysis/jobs/{job['job_id']}", headers=h_view)[0] == 403
                assert _asgi_call("GET", f"/api/v1/analysis/jobs/{job['job_id']}", headers=h_qa)[0] == 200

            # 4. Duplicate active QUEUED job protection (409) & cancel
            q_job = ProcessingJob(scope_type="TALUKA", scope_id="GEOMETRY_VALIDITY_AUDIT:TALUKA", status="QUEUED")
            db.add(q_job)
            db.flush()
            st_dup, _ = _asgi_call(
                "POST",
                "/api/v1/analysis/jobs",
                headers=h_eng,
                json_body={"job_type": "GEOMETRY_VALIDITY_AUDIT", "scope_type": "TALUKA"},
            )
            assert st_dup == 409

            st_can, can_body = _asgi_call(
                "POST", f"/api/v1/analysis/jobs/{q_job.job_id}/cancel", headers=h_eng
            )
            assert st_can == 200 and can_body["status"] == "CANCELLED"
        finally:
            app.dependency_overrides.clear()
            clear_revoked_token_cache()
            db.commit = orig_commit
            savepoint.rollback()
            db.rollback()
