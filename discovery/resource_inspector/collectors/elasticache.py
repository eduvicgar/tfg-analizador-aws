"""
Colector para clusters de ElastiCache (Redis / Memcached).

ElastiCache tiene dos modelos:
- Clusters standalone (CacheClusters): Memcached o Redis sin replicación
- Replication Groups (ReplicationGroups): Redis con réplicas

resources_extraction descubre ambos como ("elasticache", "cache_cluster") con el
CacheClusterId como resource_id. Si el cluster pertenece a un replication
group, se enriquece con esa información.
"""
from typing import Dict, List, Optional
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("elasticache", "cache_cluster"))
class ElastiCacheClusterCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ec = self._client("elasticache")

        resp = ec.describe_cache_clusters(
            CacheClusterId=resource.id,
            ShowCacheNodeInfo=True,
        )
        clusters = resp.get("CacheClusters", [])
        if not clusters:
            raise ValueError(f"Cluster ElastiCache {resource.id} no encontrado")
        c = clusters[0]

        replication_group = None
        rg_id = c.get("ReplicationGroupId")
        if rg_id:
            replication_group = self._safe_call("describe_replication_groups",
                                                lambda: self._collect_replication_group(ec, rg_id))

        # Subnet group: el cluster solo trae el nombre, hay que resolver las subredes
        subnet_group = None
        subnet_group_name = c.get("CacheSubnetGroupName")
        if subnet_group_name:
            subnet_group = self._safe_call("describe_cache_subnet_groups",
                                           lambda: self._describe_subnet_group(ec, subnet_group_name)) or {"name": subnet_group_name, "vpc_id": None, "subnet_ids": []}

        tags = self._safe_call("list_tags_for_resource", lambda: self._tags_to_dict(
            ec.list_tags_for_resource(ResourceName=c.get("ARN", resource.arn or ""))
            .get("TagList", [])
        )) or {}

        nodes = [{"cache_node_id": n.get("CacheNodeId")} for n in c.get("CacheNodes", [])]

        return {
            "status": c.get("CacheClusterStatus"),
            "engine": c.get("Engine"),
            "engine_version": c.get("EngineVersion"),
            "cache_node_type": c.get("CacheNodeType"),
            "num_cache_nodes": c.get("NumCacheNodes"),
            "replication_group_id": rg_id,
            "replication_group": replication_group,
            "security_groups": [
                sg["SecurityGroupId"]
                for sg in c.get("SecurityGroups", [])
                if sg.get("SecurityGroupId")
            ],
            "cache_subnet_group": subnet_group,
            "at_rest_encryption": c.get("AtRestEncryptionEnabled", False),
            "transit_encryption": c.get("TransitEncryptionEnabled", False),
            "nodes": nodes,
            "tags": tags,
        }

    @staticmethod
    def _describe_subnet_group(ec, name: str) -> Optional[Dict]:
        resp = ec.describe_cache_subnet_groups(CacheSubnetGroupName=name)
        groups = resp.get("CacheSubnetGroups", [])
        if not groups:
            return None
        g = groups[0]
        return {
            "name": g.get("CacheSubnetGroupName"),
            "vpc_id": g.get("VpcId"),
            "subnet_ids": [
                s["SubnetIdentifier"]
                for s in g.get("Subnets", [])
                if s.get("SubnetIdentifier")
            ],
        }

    @staticmethod
    def _collect_replication_group(ec, rg_id: str) -> Dict:
        resp = ec.describe_replication_groups(ReplicationGroupId=rg_id)
        groups = resp.get("ReplicationGroups", [])
        if not groups:
            return {}
        rg = groups[0]
        return {
            "status": rg.get("Status"),
            "description": rg.get("Description"),
            "multi_az": rg.get("MultiAZ"),
            "automatic_failover": rg.get("AutomaticFailover"),
            "num_node_groups": rg.get("NodeGroups") and len(rg["NodeGroups"]),
            "cluster_mode": rg.get("ClusterEnabled", False),
            "member_clusters": rg.get("MemberClusters", []),
            "primary_endpoint": {
                "address": rg.get("NodeGroups", [{}])[0].get("PrimaryEndpoint", {}).get("Address"),
                "port": rg.get("NodeGroups", [{}])[0].get("PrimaryEndpoint", {}).get("Port"),
            } if rg.get("NodeGroups") else None,
        }

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        cluster_id = resource.id
        return [
            {
                "Id": "cpu",
                "Label": "CPUUtilization",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/ElastiCache",
                        "MetricName": "CPUUtilization",
                        "Dimensions": [{"Name": "CacheClusterId", "Value": cluster_id}],
                    },
                    "Period": 3600,
                    "Stat": "Average",
                },
            },
            {
                "Id": "cache_hits",
                "Label": "CacheHits",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/ElastiCache",
                        "MetricName": "CacheHits",
                        "Dimensions": [{"Name": "CacheClusterId", "Value": cluster_id}],
                    },
                    "Period": 3600,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "cache_misses",
                "Label": "CacheMisses",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/ElastiCache",
                        "MetricName": "CacheMisses",
                        "Dimensions": [{"Name": "CacheClusterId", "Value": cluster_id}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "curr_connections",
                "Label": "CurrConnections",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/ElastiCache",
                        "MetricName": "CurrConnections",
                        "Dimensions": [{"Name": "CacheClusterId", "Value": cluster_id}],
                    },
                    "Period": 300,
                    "Stat": "Average",
                },
            },
        ]