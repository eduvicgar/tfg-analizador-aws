"""
Colector para tablas DynamoDB.
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("dynamodb", "ddb_table"))
class DynamoDBTableCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ddb = self._client("dynamodb")

        resp = ddb.describe_table(TableName=resource.name)
        t = resp["Table"]

        # TTL
        ttl = self._safe_call("describe_time_to_live", lambda: ddb.describe_time_to_live(TableName=resource.name)
                              .get("TimeToLiveDescription"))

        # Backups continuos (PITR)
        pitr = self._safe_call("describe_continuous_backups",
                               lambda: ddb.describe_continuous_backups(TableName=resource.name)
                               .get("ContinuousBackupsDescription"))

        # Tags
        tags = self._safe_call("list_tags_of_resource", lambda: self._tags_to_dict(
            ddb.list_tags_of_resource(ResourceArn=t.get("TableArn", resource.arn))
            .get("Tags", [])
        )) or {}

        # Claves
        key_schema = {
            k["KeyType"]: k["AttributeName"]
            for k in t.get("KeySchema", [])
        }

        return {
            "status": t.get("TableStatus"),
            "table_name": t.get("TableName"),
            "partition_key": key_schema.get("HASH"),
            "sort_key": key_schema.get("RANGE"),
            "billing_mode": t.get("BillingModeSummary", {}).get("BillingMode") or "PROVISIONED",
            "provisioned_throughput": {
                "read_capacity_units": t.get("ProvisionedThroughput", {}).get("ReadCapacityUnits"),
                "write_capacity_units": t.get("ProvisionedThroughput", {}).get("WriteCapacityUnits")
            } if t.get("ProvisionedThroughput") else None,
            "streams": {
                "enabled": t.get("StreamSpecification", {}).get("StreamEnabled", False),
                "view_type": t.get("StreamSpecification", {}).get("StreamViewType"),
                "stream_arn": t.get("LatestStreamArn"),
            },
            "ttl": {
                "status": ttl.get("TimeToLiveStatus") if ttl else None,
                "attribute_name": ttl.get("AttributeName") if ttl else None,
            },
            "pitr": {
                "status": pitr.get("PointInTimeRecoveryDescription", {})
                .get("PointInTimeRecoveryStatus") if pitr else None
            },
            "global_secondary_indexes": [
                {
                    "name": gsi.get("IndexName"),
                    "key_schema": {k["KeyType"]: k["AttributeName"] for k in gsi.get("KeySchema", [])}
                }
                for gsi in t.get("GlobalSecondaryIndexes", [])
            ],
            "local_secondary_indexes": [
                {
                    "name": lsi.get("IndexName"),
                    "key_schema": {k["KeyType"]: k["AttributeName"] for k in lsi.get("KeySchema", [])}
                }
                for lsi in t.get("LocalSecondaryIndexes", [])
            ],
            "replicas": [
                {
                    "region": r.get("RegionName"),
                }
                for r in t.get("Replicas", [])
            ],
            "tags": tags,
        }

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        return [
            {
                "Id": "read_throttle",
                "Label": "ReadThrottleEvents",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/DynamoDB",
                        "MetricName": "ReadThrottleEvents",
                        "Dimensions": [{"Name": "TableName", "Value": resource.name}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "write_throttle",
                "Label": "WriteThrottleEvents",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/DynamoDB",
                        "MetricName": "WriteThrottleEvents",
                        "Dimensions": [{"Name": "TableName", "Value": resource.name}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "successful_request_latency",
                "Label": "SuccessfulRequestLatency",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/DynamoDB",
                        "MetricName": "SuccessfulRequestLatency",
                        "Dimensions": [{"Name": "TableName", "Value": resource.name}],
                    },
                    "Period": 300,
                    "Stat": "p95",
                },
            },
            {
                "Id": "consumed_read_capacity",
                "Label": "ConsumedReadCapacityUnits",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/DynamoDB",
                        "MetricName": "ConsumedReadCapacityUnits",
                        "Dimensions": [{"Name": "TableName", "Value": resource.name}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "consumed_write_capacity",
                "Label": "ConsumedWriteCapacityUnits",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/DynamoDB",
                        "MetricName": "ConsumedWriteCapacityUnits",
                        "Dimensions": [{"Name": "TableName", "Value": resource.name}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
        ]
