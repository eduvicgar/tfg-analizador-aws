# Instrucciones de uso del módulo

## Requisitos

- Python 3.12 o mayor
- La librería `boto3`
- Credenciales de acceso a AWS válidas en `~/.aws/credentials` o como variables de entorno
- El fichero `discovery_results.json` generado por el módulo `resources_extraction`

## Ejecución

El módulo se ejecuta directamente:

```bash
python3 inspector.py
```

O como parte del flujo completo desde `main_discovery.py`:

```bash
python3 main_discovery.py
```

Los parámetros de configuración se definen como variables al inicio de `inspector.py`:

- `discovery_path`: ruta al JSON de Stage 1 (por defecto `discovery_results.json`)
- `output_path`: ruta donde se guardará el JSON de resultados (por defecto `resource_inspector/resultados/inspection_results.json`)
- `regions`: lista de regiones a inspeccionar; si es `None`, se derivan del fichero de entrada
- `collect_metrics`: activa o desactiva la recogida de métricas de CloudWatch (por defecto `True`)
- `metrics_lookback_hours`: ventana temporal para las métricas, en horas hacia atrás (por defecto `24`)

## Estructura del módulo

```
resource_inspector/
├── __init__.py           # re-exporta inspect()
├── inspector.py          # orquestador principal
├── base.py               # clase base BaseCollector, registro REGISTRY y @register
├── models.py             # InspectionResult, CollectionStatus
├── collectors/
│   ├── __init__.py       # importa todos los colectores (para poblar el registro)
│   ├── ec2.py            # EC2Instance, EC2Volume
│   ├── vpc.py            # VPC, Subnet, SecurityGroup
│   ├── autoscaling.py    # AutoScalingGroup
│   ├── elb.py            # ELBv2 (ALB / NLB / GLB)
│   ├── lambda_.py        # Lambda function
│   ├── ecs.py            # ECS Cluster, Task
│   ├── rds.py            # RDS DB instance, Aurora cluster
│   ├── dynamodb.py       # DynamoDB table
│   ├── s3.py             # S3 bucket
│   ├── apigateway.py     # API Gateway REST (v1) y HTTP/WS (v2)
│   ├── sqs.py            # SQS queue
│   ├── sns.py            # SNS topic
│   ├── stepfunctions.py  # Step Functions state machine
│   ├── cloudwatch.py     # CloudWatch alarms y log groups (transversal)
│   ├── elasticache.py    # ElastiCache cluster
│   └── metrics.py        # CloudWatch GetMetricData (batching)
└── resultados/
    └── inspection_results.json   # salida generada
```

## Funcionamiento del módulo

### Flujo de ejecución

1. Se cargan los recursos de `discovery_results.json` como objetos `Resource` (reutilizando `Resource.from_dict` de `diagram_builder`).
2. Los recursos se agrupan por región y por par `(service, resource_type)`.
3. Para cada región, el orquestador instancia el colector registrado para cada tipo.
4. Cada colector llama a las APIs de AWS necesarias y devuelve un diccionario de atributos específicos del servicio.
5. Si se activan las métricas, se ejecutan las consultas declaradas por cada colector en un lote de `GetMetricData`.
6. CloudWatch (alarmas y grupos de logs) se recoge una vez por región de forma independiente.
7. Se escribe el JSON de resultados en el directorio `resultados/`.

### Registro de colectores

Cada colector declara los tipos de recurso que gestiona mediante el decorador `@register`:

```python
@register(("ec2", "instance"))
class EC2InstanceCollector(BaseCollector):
    ...
```

Los pares `(service, resource_type)` corresponden exactamente a los campos `service` y `resource_type` del JSON `discovery_results.json`.

Si no existe colector para un tipo de recurso, éste se marca automáticamente como `NOT_SUPPORTED` sin interrumpir el proceso.

### Añadir soporte para un nuevo servicio

1. Crear un fichero en `collectors/nuevo_servicio.py`.
2. Definir una clase que herede de `BaseCollector`.
3. Decorarla con `@register(("servicio", "tipo"))`.
4. Implementar el método `collect(resource) -> dict`.
5. Opcionalmente, implementar `metrics_queries(resource) -> list` para métricas.
6. Importar el módulo en `collectors/__init__.py`.

### Estados de inspección

| Estado          | Significado                                                                   |
|-----------------|-------------------------------------------------------------------------------|
| `SUCCESS`       | Toda la información solicitada fue recuperada correctamente                   |
| `PARTIAL`       | Algunas llamadas secundarias fallaron (permisos, recurso no disponible, etc.) |
| `FAILED`        | La llamada principal falló; sólo se incluyen metadatos básicos                |
| `NOT_SUPPORTED` | No existe colector para este tipo de recurso                                  |

Los errores en llamadas secundarias se registran en el campo `warnings` de cada recurso sin interrumpir la inspección del resto.

### Seguridad

- Los valores de las variables de entorno de Lambda **nunca** se incluyen en la salida; sólo se listan los nombres de las claves (`environment_keys`).
- Las claves KMS se incluyen como identificadores (ARN o alias), no como valores de clave.
- Las contraseñas y credenciales de bases de datos no son accesibles a través de las APIs de RDS utilizadas.
- El módulo es **de sólo lectura**: únicamente usa operaciones `Describe*`, `Get*` y `List*`.

## Estructura del JSON de salida

```json
{
  "metadata": {
    "collected_at": "2026-10-31T14:30:00Z",
    "discovery_source": "/ruta/absoluta/discovery_results.json",
    "regions": ["us-east-1"],
    "collect_metrics": true,
    "metrics_lookback_hours": 24,
    "total_resources": 42,
    "success_count": 38,
    "partial_count": 3,
    "failed_count": 1,
    "not_supported_count": 0,
    "elapsed_seconds": 47.2
  },
  "resources": [
    {
      "resource_id": "i-0abc123...",
      "arn": "arn:aws:ec2:us-east-1:...",
      "service": "ec2",
      "resource_type": "instance",
      "region": "us-east-1",
      "collected_at": "2026-10-31T14:30:01Z",
      "status": "SUCCESS",
      "warnings": [],
      "details": { ... }
    }
  ],
  "cloudwatch": {
    "us-east-1": {
      "alarms": [ ... ],
      "log_groups": [ ... ]
    }
  }
}
```

La referencia cruzada con `discovery_results.json` se hace mediante la combinación `(service, resource_type, resource_id)`, que es la misma clave utilizada por `diagram_builder.build_index()`.

