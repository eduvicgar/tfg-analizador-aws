"""
Colector para Auto Scaling Groups.
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("autoscaling", "autoscaling_group"))
class AutoScalingGroupCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        asg_client = self._client("autoscaling")

        resp = asg_client.describe_auto_scaling_groups(
            AutoScalingGroupNames=[resource.id]
        )
        groups = resp.get("AutoScalingGroups", [])
        if not groups:
            raise ValueError(f"ASG {resource.id} no encontrado")
        asg = groups[0]

        # Estado de las instancias actuales
        instances = [
            {
                "instance_id": i["InstanceId"],
                "health_status": i.get("HealthStatus"),
                "lifecycle_state": i.get("LifecycleState")
            }
            for i in asg.get("Instances", [])
        ]

        # Políticas de escalado
        policies = self._safe_call("describe_policies", lambda: self._collect_policies(asg_client, resource.id)) or []

        return {
            "status": asg.get("Status"),
            "desired_capacity": asg.get("DesiredCapacity"),
            "min_size": asg.get("MinSize"),
            "max_size": asg.get("MaxSize"),
            "health_check_type": asg.get("HealthCheckType"),
            "availability_zones": asg.get("AvailabilityZones", []),
            "instances": instances,
            "scaling_policies": policies,
            "tags": self._tags_to_dict(asg.get("Tags", []))
        }

    def _collect_policies(self, asg_client, asg_name: str) -> List[Dict]:
        policies = []
        for page in self._pages(asg_client, "describe_policies", AutoScalingGroupName=asg_name):
            for p in page["ScalingPolicies"]:
                policies.append({
                    "policy_name": p.get("PolicyName"),
                    "policy_type": p.get("PolicyType")
                })
        return policies

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        return [
            {
                "Id": "group_desired",
                "Label": "GroupDesiredCapacity",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/AutoScaling",
                        "MetricName": "GroupDesiredCapacity",
                        "Dimensions": [{"Name": "AutoScalingGroupName", "Value": resource.id}],
                    },
                    "Period": 300,
                    "Stat": "Average",
                },
            },
            {
                "Id": "group_in_service",
                "Label": "GroupInServiceInstances",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/AutoScaling",
                        "MetricName": "GroupInServiceInstances",
                        "Dimensions": [{"Name": "AutoScalingGroupName", "Value": resource.id}],
                    },
                    "Period": 300,
                    "Stat": "Average",
                },
            },
        ]
