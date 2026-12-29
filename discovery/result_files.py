"""Rutas locales de los resultados de una cuenta."""
import re
from dataclasses import dataclass
from pathlib import Path
from .saved_results import home_result_paths, saved_home_accounts


@dataclass(frozen=True)
class ResultFiles:
    inventory: Path
    inspection: Path
    diagram: Path
    metrics: Path


def result_files(project_root: Path, account: str | None) -> ResultFiles:
    directory = project_root / "discovery"
    inspection, diagram = home_result_paths(directory, account)
    suffix = f"_{account}" if account else ""
    return ResultFiles(
        inventory=directory / f"discovery_results{suffix}.json",
        inspection=inspection,
        diagram=diagram,
        metrics=project_root / "metrics_snapshots" / f"cloudwatch_metrics{suffix}.json",
    )


def local_result_sets(project_root: Path, *, include_metrics: bool = False) -> dict[str | None, ResultFiles]:
    accounts = set(saved_home_accounts(project_root / "discovery"))
    if include_metrics:
        for path in (project_root / "metrics_snapshots").glob("cloudwatch_metrics*.json"):
            match = re.fullmatch(r"cloudwatch_metrics(?:_([0-9]{12}))?\.json", path.name)
            if match and path.is_file():
                accounts.add(match[1])
    return {
        account: result_files(project_root, account)
        for account in sorted(accounts, key=lambda account: (account is None, account or ""))
    }
