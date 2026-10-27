# Instrucciones de uso del módulo

## Requisitos

- Python 3.12 o mayor
- Credenciales de acceso a AWS válidas en `~/.aws/credentials` o como variables de entorno
- La librería `boto3`
- La librería `diagrams`
- [Graphviz](https://graphviz.org/) instalado en el equipo

## Ejecución

El módulo se ejecuta con el siguiente comando:

```bash
python3 main_discovery.py 
```

Una vez finalizada la ejecución (se mostrará "DONE" en la terminal, junto con el tiempo de ejecución), se generará un fichero denominado `discovery_results.json` con la lista de recursos encontrados y una imagen `infraestructura.png` con el diagrama de la infraestructura que forman esos recursos.

## Funcionamiento del módulo

El fichero `main_discovery.py` importa las funciones necesarias de los módulos de descubrimiento de recursos y construcción de infraestructura para unificar el proceso de inspección en un solo script.
Para establecer la lista de servicios, regiones a inspeccionar y nombre de los ficheros a generar, se deberán modificar las variables que se encuentran en el script.