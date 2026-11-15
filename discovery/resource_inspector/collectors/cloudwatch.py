"""
Colector para recursos de CloudWatch: alarmas y grupos de logs.

Este colector no está ligado a un único tipo de recurso de resources_extraction,
sino que actúa como colector transversal. Se registra para los tipos de recurso
de CloudWatch que puedan aparecer en el JSON de descubrimiento.

Adicionalmente, el orquestador puede invocar directamente
CloudWatchSummaryCollector para obtener una visión global de las alarmas
sin asociarlos a recursos específicos.
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector


# CloudWatch no aparece como recurso en resources_extraction (no tiene mapper en normalize_boto3),
# pero se define el colector para que el orquestador pueda usarlo directamente.

class CloudWatchCollector(BaseCollector):
    """
    Recoge alarmas y grupos de logs de CloudWatch.
    Se usa directamente desde el orquestador como paso adicional opcional,
    sin estar ligado a un recurso específico.
    """
    def collect(self, resource: Resource) -> Dict:
        """
        Para compatibilidad con la interfaz BaseCollector.
        En la práctica se llaman collect_alarms() y collect_log_groups()
        directamente desde el orquestador.
        """
        raise NotImplementedError(
            "Usa collect_alarms() o collect_log_groups() directamente"
        )

    def collect_alarms(self) -> List[Dict]:
        """Recoge todas las alarmas de CloudWatch en la región."""
        cw = self._client("cloudwatch")
        alarms = []
        for page in self._pages(cw, "describe_alarms"):
            for a in page.get("MetricAlarms", []):
                alarms.append({
                    "alarm_name": a.get("AlarmName"),
                    "alarm_arn": a.get("AlarmArn"),
                    "state": a.get("StateValue"),
                    "metric_name": a.get("MetricName"),
                    "namespace": a.get("Namespace"),
                    "dimensions": {
                        d["Name"]: d["Value"]
                        for d in a.get("Dimensions", [])
                    },
                    "statistic": a.get("Statistic") or a.get("ExtendedStatistic"),
                    "threshold": a.get("Threshold"),
                    "comparison": a.get("ComparisonOperator"),
                    "alarm_actions": a.get("AlarmActions", [])
                })
        return alarms
