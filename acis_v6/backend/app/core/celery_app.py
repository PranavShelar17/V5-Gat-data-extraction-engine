"""Celery Application Configuration for ACIS V6 Subphase 6.6 Async Diagnostics."""

from __future__ import annotations

import os

from celery import Celery

from app.core.config import get_settings


def create_celery_app() -> Celery:
    settings = get_settings()
    broker = os.environ.get("CELERY_BROKER_URL", settings.celery_broker_url)
    backend = os.environ.get("CELERY_RESULT_BACKEND", settings.celery_result_backend)
    eager = os.environ.get("CELERY_TASK_ALWAYS_EAGER", "").strip().lower() in {"1", "true", "yes"} or bool(
        settings.celery_task_always_eager
    )

    capp = Celery(
        "acis_v6_diagnostics",
        broker=broker,
        backend=backend,
        include=["app.tasks.diagnostics"],
    )
    capp.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        task_always_eager=eager,
        task_eager_propagates=False,
    )
    return capp


celery_app = create_celery_app()
