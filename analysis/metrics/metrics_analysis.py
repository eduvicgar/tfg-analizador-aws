"""Preparación y predicción de métricas de CloudWatch en memoria."""
from functools import lru_cache
from typing import Dict, Optional, Sequence, Tuple
import numpy as np
import pandas as pd
from pandas.tseries.frequencies import to_offset
from .metrics_dataset import GROUP, config_for

# Métricas acumulativas (Stat=Sum): la ausencia de datos significa "sin actividad" -> 0.
# En el resto (Average, Maximum, p95) la ausencia es un hueco real y se deja como NaN.
SUM_METRICS = {
    "Invocations", "Errors", "Throttles", "RequestCount", "NumberOfMessagesSent",
    "CacheHits", "CacheMisses", "NetworkIn", "NetworkOut",
    "ReadThrottleEvents", "WriteThrottleEvents", "ExecutionsStarted", "ExecutionsFailed",
}

# Valores iniciales para el umbral de predicción por métrica.
DEFAULT_THRESHOLDS: Dict[str, Tuple[str, float]] = {
    "CPUUtilization": (">", 80.0),
    "kpi.error_rate": (">", 0.01),
    "kpi.throttle_rate": (">", 0.0),
    "kpi.hit_ratio": ("<", 0.8),
    "kpi.free_storage_pct": ("<", 0.15),
    "kpi.asg_saturation": (">", 0.9),
    "kpi.duration_vs_timeout": (">", 0.8),
    "ApproximateAgeOfOldestMessage": (">", 300.0),
    "ReadThrottleEvents": (">", 0.0),
    "WriteThrottleEvents": (">", 0.0),
}


# 1. Preprocesado
def _native_period_s(index: pd.DatetimeIndex) -> Optional[int]:
    if len(index) < 2:
        return None
    step = int(pd.Series(index).diff().median().total_seconds())
    return step if step > 0 else None


def preprocess(df: pd.DataFrame, drop_partial: bool = True, max_gap: int = 0,
               freq_s: Optional[int] = None) -> pd.DataFrame:
    """
    Devuelve el dataset con una rejilla regular por serie (columna period_s).

    - Se descartan los puntos con status PartialData (datos incompletos).
    - Métricas Sum: los huecos se rellenan con 0 sobre toda la ventana de la captura.
    - Resto: se interpolan hasta `max_gap` puntos consecutivos de cada hueco interno.
      Con `max_gap=0` se conservan todos los huecos.
    - `freq_s` fuerza un periodo común; por defecto se usa el periodo nativo de cada serie.
    """
    if drop_partial and not df.empty:
        df = df[df["status"] != "PartialData"]
    if df.empty:
        return df.assign(period_s=pd.Series(dtype=int), t_rel_s=pd.Series(dtype=float))
    windows = df.groupby("snapshot_id")["ts"].agg(["min", "max"])

    parts = []
    for (snapshot_id, svc, rid, metric), g in df.groupby(GROUP, sort=False):
        s = g.drop_duplicates("ts").set_index("ts")["value"].sort_index()
        period = freq_s or _native_period_s(s.index) or 300
        step = pd.Timedelta(period, unit="s")
        is_sum = metric in SUM_METRICS

        lo, hi = (windows.loc[snapshot_id, "min"], windows.loc[snapshot_id, "max"]) if is_sum else (s.index.min(), s.index.max())
        grid = pd.date_range(lo.floor(step), hi.floor(step), freq=step)
        s = s.resample(to_offset(step), origin="epoch").last().reindex(grid)
        if is_sum:
            s = s.fillna(0.0)
        elif max_gap > 0:
            s = s.interpolate(limit=max_gap, limit_area="inside")

        out = pd.DataFrame({"ts": s.index, "value": s.values})
        out["snapshot_id"], out["service"], out["resource_id"], out["metric"] = snapshot_id, svc, rid, metric
        out["resource_type"], out["name"] = g["resource_type"].iloc[0], g["name"].iloc[0]
        out["period_s"] = period
        parts.append(out)

    res = pd.concat(parts, ignore_index=True)
    t0 = res.groupby("snapshot_id")["ts"].transform("min")
    res["t_rel_s"] = (res["ts"] - t0).dt.total_seconds()
    return res


