"""
Colector para repositorios de Elastic Container Registry (ECR).
"""
from typing import Dict
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("ecr", "repository"))
class ECRRepositoryCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ecr = self._client("ecr")

        resp = ecr.describe_repositories(repositoryNames=[resource.name])
        repos = resp.get("repositories", [])
        if not repos:
            raise ValueError(f"Repositorio ECR {resource.name} no encontrado")
        repo = repos[0]

        # Política de ciclo de vida
        lifecycle_policy = self._safe_call("get_lifecycle_policy",
                                           lambda: ecr.get_lifecycle_policy(repositoryName=resource.name)
                                           .get("lifecyclePolicyText"))

        # Tags
        tags = self._safe_call("list_tags_for_resource", lambda: self._tags_to_dict(
            ecr.list_tags_for_resource(resourceArn=repo["repositoryArn"])
            .get("tags", [])
        )) or {}

        return {
            "repository_name": repo.get("repositoryName"),
            "repository_uri": repo.get("repositoryUri"),
            "has_lifecycle_policy": bool(lifecycle_policy),
            "tags": tags,
        }
