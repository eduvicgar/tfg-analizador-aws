"""
Colector para Elastic Load Balancers
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("elbv2", "load_balancer"))
class ELBv2Collector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        elbv2 = self._client("elbv2")

        resp = elbv2.describe_load_balancers(Names=[resource.id])
        lbs = resp.get("LoadBalancers", [])
        if not lbs:
            raise ValueError(f"Load balancer {resource.id} no encontrado")
        lb = lbs[0]
        lb_arn = lb["LoadBalancerArn"]

        # Listeners
        listeners = self._safe_call("describe_listeners", lambda: self._collect_listeners(elbv2, lb_arn)) or []

        # Target groups y salud de targets
        target_groups = self._safe_call("describe_target_groups",
                                        lambda: self._collect_target_groups(elbv2, lb_arn)) or []

        # Tags
        tags = self._safe_call("describe_tags", lambda: self._tags_to_dict(
            elbv2.describe_tags(ResourceArns=[lb_arn])
            .get("TagDescriptions", [{}])[0]
            .get("Tags", [])
        )) or {}

        return {
            "state": lb.get("State", {}).get("Code"),
            "type": lb.get("Type"),
            "scheme": lb.get("Scheme"),
            "vpc_id": lb.get("VpcId"),
            "dns_name": lb.get("DNSName"),
            "availability_zones": [
                {
                    "zone_name": az.get("ZoneName"),
                    "subnet_id": az.get("SubnetId"),
                }
                for az in lb.get("AvailabilityZones", [])
            ],
            "security_groups": lb.get("SecurityGroups", []),
            "listeners": listeners,
            "target_groups": target_groups,
            "tags": tags,
        }

    def _collect_listeners(self, elbv2, lb_arn: str) -> List[Dict]:
        listeners = []
        for page in self._pages(elbv2, "describe_listeners", LoadBalancerArn=lb_arn):
            for listener in page["Listeners"]:
                listeners.append({
                    "port": listener.get("Port"),
                    "protocol": listener.get("Protocol"),
                    "default_actions": [
                        {
                            "type": a.get("Type"),
                            "target_group_arn": a.get("TargetGroupArn"),
                        }
                        for a in listener.get("DefaultActions", [])
                    ],
                })
        return listeners

    def _collect_target_groups(self, elbv2, lb_arn: str) -> List[Dict]:
        tgs = []
        for page in self._pages(elbv2, "describe_target_groups", LoadBalancerArn=lb_arn):
            for tg in page["TargetGroups"]:
                tg_arn = tg["TargetGroupArn"]
                health = self._safe_call(f"describe_target_health:{tg['TargetGroupName']}",
                                         lambda tg_arn=tg_arn: elbv2.describe_target_health(
                                             TargetGroupArn=tg_arn
                                         )["TargetHealthDescriptions"]) or []

                targets = [
                    {
                        "id": t["Target"]["Id"],
                        "health": t.get("TargetHealth", {}).get("State")
                    }
                    for t in health
                ]

                tgs.append({
                    "target_group_name": tg.get("TargetGroupName"),
                    "target_group_arn": tg_arn,
                    "protocol": tg.get("Protocol"),
                    "port": tg.get("Port"),
                    "target_type": tg.get("TargetType"),
                    "targets": targets
                })
        return tgs

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        arn = resource.arn
        if not arn:
            return []
        # La dimensión de CloudWatch usa la parte del ARN tras "loadbalancer/"
        lb_dim = arn.split("loadbalancer/", 1)[-1] if "loadbalancer/" in arn else arn

        # El namespace varía según el tipo de load balancer
        if "/app/" in arn:
            namespace = "AWS/ApplicationELB"
        elif "/net/" in arn:
            namespace = "AWS/NetworkELB"
        elif "/gwy/" in arn:
            namespace = "AWS/GatewayELB"
        else:
            return []

        return [
            {
                "Id": "request_count",
                "Label": "RequestCount",
                "MetricStat": {
                    "Metric": {
                        "Namespace": namespace,
                        "MetricName": "RequestCount",
                        "Dimensions": [{"Name": "LoadBalancer", "Value": lb_dim}],
                    },
                    "Period": 3600,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "healthy_hosts",
                "Label": "HealthyHostCount",
                "MetricStat": {
                    "Metric": {
                        "Namespace": namespace,
                        "MetricName": "HealthyHostCount",
                        "Dimensions": [{"Name": "LoadBalancer", "Value": lb_dim}],
                    },
                    "Period": 3600,
                    "Stat": "Average",
                },
            },
        ]
