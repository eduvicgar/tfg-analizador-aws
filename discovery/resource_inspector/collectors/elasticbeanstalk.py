"""
Colector para entornos de Elastic Beanstalk.
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("elasticbeanstalk", "environment"))
class ElasticBeanstalkEnvironmentCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        eb = self._client("elasticbeanstalk")

        resp = eb.describe_environments(EnvironmentIds=[resource.id])
        envs = resp.get("Environments", [])
        if not envs:
            raise ValueError(f"Entorno Elastic Beanstalk {resource.id} no encontrado")
        env = envs[0]

        # Salud detallada de las instancias
        instance_health = self._safe_call("describe_instances_health",
                                          lambda: self._collect_instance_health(eb, env["EnvironmentName"])) or []

        # Tags
        tags = self._safe_call("list_tags_for_resource", lambda: self._tags_to_dict(
            eb.list_tags_for_resource(ResourceArn=env["EnvironmentArn"])
            .get("ResourceTags", [])
        )) or {}

        return {
            "status": env.get("Status"),
            "health": env.get("Health"),
            "environment_name": env.get("EnvironmentName"),
            "application_name": env.get("ApplicationName"),
            "solution_stack_name": env.get("SolutionStackName"),
            "tier": {
                "name": env.get("Tier", {}).get("Name"),
                "type": env.get("Tier", {}).get("Type"),
            } if env.get("Tier") else None,
            "endpoint_url": env.get("EndpointURL"),
            "instance_health": instance_health,
            "tags": tags,
        }

    @staticmethod
    def _collect_instance_health(eb, env_name: str) -> List[Dict]:
        instances = []
        resp = eb.describe_instances_health(
            EnvironmentName=env_name,
            AttributeNames=["All"],
        )
        for i in resp.get("InstanceHealthList", []):
            instances.append({
                "instance_id": i.get("InstanceId"),
                "health_status": i.get("HealthStatus")
            })
        return instances
