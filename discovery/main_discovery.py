import json
import time
from resources_extraction import discover
from diagram_builder import diagram_builder

LISTA_SERVICIOS = "list.json"
REGIONES = ["us-east-1"]
JSON_NORMALIZADO = "discovery_results.json"
NOMBRE_DIAGRAMA = "infraestructura"


def descubrimiento():
    start_resources = time.perf_counter()
    print("Recopilando recursos desplegados...")
    with open(JSON_NORMALIZADO, "w", encoding="utf-8") as output_file:
        json.dump(list(discover(LISTA_SERVICIOS, REGIONES)), output_file, indent=2)
    elapsed_resources = time.perf_counter() - start_resources

    start_diagram = time.perf_counter()
    print("Construyendo diagrama...")
    diagram_builder(JSON_NORMALIZADO, NOMBRE_DIAGRAMA)
    elapsed_diagram = time.perf_counter() - start_diagram

    print("\nDONE")
    print(f"Tiempo transcurrido: {elapsed_diagram + elapsed_resources:.2f} segundos")


if __name__ == '__main__':
    descubrimiento()
