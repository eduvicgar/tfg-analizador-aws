"""Lectura del formato de informes de seguridad del dashboard."""
import json
from dataclasses import dataclass


SEVERITIES = ("Crítico", "Alto", "Medio", "Bajo")


@dataclass(frozen=True)
class Finding:
    pillar: str
    service: str
    resource_id: str
    severity: str
    configuration_field: str
    finding: str
    recommendation: str
    epigraph_id: str
    epigraph_description: str
    documentation_link: str
    compromise: str = ""
    exploit: str = ""


@dataclass(frozen=True)
class SecurityReport:
    model: str
    last_analysis: str
    mcp_used: str
    findings: tuple[Finding, ...]


def _object(value, location):
    if not isinstance(value, dict):
        raise ValueError(f"«{location}» debe ser un objeto JSON.")
    return value


def _text(data, key, location):
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"«{location}.{key}» debe ser un texto.")
    return value


def _parse_finding(value, location, pillar, service, resource_id):
    entry = _object(value, location)
    severity = _text(entry, "severity", location)
    if severity not in SEVERITIES:
        raise ValueError(f"«{location}.severity» debe ser Crítico, Alto, Medio o Bajo.")

    config_path = f"{location}.configuration"
    config = _object(entry.get("configuration"), config_path)
    epigraph_path = f"{location}.aws_well_architect_epigraph"
    epigraph = _object(entry.get("aws_well_architect_epigraph"), epigraph_path)
    return Finding(
        pillar=pillar,
        service=service,
        resource_id=resource_id,
        severity=severity,
        configuration_field=_text(config, "configuration_field", config_path),
        finding=_text(config, "finding", config_path),
        compromise=_text(config, "compromise", config_path).strip() if "compromise" in config else "",
        exploit=_text(config, "exploit", config_path).strip() if "exploit" in config else "",
        recommendation=_text(config, "recommendation", config_path),
        epigraph_id=_text(epigraph, "id", epigraph_path),
        epigraph_description=_text(epigraph, "description", epigraph_path),
        documentation_link=_text(epigraph, "documentation_link", epigraph_path),
    )


def parse_security_report(content: bytes) -> SecurityReport:
    data = _object(json.loads(content), "Informe")
    metadata = _object(data.get("metadata"), "metadata")
    model = _text(metadata, "model", "metadata")
    last_analysis = _text(metadata, "last_analysis", "metadata")
    mcp_used = _text(metadata, "mcp_used", "metadata").strip() if "mcp_used" in metadata else ""
    resources = _object(data.get("resources"), "resources")

    findings = []
    for pillar, services in resources.items():
        pillar_path = f"resources.{pillar}"
        for service, resource_map in _object(services, pillar_path).items():
            service_path = f"{pillar_path}.{service}"
            for resource_id, entries in _object(resource_map, service_path).items():
                location = f"{service_path}.{resource_id}"
                if not isinstance(entries, list):
                    raise ValueError(f"«{location}» debe ser una lista de hallazgos.")
                for index, entry in enumerate(entries):
                    findings.append(_parse_finding(entry, f"{location}[{index}]", pillar, service, resource_id))

    return SecurityReport(model, last_analysis, mcp_used, tuple(findings))
