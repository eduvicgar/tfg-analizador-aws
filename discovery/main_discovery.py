import json
import time
from pathlib import Path
from .account_context import AccountContext, resolve_account
from .resources_extraction import discover
from .resource_inspector import inspect as inspect_resources


DISCOVERY_DIR = Path(__file__).resolve().parent
LISTA_SERVICIOS = str(DISCOVERY_DIR / "list.json")
REGIONES = ["us-east-1"]


def descubrimiento(context: AccountContext | None = None) -> None:
    from .diagram_builder.diagram_builder import main as build_diagram
    if context is None:
        context = resolve_account()

    # Etapa 1: descubrimiento de recursos
    start_resources = time.perf_counter()
    print("Recopilando recursos desplegados...")
    inventory = list(discover(LISTA_SERVICIOS, REGIONES, session=context.session))
    with context.inventory.open("w", encoding="utf-8") as output_file:
        json.dump(inventory, output_file, indent=2)
    elapsed_resources = time.perf_counter() - start_resources

    # Etapa 2: inspección de estado y configuración
    start_inspection = time.perf_counter()
    print("\nInspeccionando estado y configuración de los recursos...")
    inspect_resources(
        discovery_path=str(context.inventory),
        output_path=str(context.inspection),
        regions=REGIONES,
        session=context.session,
    )
    elapsed_inspection = time.perf_counter() - start_inspection

    # Etapa 3: construcción del diagrama
    start_diagram = time.perf_counter()
    print("\nConstruyendo diagrama...")

    build_diagram(str(context.inventory), str(context.diagram.with_suffix("")))
    elapsed_diagram = time.perf_counter() - start_diagram

    print("\nDONE")
    print(f"  Descubrimiento:  {elapsed_resources:.2f}s")
    print(f"  Inspección:      {elapsed_inspection:.2f}s")
    print(f"  Diagrama:        {elapsed_diagram:.2f}s")
    print(f"  Total:           {elapsed_resources + elapsed_inspection + elapsed_diagram:.2f}s")


if __name__ == '__main__':
    descubrimiento()
