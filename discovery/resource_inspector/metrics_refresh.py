"""Recoge métricas de CloudWatch para recursos de un inventario existente."""

import json
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from ..diagram_builder.resource import Resource
from .base import REGISTRY
from .collectors.ecs import ECSServiceCollector
from .collectors.metrics import DEFAULT_LOOKBACK_HOURS, MetricsCollector
from .data_models import CollectionStatus, InspectionResult


METRICS_ONLY = {
    ("ecs", "service"): ECSServiceCollector.metrics_queries,
}


def refresh_metrics(
    resources: Iterable[Resource],
    *,
    session: boto3.Session | None = None,
    lookback_hours: int = DEFAULT_LOOKBACK_HOURS,
    output_path: str | Path | None = None,
) -> dict:
    """Devuelve la captura y la guarda como JSON si se indica output_path."""
    if lookback_hours <= 0:
        raise ValueError("La ventana de métricas debe ser mayor que cero.")

    collected_at = datetime.now(timezone.utc)
    session = session or boto3.Session()
    regional_collectors: dict[str, MetricsCollector] = {}
    results = [
        _refresh_resource(resource, session, lookback_hours, regional_collectors)
        for resource in resources
    ]

    snapshot = {
        "metadata": {
            "collected_at": collected_at.isoformat(),
            "regions": sorted({result.region for result in results if result.region}),
            "collect_metrics": True,
            "metrics_lookback_hours": lookback_hours,
            "total_resources": len(results),
        },
        "resources": [result.to_dict() for result in results],
    }
    if output_path is not None:
        save_metrics_snapshot(snapshot, output_path)
    return snapshot


def _refresh_resource(
    resource: Resource,
    session: boto3.Session,
    lookback_hours: int,
    regional_collectors: dict[str, MetricsCollector],
) -> InspectionResult:
    region = resource.region
    if not region:
        return InspectionResult.failed(resource, "El recurso no tiene región en el inventario.")

    key = (resource.service, resource.type)
    if key in METRICS_ONLY:
        queries = METRICS_ONLY[key](resource)
    else:
        collector_cls = REGISTRY.get(key)
        if collector_cls is None:
            return InspectionResult.not_supported(resource)
        queries = collector_cls(session, region).metrics_queries(resource)
    if not queries:
        return InspectionResult.not_supported(resource)

    try:
        if region not in regional_collectors:
            regional_collectors[region] = MetricsCollector(session, region, lookback_hours)
        # fetch() agrupa por etiqueta, así que cada llamada abarca un único recurso.
        metrics = regional_collectors[region].fetch(queries)
    except (BotoCoreError, ClientError) as error:
        return InspectionResult.failed(resource, f"{type(error).__name__}: {error}")

    if not metrics:
        return InspectionResult.failed(resource, "CloudWatch no devolvió resultados para las consultas.")

    expected_labels = {query.get("Label") or query["Id"] for query in queries}
    warnings = [
        f"{label}: sin resultado de CloudWatch"
        for label in sorted(expected_labels - metrics.keys())
    ]
    for label, series in metrics.items():
        if series["status"] != "Complete":
            warnings.append(f"{label}: estado de CloudWatch {series['status']}")

    return InspectionResult(
        resource_id=resource.id,
        arn=resource.arn,
        service=resource.service,
        resource_type=resource.type,
        region=region,
        collected_at=datetime.now(timezone.utc),
        status=CollectionStatus.PARTIAL if warnings else CollectionStatus.SUCCESS,
        warnings=warnings,
        details={"metrics": metrics},
    )


def save_metrics_snapshot(snapshot: dict, path: str | Path) -> None:
    """Guarda la captura con un reemplazo atómico del archivo."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temporary_dir:
        temporary_path = Path(temporary_dir) / path.name
        with temporary_path.open("w", encoding="utf-8") as file:
            json.dump(snapshot, file, ensure_ascii=False, indent=2)
            file.write("\n")
        temporary_path.replace(path)
