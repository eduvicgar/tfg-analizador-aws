"""
Construcción del dataset de métricas a partir de capturas de CloudWatch.

Este módulo convierte una o varias capturas en un DataFrame en formato largo:

    snapshot_id | region | service | resource_type | resource_id | name | metric | ts | value | status | t_rel_s

- `t_rel_s` son los segundos desde el inicio de la captura.
- También carga la configuración de los recursos (timeout, tamaño, max_size...) para calcular los KPIs.
"""
import glob
import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Union
import pandas as pd

# Columnas que identifican una serie temporal concreta
GROUP = ["snapshot_id", "service", "resource_id", "metric"]

LONG_COLUMNS = ["snapshot_id", "region", "service", "resource_type", "resource_id",
                "name", "metric", "ts", "value", "status"]


def _display_name(r: dict) -> str:
    tags = (r.get("details") or {}).get("tags") or {}
    return tags.get("Name") or r["resource_id"].split("/")[-1].split(":")[-1]


def _expand(paths: Union[str, Iterable[str]]) -> List[str]:
    """Acepta una ruta, un patrón glob o una lista de ambos."""
    if isinstance(paths, (str, Path)):
        paths = [str(paths)]
    files: List[str] = []
    for p in paths:
        matches = sorted(glob.glob(str(p)))
        files.extend(matches or [str(p)])
    return files


# Métricas
def load_snapshot(path: str, snapshot_id: Optional[str] = None) -> pd.DataFrame:
    """Lee una captura de métricas en JSON y devuelve sus muestras en formato largo."""
    with open(path, encoding="utf-8") as f:
        return metrics_from_snapshot(json.load(f), snapshot_id or Path(path).stem)


def metrics_from_snapshot(data: dict, snapshot_id: str) -> pd.DataFrame:
    """Convierte una captura de métricas ya cargada en una tabla de muestras."""
    rows = []
    for r in data["resources"]:
        metrics = (r.get("details") or {}).get("metrics") or {}
        for label, m in metrics.items():
            for t, v in zip(m.get("timestamps") or [], m.get("values") or []):
                rows.append((snapshot_id, r.get("region"), r["service"], r["resource_type"],
                             r["resource_id"], _display_name(r), label, t, v, m.get("status")))

    df = pd.DataFrame(rows, columns=LONG_COLUMNS)
    if df.empty:
        df["t_rel_s"] = pd.Series(dtype="float64")
        return df
    df["ts"] = pd.to_datetime(df["ts"], format="ISO8601", utc=True, errors="coerce")
    df["value"] = pd.to_numeric(df["value"], errors="coerce").replace([float("inf"), -float("inf")], float("nan"))
    df = df.dropna(subset=["ts"])
    df = df.sort_values(GROUP + ["ts"]).reset_index(drop=True)
    df["t_rel_s"] = (df["ts"] - df["ts"].min()).dt.total_seconds()
    return df


# Configuración de los recursos
def _scalars(d: Optional[dict], prefix: str = "", depth: int = 2) -> Dict:
    """Aplana los campos escalares de details (hasta 'depth' niveles), sin tags ni métricas."""
    out: Dict = {}
    for k, v in (d or {}).items():
        if k in ("tags", "metrics"):
            continue
        key = f"{prefix}{k}"
        if v is None or isinstance(v, (str, int, float, bool)):
            out[key] = v
        elif isinstance(v, dict) and depth > 0:
            out.update(_scalars(v, key + ".", depth - 1))
    return out


def load_resources(paths: Union[str, Iterable[str]]) -> pd.DataFrame:
    """Tabla con la configuración de cada recurso por captura (campos escalares aplanados)."""
    frames = []
    for p in _expand(paths):
        with open(p, encoding="utf-8") as f:
            frames.append(resources_from_snapshot(json.load(f), Path(p).stem))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def resources_from_snapshot(data: dict, snapshot_id: str) -> pd.DataFrame:
    """Extrae la configuración de los recursos incluida en una captura de métricas."""
    return pd.DataFrame([
        {"snapshot_id": snapshot_id, "service": r["service"],
         "resource_type": r["resource_type"], "resource_id": r["resource_id"],
         "name": _display_name(r), "status": r.get("status"),
         **_scalars(r.get("details"))}
        for r in data["resources"]
    ])


def config_for(resources: pd.DataFrame, snapshot_id: str, service: str, resource_id: str) -> Dict:
    """Configuración de un recurso como dict (sin NaN)."""
    if resources.empty:
        return {}
    sel = resources[(resources["snapshot_id"] == snapshot_id) & (resources["service"] == service)
                    & (resources["resource_id"] == resource_id)]
    if sel.empty:
        return {}
    return {k: v for k, v in sel.iloc[0].to_dict().items() if pd.notna(v)}


# Persistencia
def save_dataset(df: pd.DataFrame, path: str) -> str:
    """Guarda en CSV. Devuelve la ruta escrita."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(p.with_suffix(".csv"), index=False)
    return str(p.with_suffix(".csv"))


def load_dataset(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df
