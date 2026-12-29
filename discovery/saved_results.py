"""Ficheros de inspección y diagramas guardados en disco."""
import re
from pathlib import Path


def home_result_paths(directory: Path, account: str | None) -> tuple[Path, Path]:
    suffix = f"_{account}" if account else ""
    return directory / f"inspection_results{suffix}.json", directory / f"infraestructura{suffix}.png"


def saved_home_accounts(directory: Path) -> list[str | None]:
    filename = re.compile(
        r"inspection_results(?:_([0-9]{12}))?\.json|"
        r"infraestructura(?:_([0-9]{12}))?\.png"
    )
    accounts = set()
    for path in directory.glob("*"):
        match = filename.fullmatch(path.name)
        if match and path.is_file():
            accounts.add(match[1] or match[2])
    return sorted(accounts, key=lambda account: (account is None, account or ""))
