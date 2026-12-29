import time
import json
import sys
from collections import defaultdict
from typing import Iterator, Optional, List, Any
from botocore.exceptions import ClientError
from .normalize_boto3 import call, get_mapper, rel, resolve_env_relations


def _discover_raw(config_path: str,
                  regions: List[str],
                  session: Optional[Any] = None) -> Iterator[dict]:
    with open(config_path) as f:
        config = json.load(f)

    for name, cfg in config.items():
        client = cfg["boto3_client"]
        operation = cfg["discovery_operation"]
        params = cfg.get("params", {})

        if get_mapper(client, operation) is None:
            print(f"[aviso] {name}: sin mapper para {client}.{operation}, se devuelve la respuesta raw",
                  file=sys.stderr)

        # Servicios globales: una sola llamada para no duplicar
        targets = regions[:1] if cfg.get("global") else regions

        for region in targets:
            try:
                yield from call(client, operation, region=region, session=session, **params)
            except ClientError as e:
                print(f"[error] {name} ({region}): {e}", file=sys.stderr)


def discover(config_path: str, regions: List[str], session: Optional[Any] = None) -> Iterator[dict]:
    resources = list(_discover_raw(config_path, regions, session))
    _link_ecs_services(resources)
    resolve_env_relations(resources)   # se ejecuta una vez, con todo ya descubierto
    yield from resources


def _link_ecs_services(resources: List[dict]) -> None:
    clusters = {
        r["resource_id"]: r
        for r in resources
        if (r["service"], r["resource_type"]) == ("ecs", "cluster")
    }
    services_by_group = defaultdict(set)
    tasks = {r["resource_id"] for r in resources if (r["service"], r["resource_type"]) == ("ecs", "task")}

    for service in resources:
        if (service["service"], service["resource_type"]) != ("ecs", "service"):
            continue
        cluster_arn = service.pop("_cluster_arn", None)
        if cluster_arn in clusters:
            clusters[cluster_arn]["relations"].append(
                rel("service", service["resource_id"])
            )
        service["relations"] = [
            edge for edge in service["relations"]
            if edge["type"] != "task" or edge["resource_id"] in tasks
        ]
        for arn in service.pop("_target_group_arns", []):
            services_by_group[arn].add(service["resource_id"])

    for resource in resources:
        groups = resource.pop("_target_group_arns", [])
        services = {service for arn in groups for service in services_by_group[arn]}
        resource["relations"].extend(rel("service", service) for service in sorted(services))


if __name__ == "__main__":
    start = time.perf_counter()

    # uso: python3 discover.py list.json us-east-1
    path = sys.argv[1]
    regions = sys.argv[2:]
    with open("discovery_results.json", "w", encoding="utf-8") as output_file:
        json.dump(list(discover(path, regions)), output_file, indent=2)

    elapsed = time.perf_counter() - start
    print(f"done ({elapsed:.2f} seconds)")
