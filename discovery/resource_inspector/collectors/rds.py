"""
Colector para RDS: instancias de base de datos y clusters Aurora.
"""
from typing import Dict, List, Optional
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


def _security_group_ids(vpc_security_groups: Optional[List[Dict]]) -> List[str]:
    """Extrae los IDs de SG de VpcSecurityGroups (RDS los devuelve con estado)."""
    return [
        g["VpcSecurityGroupId"]
        for g in (vpc_security_groups or [])
        if g.get("VpcSecurityGroupId")
    ]


def _subnet_group_info(group: Optional[Dict]) -> Optional[Dict]:
    """Resume un DBSubnetGroup a nombre, VPC y subredes."""
    if not group:
        return None
    return {
        "name": group.get("DBSubnetGroupName"),
        "vpc_id": group.get("VpcId"),
        "subnet_ids": [
            s["SubnetIdentifier"]
            for s in group.get("Subnets", [])
            if s.get("SubnetIdentifier")
        ],
    }


@register(("rds", "db-instance"))
class RDSInstanceCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        rds = self._client("rds")

        resp = rds.describe_db_instances(DBInstanceIdentifier=resource.id)
        instances = resp.get("DBInstances", [])
        if not instances:
            raise ValueError(f"Instancia RDS {resource.id} no encontrada")
        db = instances[0]

        tags = self._safe_call("list_tags_for_resource", lambda: self._tags_to_dict(
            rds.list_tags_for_resource(ResourceName=db["DBInstanceArn"])
            .get("TagList", [])
        )) or {}

        return {
            "status": db.get("DBInstanceStatus"),
            "engine": db.get("Engine"),
            "engine_version": db.get("EngineVersion"),
            "instance_class": db.get("DBInstanceClass"),
            "multi_az": db.get("MultiAZ"),
            "availability_zone": db.get("AvailabilityZone"),
            "secondary_az": db.get("SecondaryAvailabilityZone"),
            "publicly_accessible": db.get("PubliclyAccessible"),
            "deletion_protection": db.get("DeletionProtection"),
            "vpc_security_groups": _security_group_ids(db.get("VpcSecurityGroups")),
            "db_subnet_group": _subnet_group_info(db.get("DBSubnetGroup")),
            "endpoint": {
                "address": db.get("Endpoint", {}).get("Address"),
                "port": db.get("Endpoint", {}).get("Port"),
            } if db.get("Endpoint") else None,
            "storage": {
                "type": db.get("StorageType"),
                "allocated_gib": db.get("AllocatedStorage"),
                "encrypted": db.get("StorageEncrypted"),
            },
            "backup": {
                "retention_days": db.get("BackupRetentionPeriod"),
            },
            "monitoring": {
                "performance_insights": db.get("PerformanceInsightsEnabled")
            },
            "tags": tags,
        }

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        db_id = resource.id
        return [
            {
                "Id": "cpu",
                "Label": "CPUUtilization",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/RDS",
                        "MetricName": "CPUUtilization",
                        "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": db_id}],
                    },
                    "Period": 300,
                    "Stat": "Average",
                },
            },
            {
                "Id": "free_storage",
                "Label": "FreeStorageSpace",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/RDS",
                        "MetricName": "FreeStorageSpace",
                        "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": db_id}],
                    },
                    "Period": 300,
                    "Stat": "Average",
                },
            },
            {
                "Id": "connections",
                "Label": "DatabaseConnections",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/RDS",
                        "MetricName": "DatabaseConnections",
                        "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": db_id}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "read_latency",
                "Label": "ReadLatency",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/RDS",
                        "MetricName": "ReadLatency",
                        "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": db_id}],
                    },
                    "Period": 300,
                    "Stat": "p95",
                },
            },
            {
                "Id": "write_latency",
                "Label": "WriteLatency",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/RDS",
                        "MetricName": "WriteLatency",
                        "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": db_id}],
                    },
                    "Period": 300,
                    "Stat": "p95",
                },
            },
        ]


@register(("rds", "aurora"))
class AuroraClusterCollector(BaseCollector):
    """
    Colector para clusters Aurora.
    """
    def collect(self, resource: Resource) -> Dict:
        rds = self._client("rds")

        # describe_db_clusters acepta el ARN directamente
        cluster_identifier = resource.arn or resource.id
        resp = rds.describe_db_clusters(DBClusterIdentifier=cluster_identifier)
        clusters = resp.get("DBClusters", [])
        if not clusters:
            raise ValueError(f"Cluster Aurora {resource.id} no encontrado")
        c = clusters[0]

        tags = self._safe_call("list_tags_for_resource", lambda: self._tags_to_dict(
            rds.list_tags_for_resource(ResourceName=c["DBClusterArn"])
            .get("TagList", [])
        )) or {}

        # En el cluster, DBSubnetGroup es solo el nombre: hay que resolver las subredes
        subnet_group = None
        subnet_group_name = c.get("DBSubnetGroup")
        if subnet_group_name:
            subnet_group = self._safe_call("describe_db_subnet_groups",
                                           lambda: self._describe_subnet_group(rds, subnet_group_name)) or {"name": subnet_group_name, "vpc_id": None, "subnet_ids": []}

        return {
            "status": c.get("Status"),
            "engine": c.get("Engine"),
            "engine_version": c.get("EngineVersion"),
            "multi_az": c.get("MultiAZ"),
            "availability_zones": c.get("AvailabilityZones", []),
            "reader_endpoint": c.get("ReaderEndpoint"),
            "endpoint": c.get("Endpoint"),
            "deletion_protection": c.get("DeletionProtection"),
            "vpc_security_groups": _security_group_ids(c.get("VpcSecurityGroups")),
            "db_subnet_group": subnet_group,
            "storage": {
                "encrypted": c.get("StorageEncrypted"),
                "storage_type": c.get("StorageType")
            },
            "backup": {
                "retention_days": c.get("BackupRetentionPeriod")
            },
            "members": [
                {
                    "instance_identifier": m.get("DBInstanceIdentifier"),
                    "is_writer": m.get("IsClusterWriter"),
                    "promotion_tier": m.get("PromotionTier"),
                }
                for m in c.get("DBClusterMembers", [])
            ],
            "tags": tags,
        }

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        return [
            {
                "Id": query_id,
                "Label": metric_name,
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/RDS",
                        "MetricName": metric_name,
                        "Dimensions": [{"Name": "DBClusterIdentifier", "Value": resource.name}],
                    },
                    "Period": 300,
                    "Stat": stat,
                },
            }
            for query_id, metric_name, stat in (
                ("volume_bytes_used", "VolumeBytesUsed", "Average"),
                ("volume_read_iops", "VolumeReadIOPs", "Sum"),
                ("volume_write_iops", "VolumeWriteIOPs", "Sum"),
            )
        ]

    @staticmethod
    def _describe_subnet_group(rds, name: str) -> Optional[Dict]:
        resp = rds.describe_db_subnet_groups(DBSubnetGroupName=name)
        groups = resp.get("DBSubnetGroups", [])
        return _subnet_group_info(groups[0]) if groups else None
