"""
Colector para máquinas de estado de Step Functions.
"""
import json
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register

_MAX_RECENT_EXECUTIONS = 10


@register(("stepfunctions", "state_machine"))
class StepFunctionsCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        sfn = self._client("stepfunctions")
        sm_arn = resource.arn or resource.id
        details = sfn.describe_state_machine(stateMachineArn=sm_arn)

        # Número de estados en la definición
        state_count = None
        definition_str = details.get("definition")
        if definition_str:
            try:
                definition = json.loads(definition_str)
                state_count = len(definition.get("States", {}))
            except (json.JSONDecodeError, TypeError):
                pass

        # Ejecuciones recientes (limitadas a _MAX_RECENT_EXECUTIONS)
        recent_executions = self._safe_call("list_executions", lambda: len(
            sfn.list_executions(stateMachineArn=sm_arn).get("executions", [])[:_MAX_RECENT_EXECUTIONS]))

        # Tags
        tags = self._safe_call("list_tags_for_resource", lambda: self._tags_to_dict(
            sfn.list_tags_for_resource(resourceArn=sm_arn).get("tags", [])
        )) or {}

        return {
            "name": details.get("name"),
            "status": details.get("status"),
            "type": details.get("type"),
            "role_arn": details.get("roleArn"),
            "state_count": state_count,
            "recent_executions": recent_executions,
            "tags": tags,
        }

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        sm_arn = resource.arn or resource.id
        return [
            {
                "Id": "executions_started",
                "Label": "ExecutionsStarted",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/States",
                        "MetricName": "ExecutionsStarted",
                        "Dimensions": [{"Name": "StateMachineArn", "Value": sm_arn}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "executions_failed",
                "Label": "ExecutionsFailed",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/States",
                        "MetricName": "ExecutionsFailed",
                        "Dimensions": [{"Name": "StateMachineArn", "Value": sm_arn}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "execution_time",
                "Label": "ExecutionTime",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/States",
                        "MetricName": "ExecutionTime",
                        "Dimensions": [{"Name": "StateMachineArn", "Value": sm_arn}],
                    },
                    "Period": 300,
                    "Stat": "p95",
                },
            },
        ]
