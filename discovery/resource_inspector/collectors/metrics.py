"""
Colector de métricas de CloudWatch.

Ejecuta consultas de GetMetricData en lotes para minimizar el número de
llamadas a la API. Cada colector de servicio declara sus métricas relevantes
a través del método metrics_queries(). Este módulo las recoge y ejecuta.
"""
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from botocore.exceptions import ClientError
from ..base import _RETRY_CONFIG

# Número máximo de consultas por llamada a GetMetricData (límite de la API)
_MAX_QUERIES_PER_CALL = 500

# Ventana de tiempo para métricas (1 hora hacia atrás por defecto)
DEFAULT_LOOKBACK_HOURS = 1


class MetricsCollector:
    """
    Ejecuta consultas de CloudWatch GetMetricData en lotes.
    """
    def __init__(
        self,
        session: Any,
        region: str,
        lookback_hours: int = DEFAULT_LOOKBACK_HOURS,
    ):
        self._cw = session.client("cloudwatch", region_name=region, config=_RETRY_CONFIG)
        self._end_time = datetime.now(timezone.utc)
        self._start_time = self._end_time - timedelta(hours=lookback_hours)

    def fetch(self, queries: List[Dict]) -> Dict:
        if not queries:
            return {}

        results: Dict = {}
        paginator = self._cw.get_paginator("get_metric_data")

        for i in range(0, len(queries), _MAX_QUERIES_PER_CALL):
            batch = queries[i: i + _MAX_QUERIES_PER_CALL]
            try:
                pages = paginator.paginate(
                    MetricDataQueries=batch,
                    StartTime=self._start_time,
                    EndTime=self._end_time,
                    ScanBy="TimestampAscending",
                )
                for page in pages:
                    for r in page.get("MetricDataResults", []):
                        label = r.get("Label") or r.get("Id", "unknown")
                        entry = results.setdefault(
                            label, {"timestamps": [], "values": [], "status": None}
                        )
                        entry["timestamps"].extend(t.isoformat() for t in r.get("Timestamps", []))
                        entry["values"].extend(r.get("Values", []))
                        entry["status"] = r.get("StatusCode")
            except ClientError as e:
                code = e.response["Error"]["Code"]
                print(
                    f"[aviso] MetricsCollector.fetch: lote {i}-{i + len(batch)}: {code}",
                    file=sys.stderr,
                )

        return results
