"""
Colector para ECS: clusters, servicios y tareas Fargate.
"""
from typing import Dict, List, Optional
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("ecs", "cluster"))
class ECSClusterCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ecs = self._client("ecs")

        resp = ecs.describe_clusters(
            clusters=[resource.id],
            include=["TAGS"],
        )
        clusters = resp.get("clusters", [])
        if not clusters:
            raise ValueError(f"Cluster ECS {resource.id} no encontrado")
        c = clusters[0]

        # Servicios del cluster
        services = self._safe_call("list_services", lambda: self._collect_services(ecs, resource.id)) or []

        return {
            "status": c.get("status"),
            "active_services_count": c.get("activeServicesCount"),
            "running_tasks_count": c.get("runningTasksCount"),
            "capacity_providers": c.get("capacityProviders", []),
            "services": services,
            "tags": self._tags_to_dict(c.get("tags")),
        }

    def _collect_services(self, ecs, cluster: str) -> List[Dict]:
        service_arns = []
        for page in self._pages(ecs, "list_services", cluster=cluster):
            service_arns.extend(page.get("serviceArns", []))

        if not service_arns:
            return []

        services = []
        # describe_services acepta hasta 10 ARNs por llamada
        for chunk in self._chunks(service_arns, 10):
            resp = ecs.describe_services(
                cluster=cluster,
                services=chunk,
                include=["TAGS"],
            )
            for s in resp.get("services", []):
                services.append({
                    "service_name": s.get("serviceName"),
                    "status": s.get("status"),
                    "desired_count": s.get("desiredCount"),
                    "running_count": s.get("runningCount"),
                    "launch_type": s.get("launchType"),
                    "task_definition": s.get("taskDefinition"),
                    "network_configuration": s.get("networkConfiguration"),
                    "load_balancers": s.get("loadBalancers", []),
                    "tags": self._tags_to_dict(s.get("tags")),
                })
        return services


class ECSServiceCollector:
    """Solo métricas. El clúster ya inspecciona sus servicios."""

    @staticmethod
    def metrics_queries(resource: Resource) -> List[Dict]:
        # El ARN largo contiene service/<cluster>/<servicio>.
        path = (resource.arn or resource.id).rsplit(":", 1)[-1].split("/")
        if len(path) != 3 or path[0] != "service" or not all(path[1:]):
            return []
        _, cluster, service = path
        dimensions = [
            {"Name": "ClusterName", "Value": cluster},
            {"Name": "ServiceName", "Value": service},
        ]

        return [
            {
                "Id": query_id,
                "Label": metric,
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/ECS",
                        "MetricName": metric,
                        "Dimensions": dimensions,
                    },
                    "Period": 300,
                    "Stat": "Average",
                },
            }
            for query_id, metric in (("cpu_util", "CPUUtilization"), ("mem_util", "MemoryUtilization"))
        ]


@register(("ecs", "task"))
class ECSTaskCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ecs = self._client("ecs")

        # El ARN de la tarea es también el resource_id en este proyecto
        task_arn = resource.id

        # Obtenemos el cluster a partir del ARN de la tarea
        cluster_arn = None
        arn_parts = (resource.arn or task_arn).split(":", 5)
        if len(arn_parts) == 6 and arn_parts[2] == "ecs":
            task_path = arn_parts[5].split("/")
            if len(task_path) == 3 and task_path[0] == "task" and task_path[1]:
                cluster_arn = ":".join([*arn_parts[:5], f"cluster/{task_path[1]}"])

        describe_kwargs = {"tasks": [task_arn]}
        if cluster_arn:
            describe_kwargs["cluster"] = cluster_arn

        resp = ecs.describe_tasks(**describe_kwargs)
        tasks = resp.get("tasks", [])
        if not tasks:
            raise ValueError(f"Tarea ECS {task_arn} no encontrada")
        t = tasks[0]

        # Definición de tarea
        task_def = self._safe_call("describe_task_definition",
                                   lambda: self._collect_task_def(ecs, t.get("taskDefinitionArn")))

        return {
            "last_status": t.get("lastStatus"),
            "health_status": t.get("healthStatus"),
            "launch_type": t.get("launchType"),
            "availability_zone": t.get("availabilityZone"),
            "containers": [
                {
                    "name": c.get("name"),
                    "image": c.get("image"),
                    "last_status": c.get("lastStatus"),
                    "health_status": c.get("healthStatus"),
                }
                for c in t.get("containers", [])
            ],
            "task_definition": task_def,
            "tags": self._tags_to_dict(t.get("tags")),
        }

    @staticmethod
    def _collect_task_def(ecs, task_def_arn: Optional[str]) -> Optional[Dict]:
        if not task_def_arn:
            return None
        resp = ecs.describe_task_definition(taskDefinition=task_def_arn)
        td = resp.get("taskDefinition", {})
        return {
            "family": td.get("family"),
            "network_mode": td.get("networkMode"),
            "requires_compatibilities": td.get("requiresCompatibilities", []),
            "task_role_arn": td.get("taskRoleArn"),
            "execution_role_arn": td.get("executionRoleArn"),
            "container_definitions": [
                {
                    "name": c.get("name"),
                    "image": c.get("image"),
                    "essential": c.get("essential")
                }
                for c in td.get("containerDefinitions", [])
            ],
        }
