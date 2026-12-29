"""Sesión validada de AWS y ficheros asociados a su cuenta."""
from dataclasses import dataclass
from pathlib import Path
import boto3

from .result_files import result_files


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class AccountContext:
    profile: str | None
    session: boto3.Session
    identity: dict
    inventory: Path
    inspection: Path
    diagram: Path
    metrics: Path


def available_profiles() -> list[str]:
    return boto3.Session().available_profiles


def resolve_account(profile: str | None = None) -> AccountContext:
    session = boto3.Session() if profile is None else boto3.Session(profile_name=profile)
    identity = session.client("sts").get_caller_identity()
    files = result_files(PROJECT_ROOT, identity["Account"])
    return AccountContext(
        profile, session, identity,
        inventory=files.inventory,
        inspection=files.inspection,
        diagram=files.diagram,
        metrics=files.metrics,
    )
