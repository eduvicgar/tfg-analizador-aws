"""
Colector para funciones Lambda.
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("lambda", "function"))
class LambdaCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        lmb = self._client("lambda")

        resp = lmb.get_function(FunctionName=resource.id)
        cfg = resp["Configuration"]

        # Concurrencia reservada (ResourceNotFoundException si no está configurada)
        reserved_concurrency = self._safe_call("get_function_concurrency",
                                               lambda: lmb.get_function_concurrency(FunctionName=resource.id)
                                               .get("ReservedConcurrentExecutions"))

        # URL de la función (puede no existir)
        function_url = self._safe_call("get_function_url_config",
                                       lambda: lmb.get_function_url_config(FunctionName=resource.id)
                                       .get("FunctionUrl"))

        # Tags
        tags = self._safe_call("list_tags", lambda: lmb.list_tags(Resource=resource.arn or resource.id).get("Tags", {}))

        # VPC config (puede estar vacía)
        vpc_cfg = cfg.get("VpcConfig") or {}
        vpc_info = None
        if vpc_cfg.get("VpcId"):
            vpc_info = {
                "vpc_id": vpc_cfg.get("VpcId"),
                "subnet_ids": vpc_cfg.get("SubnetIds", []),
                "security_group_ids": vpc_cfg.get("SecurityGroupIds", []),
            }

        return {
            "runtime": cfg.get("Runtime"),
            "memory_mb": cfg.get("MemorySize"),
            "timeout_s": cfg.get("Timeout"),
            "role": cfg.get("Role"),
            "reserved_concurrency": reserved_concurrency,
            "vpc_config": vpc_info,
            "dead_letter_target": (cfg.get("DeadLetterConfig") or {}).get("TargetArn"),
            "function_url": function_url,
            "tags": tags,
        }

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        fn = resource.id
        return [
            {
                "Id": "invocations",
                "Label": "Invocations",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/Lambda",
                        "MetricName": "Invocations",
                        "Dimensions": [{"Name": "FunctionName", "Value": fn}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "errors",
                "Label": "Errors",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/Lambda",
                        "MetricName": "Errors",
                        "Dimensions": [{"Name": "FunctionName", "Value": fn}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "duration",
                "Label": "Duration",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/Lambda",
                        "MetricName": "Duration",
                        "Dimensions": [{"Name": "FunctionName", "Value": fn}],
                    },
                    "Period": 300,
                    "Stat": "p95",
                },
            },
            {
                "Id": "throttles",
                "Label": "Throttles",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/Lambda",
                        "MetricName": "Throttles",
                        "Dimensions": [{"Name": "FunctionName", "Value": fn}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "concurrent_executions",
                "Label": "ConcurrentExecutions",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/Lambda",
                        "MetricName": "ConcurrentExecutions",
                        "Dimensions": [{"Name": "FunctionName", "Value": fn}],
                    },
                    "Period": 300,
                    "Stat": "Maximum",
                },
            },
        ]
