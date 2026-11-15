import json
import time
from pathlib import Path
from .resources_extraction import discover
from .resource_inspector import inspect as inspect_resources
from .diagram_builder.diagram_builder import main as build_diagram


DISCOVERY_DIR = Path(__file__).resolve().parent
LISTA_SERVICIOS = str(DISCOVERY_DIR / "list.json")
REGIONES = ["us-east-1"]
JSON_NORMALIZADO = str(DISCOVERY_DIR / "discovery_results.json")
JSON_INSPECCION = str(DISCOVERY_DIR / "inspection_results.json")
NOMBRE_DIAGRAMA = str(DISCOVERY_DIR / "infraestructura")


def descubrimiento(collect_metrics: bool = True,
                   metrics_lookback_hours: int = 1) -> None:
    # Etapa 1: descubrimiento de recursos
    start_resources = time.perf_counter()
    print("Recopilando recursos desplegados...")
    with open(JSON_NORMALIZADO, "w", encoding="utf-8") as output_file:
        json.dump(list(discover(LISTA_SERVICIOS, REGIONES)), output_file, indent=2)
    elapsed_resources = time.perf_counter() - start_resources

    # Etapa 2: inspección de estado y configuración
    start_inspection = time.perf_counter()
    print("\nInspeccionando estado y configuración de los recursos...")
    inspect_resources(
        discovery_path=JSON_NORMALIZADO,
        output_path=JSON_INSPECCION,
        regions=REGIONES,
        collect_metrics=collect_metrics,  # Métricas de CloudWatch durante la inspección
        metrics_lookback_hours=metrics_lookback_hours,  # Ventana temporal para métricas
    )
    elapsed_inspection = time.perf_counter() - start_inspection

    # Etapa 3: construcción del diagrama
    start_diagram = time.perf_counter()
    print("\nConstruyendo diagrama...")

    build_diagram(JSON_NORMALIZADO, NOMBRE_DIAGRAMA)
    elapsed_diagram = time.perf_counter() - start_diagram

    print("\nDONE")
    print(f"  Descubrimiento:  {elapsed_resources:.2f}s")
    print(f"  Inspección:      {elapsed_inspection:.2f}s")
    print(f"  Diagrama:        {elapsed_diagram:.2f}s")
    print(f"  Total:           {elapsed_resources + elapsed_inspection + elapsed_diagram:.2f}s")


if __name__ == '__main__':
    descubrimiento()
