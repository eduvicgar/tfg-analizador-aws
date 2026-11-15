"""
Colector para API Gateway REST.
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("apigateway", "restapi"))
class APIGatewayRestCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        apigw = self._client("apigateway")
        api_id = resource.id
        api = apigw.get_rest_api(restApiId=api_id)

        # Stages y sus deployments
        stages = self._safe_call("get_stages", lambda: self._collect_stages(apigw, api_id)) or []

        # Recursos y métodos (resumen)
        resources_summary = self._safe_call("get_resources", lambda: self._collect_resources(apigw, api_id)) or []

        return {
            "name": api.get("name"),
            "endpoint_type": api.get("endpointConfiguration", {}).get("types", []),
            "disable_execute_api_endpoint": api.get("disableExecuteApiEndpoint", False),
            "stages": stages,
            "resources": resources_summary,
            "tags": api.get("tags", {}),
        }

    @staticmethod
    def _collect_stages(apigw, api_id: str) -> List[Dict]:
        resp = apigw.get_stages(restApiId=api_id)
        stages = []
        for s in resp.get("item", []):
            stages.append({
                "stage_name": s.get("stageName"),
                "deployment_id": s.get("deploymentId"),
                "tags": s.get("tags", {}),
            })
        return stages

    def _collect_resources(self, apigw, api_id: str) -> List[Dict]:
        items = []
        for page in self._pages(apigw, "get_resources",
                                restApiId=api_id, embed=["methods"]):
            for r in page.get("items", []):
                methods = list((r.get("resourceMethods") or {}).keys())
                integrations = {}
                for method, m_data in (r.get("resourceMethods") or {}).items():
                    uri = (m_data.get("methodIntegration") or {}).get("uri")
                    if uri:
                        integrations[method] = uri
                items.append({
                    "path": r.get("path"),
                    "methods": methods,
                    "integrations": integrations,
                })
        return items
