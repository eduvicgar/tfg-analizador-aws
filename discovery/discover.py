import time
import json
import sys
from botocore.exceptions import ClientError
from normalize_boto3 import call, get_mapper


def discover(config_path, regions=None, session=None):
    with open(config_path) as f:
        config = json.load(f)

    regions = regions or [None]

    for name, cfg in config.items():
        client = cfg["boto3_client"]
        operation = cfg["discovery_operation"]
        params = cfg.get("params", {})

        if get_mapper(client, operation) is None:
            print(f"[aviso] {name}: sin mapper para {client}.{operation}, se devuelve la respuesta raw",
                  file=sys.stderr)

        # Servicios globales (p. ej. S3 list_buckets): una sola llamada para no duplicar
        targets = regions[:1] if cfg.get("global") else regions

        for region in targets:
            try:
                yield from call(client, operation, region=region, session=session, **params)
            except ClientError as e:
                print(f"[error] {name} ({region}): {e}", file=sys.stderr)


if __name__ == "__main__":
    start = time.perf_counter()

    # uso: python discover.py list_v2.json us-east-1 us-west-2
    path = sys.argv[1]
    regions = sys.argv[2:] or None
    with open("discovery_results.json", "w", encoding="utf-8") as output_file:
        json.dump(list(discover(path, regions)), output_file, indent=2)

    elapsed = time.perf_counter() - start
    print(f"done ({elapsed:.2f} seconds)")