# 2. Estadísticos
def linear_trend(series: pd.Series) -> pd.Series:
    """Ajusta una recta en función del tiempo entre la primera y la última muestra válidas."""
    observed = series.dropna().sort_index()
    if len(observed) < 2 or observed.index[0] == observed.index[-1]:
        return observed.iloc[:0]

    elapsed = (observed.index - observed.index[0]).total_seconds().to_numpy()
    slope, intercept = np.polyfit(elapsed, observed.to_numpy(dtype=float), 1)
    endpoints = [0, -1]
    return pd.Series(intercept + slope * elapsed[endpoints], index=observed.index[endpoints], name=series.name)


def summary_stats(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(GROUP)["value"]
    out = g.agg(n="size", n_missing=lambda s: int(s.isna().sum()), mean="mean", std="std",
                min="min", max="max", p95=lambda s: s.quantile(0.95))
    return out.reset_index()


# 3. KPIs derivados
def _period(s: pd.Series) -> int:
    return _native_period_s(s.index) or 300


def _resample_sum(s: pd.Series, period_s: int) -> pd.Series:
    return s.resample(to_offset(pd.Timedelta(seconds=period_s)), origin="epoch").sum(min_count=1)


def _ratio(num: Optional[pd.Series], den: Optional[pd.Series]) -> Optional[pd.Series]:
    """num/denom sobre un periodo común (el mayor de los dos, con sumas). None si falta algo."""
    if num is None or den is None:
        return None
    p = max(_period(num), _period(den))
    n, d = _resample_sum(num, p), _resample_sum(den, p)
    n, d = n.align(d, join="inner")
    return n / d.where(d > 0)


def _kpis_for(service: str, rtype: str, cfg: Dict, S: Dict[str, pd.Series]) -> Dict[str, Optional[pd.Series]]:
    k: Dict[str, Optional[pd.Series]] = {}
    if service == "lambda":
        k["kpi.error_rate"] = _ratio(S.get("Errors"), S.get("Invocations"))
        k["kpi.throttle_rate"] = _ratio(S.get("Throttles"), S.get("Invocations"))
        if "Duration" in S and cfg.get("timeout_s"):
            k["kpi.duration_vs_timeout"] = S["Duration"] / (cfg["timeout_s"] * 1000)
    elif service == "elasticache" and "CacheHits" in S and "CacheMisses" in S:
        p = max(_period(S["CacheHits"]), _period(S["CacheMisses"]))
        h, m = _resample_sum(S["CacheHits"], p), _resample_sum(S["CacheMisses"], p)
        h, m = h.align(m, join="inner")
        k["kpi.hit_ratio"] = h / (h + m).where((h + m) > 0)
    elif service == "autoscaling":
        if "GroupInServiceInstances" in S and cfg.get("max_size"):
            k["kpi.asg_saturation"] = S["GroupInServiceInstances"] / cfg["max_size"]
        if "GroupInServiceInstances" in S and "GroupDesiredCapacity" in S:
            k["kpi.asg_capacity_gap"] = S["GroupDesiredCapacity"] - S["GroupInServiceInstances"]
    elif service == "stepfunctions":
        k["kpi.failure_rate"] = _ratio(S.get("ExecutionsFailed"), S.get("ExecutionsStarted"))
    elif service == "dynamodb" and "ReadThrottleEvents" in S and "WriteThrottleEvents" in S:
        r, w = S["ReadThrottleEvents"].align(S["WriteThrottleEvents"], join="outer", fill_value=0)
        k["kpi.throttle_total"] = r + w
    return k


def compute_kpis(df: pd.DataFrame, resources: pd.DataFrame) -> pd.DataFrame:
    """KPIs derivados en el mismo formato largo (metric = 'kpi.<nombre>')."""
    parts = []
    for (snapshot_id, svc, rid), g in df.groupby(["snapshot_id", "service", "resource_id"], sort=False):
        S = {m: gg.set_index("ts")["value"].sort_index() for m, gg in g.groupby("metric")}
        cfg = config_for(resources, snapshot_id, svc, rid)
        for name, s in _kpis_for(svc, g["resource_type"].iloc[0], cfg, S).items():
            if s is None or s.dropna().empty:
                continue
            out = pd.DataFrame({"ts": s.index, "value": s.values})
            out["snapshot_id"], out["service"], out["resource_id"], out["metric"] = snapshot_id, svc, rid, name
            out["resource_type"], out["name"] = g["resource_type"].iloc[0], g["name"].iloc[0]
            out["period_s"] = _period(s)
            parts.append(out)
    if not parts:
        return df.iloc[0:0].copy()
    k = pd.concat(parts, ignore_index=True)
    k["t_rel_s"] = (k["ts"] - k.groupby("snapshot_id")["ts"].transform("min")).dt.total_seconds()
    return k


def prepare_metrics(raw: pd.DataFrame, resources: pd.DataFrame, max_gap: int = 0) -> pd.DataFrame:
    """Devuelve las series regularizadas y sus KPIs en una sola tabla."""
    preprocessed = preprocess(raw, max_gap=max_gap)
    if preprocessed.empty:
        return preprocessed
    return pd.concat([preprocessed, compute_kpis(preprocessed, resources)], ignore_index=True)


# 4. Predicción
@lru_cache(maxsize=1)
def load_chronos3_mini():
    try:
        from chronos import Chronos3Pipeline
    except (ImportError, OSError, RuntimeError) as error:
        raise ValueError(
            "No se pudo importar Chronos-3 Mini. Comprueba la instalación de "
            f"chronos-forecasting 3.0 o posterior. {error}"
        ) from error

    try:
        return Chronos3Pipeline.from_pretrained("amazon/chronos-3-mini", device_map="cpu")
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError(f"No se pudo cargar Chronos-3 Mini. {error}") from error


def _forecast_chronos3_mini(history: pd.Series, horizon: int, with_interval: bool) -> np.ndarray:
    pipeline = load_chronos3_mini()
    # Los NaN conservan la posición de las muestras ausentes en la rejilla temporal.
    context = history.to_numpy(dtype=np.float32, copy=True)
    levels = [0.1, 0.5, 0.9] if with_interval else [0.5]
    try:
        quantiles, _ = pipeline.predict_quantiles(
            [context], prediction_length=horizon, quantile_levels=levels,
        )
        values = quantiles[0][0].cpu().float().numpy()
    except (RuntimeError, ValueError) as error:
        raise ValueError(f"No se pudo calcular la predicción con Chronos-3 Mini. {error}") from error
    if values.shape != (horizon, len(levels)) or not np.isfinite(values).all():
        raise ValueError("Chronos-3 Mini no devolvió una predicción válida para todo el horizonte.")
    return values if with_interval else values[:, 0]


def _detect_seasonality(y: np.ndarray) -> int:
    """Busca un ciclo en muestras consecutivas. 1 indica ausencia de un candidato."""
    from scipy.signal import detrend, find_peaks
    from statsmodels.tsa.stattools import acf

    if len(y) < 24 or np.ptp(y) == 0:
        return 1
    residuals = detrend(y)
    if np.linalg.norm(residuals) <= 1e-10 * np.linalg.norm(y):
        return 1

    # Se exigen cuatro ciclos completos y un segundo máximo en el doble del periodo.
    max_period = len(y) // 4
    correlations = acf(residuals, nlags=2 * max_period + 1, fft=True)
    peaks = set(find_peaks(correlations)[0].tolist())
    candidates = [
        m for m in sorted(peaks)
        if 2 <= m <= max_period and correlations[m] >= 0.4
        and 2 * m in peaks and correlations[2 * m] >= 0.25
    ]
    return max(candidates, key=lambda m: correlations[m] + correlations[2 * m], default=1)


def _forecast_auto_arima(history: pd.Series, horizon: int, with_interval: bool,
                         details: Optional[dict] = None) -> np.ndarray:
    y = history.to_numpy(dtype=float)
    gaps = np.flatnonzero(~np.isfinite(y))
    if gaps.size:
        y = y[gaps[-1] + 1:]
    if len(y) < 20:
        raise ValueError("AutoARIMA requiere al menos 20 muestras consecutivas.")

    try:
        from statsforecast.models import AutoARIMA

        period = _detect_seasonality(y)
        model = AutoARIMA(
            seasonal=period > 1, season_length=period, stepwise=True,
            ic="aicc", max_p=5, max_d=2, max_q=5,
        ).fit(y)
        result = model.predict(h=horizon, level=[80] if with_interval else None)
    except ImportError as error:
        raise ValueError(f"Faltan dependencias de AutoARIMA. Instala requirements.txt. {error}") from error
    except (ValueError, RuntimeError, ArithmeticError, np.linalg.LinAlgError) as error:
        raise ValueError(f"No se pudo ajustar AutoARIMA. {error}") from error

    values = (np.column_stack((result["lo-80"], result["mean"], result["hi-80"]))
              if with_interval else np.asarray(result["mean"]))
    if len(values) != horizon or not np.isfinite(values).all():
        raise ValueError("AutoARIMA no devolvió una predicción válida para todo el horizonte.")
    if details is not None:
        # StatsForecast almacena los órdenes en la secuencia p, q, P, Q, m, d, D.
        p, q, P, Q, m, d, D = map(int, model.model_["arma"])
        details.update(
            detected_period=period, order=(p, d, q), seasonal_order=(P, D, Q, m),
            coefficients={k: float(v) for k, v in model.model_["coef"].items()},
            sample_count=len(y),
        )
    return values


def forecast(train: pd.Series, horizon: int, method: str = "auto_arima",
             *, with_interval: bool = False,
             details: Optional[dict] = None) -> np.ndarray:
    """Predice con auto_arima o chronos3_mini y recoge los detalles del ajuste."""
    last = train.last_valid_index()
    if last is None or horizon < 1:
        raise ValueError("La predicción requiere muestras válidas y un horizonte positivo")
    y = train.loc[:last].astype(float)
    if method == "auto_arima":
        return _forecast_auto_arima(y, horizon, with_interval, details)
    if method == "chronos3_mini":
        return _forecast_chronos3_mini(y, horizon, with_interval)
    raise ValueError(f"Método desconocido: {method}")


def forecast_next(s: pd.Series, horizon: int, method: str = "linear", *,
                  with_interval: bool = False) -> pd.Series | pd.DataFrame:
    """Devuelve la predicción con fecha, y con límites P10 y P90, si se solicitan."""
    details = {}
    pred = forecast(s, horizon, method, with_interval=with_interval, details=details)
    step = pd.Timedelta(_period(s), unit="s")
    dates = pd.date_range(s.last_valid_index() + step, periods=horizon, freq=step, name="ts")
    if with_interval:
        result = pd.DataFrame(pred, index=dates, columns=["lower", "value", "upper"])
    else:
        result = pd.Series(pred, index=dates, name="value")
    result.attrs.update(details)
    return result


def backtest(s: pd.Series, horizon: int, initial: int, step: int = 1,
             methods: Sequence[str] = ("linear",)) -> pd.DataFrame:
    """Validación con origen móvil. Devuelve MAE, RMSE y número de orígenes."""
    if min(horizon, initial, step) < 1:
        raise ValueError("El horizonte, la ventana inicial y el paso deben ser positivos")
    rows = []
    for origin in range(initial, len(s) - horizon + 1, step):
        train, actual = s.iloc[:origin], s.iloc[origin:origin + horizon]
        if pd.isna(train.iloc[-1]) or actual.isna().any():
            continue
        for m in methods:
            try:
                pred = forecast(train, horizon, m)
            except (ValueError, np.linalg.LinAlgError):
                continue
            err = pred - actual.to_numpy()
            rows.append({"method": m, "origin": origin, "mae": np.abs(err).mean(),
                         "rmse": np.sqrt((err ** 2).mean())})
    if not rows:
        return pd.DataFrame(columns=["method", "mae", "rmse", "n_origins"])
    scores = pd.DataFrame(rows)
    res = scores.groupby("method").agg(mae=("mae", "mean"), rmse=("rmse", "mean"),
                                       n_origins=("origin", "size")).reset_index()
    return res


def threshold_detector(s: pd.Series, op: str, value: float) -> pd.Series:
    """Marca los valores que quedan fuera del umbral en la dirección indicada."""
    flags = (s > value) if op == ">" else (s < value)
    return flags.fillna(False)
