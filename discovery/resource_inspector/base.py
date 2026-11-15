"""
Clase base para todos los colectores de inspección de recursos.
"""
from abc import ABC, abstractmethod
from typing import Any, Iterator, Dict, Tuple, Optional, List, Callable
from botocore.config import Config
from botocore.exceptions import ClientError
from ..diagram_builder.resource import Resource


# Mapeo (service, resource_type) -> clase colectora
# Sirve para obtener una correspondencia entre recursos y clases colectoras
REGISTRY: Dict[Tuple[str, str], "BaseCollector"] = {}

# Configuración de reintentos de boto3
_RETRY_CONFIG = Config(retries={"max_attempts": 5, "mode": "adaptive"})


def register(*keys: Tuple[str, str]):
    """Decorador que registra un colector para uno o más pares (service, resource_type)."""
    def decorator(cls: "BaseCollector") -> "BaseCollector":
        for key in keys:
            REGISTRY[key] = cls
        return cls
    return decorator


class BaseCollector(ABC):
    """Colector abstracto del que heredan todos los colectores específicos de servicio."""
    def __init__(self, session: Any, region: str):
        self._session = session
        self._region = region
        self._clients: Dict[str, Any] = {}
        self._warnings: List[str] = []

    def _client(self, service: str) -> Any:
        """
        Devuelve un cliente boto3 para el servicio indicado.
        En el caso de que exista, se reutiliza.
        """
        if service not in self._clients:
            self._clients[service] = self._session.client(
                service, region_name=self._region, config=_RETRY_CONFIG
            )
        return self._clients[service]

    @staticmethod
    def _pages(client: Any, operation: str, **kwargs) -> Iterator[dict]:
        """Itera sobre todas las páginas de una operación de boto3."""
        if client.can_paginate(operation):
            yield from client.get_paginator(operation).paginate(**kwargs)
        else:
            yield getattr(client, operation)(**kwargs)

    def _safe_call(self, label: str, function: Callable) -> Any:
        """
        Ejecuta function() capturando ClientError y otras excepciones.
        Usado para llamadas secundarias cuyo fallo no debe impedir la recolección principal.
        """
        try:
            return function()
        except ClientError as e:
            code = e.response["Error"]["Code"]
            self._warnings.append(f"{label}: {code}")
            return None
        except Exception as e:
            self._warnings.append(f"{label}: {type(e).__name__}: {e}")
            return None

    def _flush_warnings(self) -> List[str]:
        """Devuelve y limpia la lista de advertencias capturadas."""
        w = list(self._warnings)
        self._warnings.clear()
        return w

    @staticmethod
    def _tags_to_dict(tag_list: Optional[List[Dict]]) -> Dict[str, str]:
        """Convierte una lista de tags en {k: v}."""
        if not tag_list:
            return {}
        result = {}
        for t in tag_list:
            # Intenta primero el formato capitalizado (mayoría de servicios),
            # luego el formato en minúsculas (ECS, Step Functions, etc.)
            key = t.get("Key") or t.get("key")
            value = t.get("Value") or t.get("value")
            if key is not None:
                result[key] = value or ""
        return result

    @staticmethod
    def _chunks(lst: List, size: int) -> Iterator[List]:
        for i in range(0, len(lst), size):
            yield lst[i: i + size]

    @abstractmethod
    def collect(self, resource: Resource) -> Dict:
        """
        Recoge información detallada sobre el recurso indicado.
        Si la llamada principal falla, debe propagar la excepción para que
        el orquestador la capture y marque el recurso como FAILED.
        """
        ...

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        """
        Devuelve la lista de métricas a consultar en CloudWatch para el recurso.
        El fomato de métricas debe ser compatible con MetricDataQueries de get_metric_data.
        """
        return []
