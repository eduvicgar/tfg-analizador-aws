"""Actualización manual y periódica de las capturas de CloudWatch."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING, Literal, NamedTuple
from zoneinfo import ZoneInfo

import streamlit as st

if TYPE_CHECKING:
    from discovery.account_context import AccountContext


DEFAULT_LOOKBACK_HOURS = 2
AUTO_REFRESH_SECONDS = 5 * 60
POLL_SECONDS = 5

_locks: dict[Path, Lock] = {}
_locks_guard = Lock()


class RefreshResult(NamedTuple):
    level: Literal["success", "warning", "error"]
    message: str


def refresh_from_inventory(account: AccountContext, lookback_hours: int) -> RefreshResult:
    with _locks_guard:
        lock = _locks.setdefault(account.metrics, Lock())
    if not lock.acquire(blocking=False):
        return RefreshResult("warning", "Ya hay una actualización de métricas en curso para esta cuenta.")

    try:
        return _collect_snapshot(account, lookback_hours)
    finally:
        lock.release()


def _collect_snapshot(account: AccountContext, lookback_hours: int) -> RefreshResult:
    from botocore.exceptions import BotoCoreError, ClientError

    from analysis.metrics.metrics_dataset import metrics_from_snapshot
    from discovery.resource_inspector import metrics_refresh
    from discovery.resource_inspector.inspector import load_discovery_results

    try:
        resources = load_discovery_results(str(account.inventory))
    except FileNotFoundError:
        return RefreshResult("warning", "Ejecuta el descubrimiento para generar el inventario de recursos.")
    except (OSError, ValueError, KeyError, TypeError) as error:
        return RefreshResult("error", f"No se pudo leer el inventario. {error}")
    if not resources:
        return RefreshResult("warning", "El inventario no contiene recursos.")

    try:
        snapshot = metrics_refresh.refresh_metrics(resources, session=account.session, lookback_hours=lookback_hours)
        samples = metrics_from_snapshot(snapshot, account.metrics.stem)
        usable = samples[(samples["status"] != "PartialData") & samples["value"].notna()]
        if usable.empty:
            return RefreshResult(
                "warning", "CloudWatch no devolvió métricas utilizables. Se conserva la captura anterior."
            )
        metrics_refresh.save_metrics_snapshot(snapshot, account.metrics)
    except (BotoCoreError, ClientError, OSError, ValueError) as error:
        return RefreshResult("error", f"No se pudieron actualizar las métricas. {error}")

    count = len(usable[["region", "service", "resource_id"]].drop_duplicates())
    return RefreshResult("success", f"Métricas actualizadas para {count} recurso(s).")


def defer_auto_refresh() -> None:
    """Da al botón manual el turno cuando coincide con una consulta programada."""
    state = st.session_state
    schedule = state.get("metrics_refresh_schedule")
    if schedule is not None:
        scope, _ = schedule
        state.metrics_refresh_schedule = scope, monotonic() + AUTO_REFRESH_SECONDS


def show_auto_refresh(*, refresh_page: bool) -> None:
    state = st.session_state
    enabled = st.sidebar.toggle("Actualizar métricas cada 5 minutos", key="metrics_auto_refresh_enabled")
    historical = state.get("use_historical_results", False)
    if not enabled or historical:
        state.pop("metrics_refresh_schedule", None)
        state.pop("metrics_auto_refresh_result", None)
        if enabled:
            st.sidebar.caption("Actualización automática en pausa mientras consultas datos históricos.")
        return

    initial_run = True

    @st.fragment(run_every=POLL_SECONDS)
    def update_metrics() -> None:
        if not state.get("metrics_auto_refresh_enabled") or state.get("use_historical_results"):
            return

        account = state.get("aws_context")
        if account is None:
            state.pop("metrics_refresh_schedule", None)
            state.pop("metrics_auto_refresh_result", None)
            st.caption("Actualización automática en pausa. Valida la sesión de AWS desde Inicio.")
            return

        scope = account.profile, account.metrics
        now = monotonic()
        scheduled_scope, deadline = state.get("metrics_refresh_schedule", (None, None))
        if scope != scheduled_scope:
            state.metrics_refresh_schedule = scope, now + AUTO_REFRESH_SECONDS
            state.pop("metrics_auto_refresh_result", None)
        elif now >= deadline:
            state.metrics_refresh_schedule = scope, now + AUTO_REFRESH_SECONDS
            lookback = state.get("metrics_lookback_hours") or DEFAULT_LOOKBACK_HOURS
            with st.spinner("Consultando CloudWatch…", show_time=True):
                result = refresh_from_inventory(account, lookback)
            state.metrics_auto_refresh_result = result
            # En la ejecución inicial, la página aún va a leer la última captura.
            if result.level == "success" and refresh_page and not initial_run:
                st.rerun()

        try:
            saved_at = datetime.fromtimestamp(account.metrics.stat().st_mtime, ZoneInfo("Europe/Madrid"))
        except OSError:
            st.caption("En espera de una captura de CloudWatch.")
        else:
            st.caption(f"Última captura guardada el {saved_at:%d/%m/%Y} a las {saved_at:%H:%M %Z}.")

        result = state.get("metrics_auto_refresh_result")
        if result is not None and result.level != "success":
            getattr(st, result.level)(result.message)

    with st.sidebar:
        update_metrics()
    initial_run = False
