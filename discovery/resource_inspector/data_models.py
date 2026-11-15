"""
Modelos de datos compartidos por el módulo resource_inspector.
Definen el estado de cada inspección y la estructura del resultado por recurso.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class CollectionStatus(str, Enum):
    """Estado de la recogida de información para un recurso."""
    SUCCESS = "SUCCESS"  # Toda la información solicitada fue recuperada
    PARTIAL = "PARTIAL"  # Algunos campos secundarios fallaron
    FAILED = "FAILED"  # La llamada principal falló
    NOT_SUPPORTED = "NOT_SUPPORTED"  # No existe colector para este tipo de recurso


@dataclass
class InspectionResult:
    """Resultado de la inspección de un único recurso."""
    resource_id: str
    arn: str | None
    service: str
    resource_type: str
    region: str | None
    collected_at: datetime
    status: CollectionStatus
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict:
        return {
            "resource_id": self.resource_id,
            "arn": self.arn,
            "service": self.service,
            "resource_type": self.resource_type,
            "region": self.region,
            "collected_at": self.collected_at.isoformat(),
            "status": self.status.value,
            "warnings": self.warnings,
            "details": self.details,
        }

    @staticmethod
    def not_supported(resource) -> "InspectionResult":
        return InspectionResult(
            resource_id=resource.id,
            arn=resource.arn,
            service=resource.service,
            resource_type=resource.type,
            region=resource.region,
            collected_at=datetime.now(timezone.utc),
            status=CollectionStatus.NOT_SUPPORTED,
        )

    @staticmethod
    def failed(resource, error: str) -> "InspectionResult":
        return InspectionResult(
            resource_id=resource.id,
            arn=resource.arn,
            service=resource.service,
            resource_type=resource.type,
            region=resource.region,
            collected_at=datetime.now(timezone.utc),
            status=CollectionStatus.FAILED,
            warnings=[error],
        )
