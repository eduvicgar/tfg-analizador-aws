"""
Orquestador del módulo resource_inspector.

Carga los recursos descubiertos en resources_extraction,
instancia el colector adecuado para cada tipo de recurso y recoge
información detallada de estado, configuración y métricas.

Estructura del JSON de salida:
{
  "metadata": { ... },
  "resources": [ InspectionResult.to_dict(), ... ],
  "cloudwatch": {
    "alarms": [ ... ],
    "log_groups": [ ... ]
  }
}
"""
import json
import os
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, List, Dict, Optional, Callable
import boto3
from botocore.config import Config
from ..diagram_builder.resource import Resource
from .base import REGISTRY, BaseCollector
from .collectors import *
from .collectors.cloudwatch import CloudWatchCollector
from .collectors.metrics import MetricsCollector, DEFAULT_LOOKBACK_HOURS
from .data_models import CollectionStatus, InspectionResult


def load_discovery_results(path: str) -> List[Resource]:
    """Carga el JSON de descubrimiento de resources_extraction y devuelve objetos Resource."""
    with open(path, encoding="utf-8") as f:
        return [Resource.from_dict(d) for d in json.load(f)]


def inspect(discovery_path: str = "discovery_results.json",
            output_path: str = "resultados/inspection_results.json",
            regions: Optional[List[str]] = None,
            session: Any = None,
            collect_metrics: bool = True,
            metrics_lookback_hours: int = DEFAULT_LOOKBACK_HOURS) -> List[Dict]:
    """Ejecuta la inspección completa de todos los recursos descubiertos."""
    start = time.perf_counter()
    session = session or boto3.Session()

    # Configuración de reintentos
    boto_config = Config(retries={"max_attempts": 8, "mode": "standard"})
    session._session.set_default_client_config(boto_config)

    resources = load_discovery_results(discovery_path)

    all_regions = regions or sorted({r.region for r in resources if r.region})
    by_region_type = defaultdict(lambda: defaultdict(list))
    for r in resources:
        by_region_type[r.region][(r.service, r.type)].append(r)

    all_results = []
    cloudwatch_data = {}

    for region in all_regions:
        region_resources = by_region_type.get(region, {})
        metrics_coll = None
        if collect_metrics:
            metrics_coll = MetricsCollector(session, region, metrics_lookback_hours)

        # Inspección de cada tipo de recurso
        for (service, res_type), res_list in region_resources.items():
            collector_cls = REGISTRY.get((service, res_type))
            if collector_cls is None:
                for r in res_list:
                    all_results.append(InspectionResult.not_supported(r))
                continue
            collector = collector_cls(session, region)

            for resource in res_list:
                result = _inspect_resource(resource, collector, metrics_coll)
                all_results.append(result)

        # Alarmas y grupos de logs de cloudwatch (una vez por región)
        cw_collector = CloudWatchCollector(session, region)

        alarms = _safe_call(cw_collector.collect_alarms) or []
        cloudwatch_data[region] = {"alarms": alarms}

    elapsed = time.perf_counter() - start

    results_dicts = [r.to_dict() for r in all_results]
    output = {
        "metadata": {
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "regions": all_regions,
            "collect_metrics": collect_metrics,
            "metrics_lookback_hours": metrics_lookback_hours if collect_metrics else None,
            "total_resources": len(all_results),
            "success_count": sum(1 for r in all_results if r.status == CollectionStatus.SUCCESS),
            "partial_count": sum(1 for r in all_results if r.status == CollectionStatus.PARTIAL),
            "failed_count": sum(1 for r in all_results if r.status == CollectionStatus.FAILED),
            "not_supported_count": sum(1 for r in all_results if r.status == CollectionStatus.NOT_SUPPORTED),
            "elapsed_seconds": round(elapsed, 2),
        },
        "resources": results_dicts,
        "cloudwatch": cloudwatch_data,
    }

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, default=_json_serializer)

    _print_summary(output["metadata"])

    return results_dicts


# ----------------------- FUNCIONES AUXILIARES -----------------------

def _inspect_resource(resource: Resource,
                      collector: BaseCollector,
                      metrics_coll: Optional[MetricsCollector]) -> InspectionResult:
    """Inspecciona un único recurso y devuelve un InspectionResult."""
    collected_at = datetime.now(timezone.utc)
    try:
        details = collector.collect(resource)
        warnings = collector._flush_warnings()
        status = CollectionStatus.PARTIAL if warnings else CollectionStatus.SUCCESS

        if metrics_coll is not None:
            queries = collector.metrics_queries(resource)
            if queries:
                metrics = _safe_call(lambda: metrics_coll.fetch(queries))
                if metrics:
                    details["metrics"] = metrics

    except Exception as e:
        error_msg = f"{type(e).__name__}: {e}"
        return InspectionResult.failed(resource, error_msg)

    return InspectionResult(
        resource_id=resource.id,
        arn=resource.arn,
        service=resource.service,
        resource_type=resource.type,
        region=resource.region,
        collected_at=collected_at,
        status=status,
        warnings=warnings,
        details=details,
    )


def _safe_call(function: Callable) -> Any:
    """Ejecuta function() capturando excepciones."""
    try:
        return function()
    except Exception:
        return None


def _print_summary(metadata: Dict) -> None:
    print("\n--- Resumen ---")
    print(f"Total: {metadata['total_resources']}")
    print(f"SUCCESS: {metadata['success_count']}")
    print(f"PARTIAL: {metadata['partial_count']}")
    print(f"FAILED: {metadata['failed_count']}")
    print(f"NOT_SUPPORTED: {metadata['not_supported_count']}")


def _json_serializer(obj: Any) -> Any:
    """Serializador JSON para tipos no soportados por defecto."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Tipo no serializable: {type(obj)!r}")
