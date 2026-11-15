"""
Colector para buckets S3.

S3 es un servicio global, pero los buckets tienen una región específica.
Los clientes se crean con la región del bucket para evitar redirects.
"""
from typing import Any, Dict, Optional
from botocore.exceptions import ClientError
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register, _RETRY_CONFIG

# Códigos de error de S3 que indican "no configurado" (no es un error real)
_NOT_CONFIGURED_CODES = {
    "NoSuchBucketPolicy",
    "ReplicationConfigurationNotFoundError",
    "ServerSideEncryptionConfigurationNotFoundError"
}


@register(("s3", "bucket"))
class S3BucketCollector(BaseCollector):
    """
    Usa la región del propio bucket (resource.region) para crear el cliente,
    ya que las llamadas a buckets en regiones distintas a us-east-1 fallan
    si se hace la petición desde otra región.
    """
    def collect(self, resource: Resource) -> Dict:
        # Cliente en la región del bucket
        s3 = self._session.client("s3", region_name=resource.region, config=_RETRY_CONFIG)
        bucket = resource.id

        versioning = self._safe_call("get_bucket_versioning", lambda: s3.get_bucket_versioning(Bucket=bucket))

        encryption = self._safe_s3(
            "get_bucket_encryption",
            lambda: s3.get_bucket_encryption(Bucket=bucket)
            .get("ServerSideEncryptionConfiguration", {}),
        )

        public_access_block = self._safe_call("get_public_access_block",
                                              lambda: s3.get_public_access_block(Bucket=bucket)
                                              .get("PublicAccessBlockConfiguration"))

        # Sin política, get_bucket_policy_status lanza NoSuchBucketPolicy:
        # con _safe_s3 se trata como "no configurado" y no genera aviso.
        policy_is_public = self._safe_s3(
            "get_bucket_policy_status",
            lambda: s3.get_bucket_policy_status(Bucket=bucket)
            .get("PolicyStatus", {})
            .get("IsPublic"),
        )

        # Solo interesa saber si existe; el JSON de la política no se devuelve.
        # Devuelve True si existe, None si no está configurada (o hubo error,
        # en cuyo caso _safe_s3 deja un aviso en self._warnings).
        has_policy = self._safe_s3(
            "get_bucket_policy",
            lambda: bool(s3.get_bucket_policy(Bucket=bucket).get("Policy")),
        )

        replication = self._safe_s3(
            "get_bucket_replication",
            lambda: s3.get_bucket_replication(Bucket=bucket)
            .get("ReplicationConfiguration"),
        )

        logging_cfg = self._safe_call("get_bucket_logging",
                                      lambda: s3.get_bucket_logging(Bucket=bucket).get("LoggingEnabled"))

        tags = self._safe_call("get_bucket_tagging", lambda: self._tags_to_dict(
            s3.get_bucket_tagging(Bucket=bucket).get("TagSet", [])
        )) or {}

        return {
            "versioning": (versioning or {}).get("Status", "Disabled"),
            "encryption": {
                "sse_algorithm": self._sse_algorithm(encryption),
            },
            "public_access_block": public_access_block,
            "policy_is_public": bool(policy_is_public),
            "has_bucket_policy": bool(has_policy),
            "replication_enabled": replication is not None,
            "logging_enabled": bool(logging_cfg),
            "tags": tags,
        }

    @staticmethod
    def _sse_algorithm(encryption: Optional[Dict]) -> Optional[str]:
        """
        Extrae el algoritmo (AES256 / aws:kms / aws:kms:dsse) de la primera regla
        de cifrado. Devuelve None si el bucket no tiene configuración.
        """
        rules = (encryption or {}).get("Rules", [])
        if not rules:
            return None
        return (
            rules[0]
            .get("ApplyServerSideEncryptionByDefault", {})
            .get("SSEAlgorithm")
        )

    def _safe_s3(self, label: str, fn) -> Any:
        """
        Como _safe_call(), pero trata ciertos códigos de error de S3 como
        "no configurado" (devuelve None sin advertencia) en lugar de error.
        """
        try:
            return fn()
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if code in _NOT_CONFIGURED_CODES:
                return None  # no es un error, simplemente no está configurado
            self._warnings.append(f"{label}: {code or type(e).__name__}")
            return None
        except Exception as e:  # noqa: BLE001
            self._warnings.append(f"{label}: {type(e).__name__}")
            return None