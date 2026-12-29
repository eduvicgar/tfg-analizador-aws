import json
import sys
from pathlib import Path
import altair as alt
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.data_source import select_data_source
from dashboard.metrics_update import DEFAULT_LOOKBACK_HOURS, defer_auto_refresh, refresh_from_inventory
from analysis.metrics import metrics_analysis as analysis
from analysis.metrics.metrics_dataset import metrics_from_snapshot, resources_from_snapshot


FORECAST_MODELS = {
    "auto_arima": "AutoARIMA",
    "chronos3_mini": "Chronos-3 Mini",
}


@st.cache_data(show_spinner=False, max_entries=8)
def inspect_snapshot(content: bytes, snapshot_id: str):
    snapshot = json.loads(content)
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("resources"), list):
        raise ValueError("La captura de métricas debe contener una lista de recursos.")
    collected_at = pd.to_datetime(
        (snapshot.get("metadata") or {}).get("collected_at"), utc=True, errors="coerce"
    )
    raw = metrics_from_snapshot(snapshot, snapshot_id)
    resources = resources_from_snapshot(snapshot, snapshot_id)
    # Mantiene los huecos sin observación para que el backtest no puntúe valores interpolados.
    metrics = analysis.prepare_metrics(raw, resources, max_gap=0)
    return collected_at, metrics


def load_metrics_snapshot(results):
    path = results.metrics if results.metrics.is_file() else results.inspection
    source = f"{path.parent.name}/{path.name}"
    try:
        collected_at, metrics = inspect_snapshot(path.read_bytes(), path.stem)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        st.warning(f"No se pudo leer {source}. {error}")
        return None
    if metrics["value"].notna().any():
        return collected_at, metrics, source
    return None


def samples_chart(samples, metric):
    return alt.Chart(samples.rename_axis("ts").rename("value").reset_index()).encode(
        x=alt.X("ts:T", title="Fecha y hora (UTC)", scale=alt.Scale(type="utc")),
        y=alt.Y("value:Q", title=metric, scale=alt.Scale(zero=False)),
        tooltip=[
            alt.Tooltip(
                "ts:T", title="Fecha y hora (UTC)",
                timeUnit="utcyearmonthdatehoursminutesseconds", format="%d/%m/%Y %H:%M:%S",
            ),
            alt.Tooltip("value:Q", title=metric, format=".4g"),
        ],
    )


def show_history(rows, series, metric):
    chart = samples_chart(series, metric).mark_line(point=True)
    trend = analysis.linear_trend(series)
    if trend.empty:
        caption = "Se necesitan al menos dos muestras en fechas distintas para mostrar la tendencia lineal."
    else:
        chart += samples_chart(trend, metric).mark_line(color="#e58a22", strokeDash=[6, 4], strokeWidth=2)
        caption = "La línea discontinua naranja muestra la tendencia lineal del periodo observado."
    st.altair_chart(chart.properties(height=280).interactive(), width="stretch")
    st.caption(caption)
    stats = analysis.summary_stats(rows).drop(columns=analysis.GROUP).rename(columns={
        "n": "Puntos", "n_missing": "Huecos", "mean": "Media", "std": "Desviación típica",
        "min": "Mínimo", "max": "Máximo", "p95": "P95",
    })
    st.dataframe(stats, hide_index=True)


def show_arima_details(details, period_s):
    period = details["detected_period"]
    if details["sample_count"] < 24:
        detected = "Sin evaluar (mínimo 24 muestras)"
    elif period == 1:
        detected = "Ninguno"
    else:
        detected = f"{period} muestras ({period * period_s / 60:g} min)"

    p, d, q = details["order"]
    P, D, Q, m = details["seasonal_order"]
    model = f"ARIMA({p},{d},{q})"
    if P or D or Q:
        model += f"({P},{D},{Q})[{m}]"
    period_col, model_col = st.columns(2)
    period_col.markdown(f"**Periodo detectado por la ACF**  \n{detected}")
    model_col.markdown(f"**Modelo seleccionado**  \n`{model}`")
    if period > 1 and not (P or D or Q):
        st.caption("AutoARIMA descartó los términos estacionales del periodo detectado.")
    if details["coefficients"]:
        st.caption("Coeficientes del ajuste | " + " | ".join(
            f"{name} = {value:.5g}" for name, value in details["coefficients"].items()
        ))


def show_forecast(series, metric, period_s):
    method_col, horizon_col = st.columns(2)
    method = method_col.selectbox(
        "Método de predicción", list(FORECAST_MODELS), format_func=FORECAST_MODELS.get,
        index=None, placeholder="Selecciona un método de predicción",
    )
    if method is None:
        return

    horizon = horizon_col.number_input(
        "Horizonte (muestras)", min_value=1, max_value=120,
        value=min(120, max(1, round(900 / period_s))), key=f"horizon-{period_s}",
    )
    last = series.last_valid_index()
    st.caption(
        f"Horizonte de {horizon * period_s / 60:g} min desde la última muestra "
        f"({last:%d/%m/%Y %H:%M UTC})."
    )
    rule = analysis.DEFAULT_THRESHOLDS.get(metric)
    use_threshold = st.checkbox("Mostrar umbral", value=False, key=f"show-threshold-{metric}")
    if use_threshold:
        op, default_limit = rule or (">", float(series.loc[last]))
        directions = {"<": "Por debajo de", ">": "Por encima de"}
        direction_col, limit_col = st.columns(2)
        op = direction_col.selectbox(
            "Condición", list(directions), index=list(directions).index(op),
            format_func=directions.get, key=f"threshold-direction-{metric}",
        )
        limit = limit_col.number_input(
            "Valor del umbral", value=default_limit, format="%.6g", key=f"threshold-{metric}"
        )

    try:
        if method == "chronos3_mini" and analysis.load_chronos3_mini.cache_info().currsize == 0:
            with st.spinner("Cargando el modelo Chronos-3 Mini…"):
                analysis.load_chronos3_mini()
        with st.spinner("Calculando la predicción…"):
            result = analysis.forecast_next(series, horizon, method, with_interval=True)
            prediction = result["value"]
    except (ValueError, ArithmeticError) as error:
        st.info(str(error))
        return
    else:
        if method == "auto_arima":
            show_arima_details(result.attrs, period_s)
        history = series.loc[:last].tail(120)
        prediction_line = pd.concat([history.iloc[-1:], prediction])
        # La banda parte del último valor observado, incluso para un horizonte de un paso.
        origin = pd.DataFrame(history.iloc[-1], index=history.index[-1:], columns=result.columns)
        bounds = pd.concat([origin, result]).rename_axis("ts").reset_index()
        band = alt.Chart(bounds).mark_area(color="#e58a22", opacity=0.22).encode(
            x=alt.X("ts:T", title="Fecha y hora (UTC)", scale=alt.Scale(type="utc")),
            y=alt.Y("lower:Q", title=metric, scale=alt.Scale(zero=False)),
            y2="upper:Q",
            tooltip=[
                alt.Tooltip("lower:Q", title="Límite inferior (P10)", format=".4g"),
                alt.Tooltip("upper:Q", title="Límite superior (P90)", format=".4g"),
            ],
        )
        chart = band + (
            samples_chart(history, metric).mark_line(point=True)
            + samples_chart(prediction_line, metric).mark_line(
                color="#e58a22", strokeDash=[6, 4], point=True
            )
        )
        caption = (
            "Línea continua: histórico. Línea discontinua naranja: predicción. "
            "Banda naranja: intervalo de predicción del 80 % (P10–P90)."
        )
        if use_threshold:
            chart += alt.Chart(pd.DataFrame({"limit": [limit]})).mark_rule(
                color="#d74747", strokeDash=[3, 3]
            ).encode(y=alt.Y("limit:Q", title=metric))
        st.caption(caption)
        st.altair_chart(chart.properties(height=300).interactive(), width="stretch")
        if use_threshold:
            crossings = prediction.index[analysis.threshold_detector(prediction, op, limit)]
            if analysis.threshold_detector(history.iloc[-1:], op, limit).iloc[0]:
                st.warning("La última muestra ya está fuera del umbral.")
            elif len(crossings):
                first = crossings[0]
                minutes = (first - last).total_seconds() / 60
                st.warning(f"Primer cruce previsto en {minutes:g} min ({first:%d/%m/%Y %H:%M UTC}).")
            else:
                st.caption("El modelo no prevé cruces en este horizonte.")

    if st.checkbox("Validar la predicción con datos históricos"):
        with st.spinner("Validando la predicción con datos históricos…"):
            results = analysis.backtest(
                series, horizon, initial=max(10, len(series) // 2), step=max(1, horizon // 3),
                methods=[method],
            )
        if results.empty:
            st.info("La captura no tiene suficientes muestras para validar este horizonte.")
        else:
            results["method"] = results["method"].map(FORECAST_MODELS)
            st.dataframe(results.rename(columns={
                "method": "Método", "mae": "MAE", "rmse": "RMSE", "n_origins": "Orígenes",
            }), hide_index=True)


st.title("Análisis de rendimiento")
account, results = select_data_source("performance")
hours_col, refresh_col = st.columns(2, vertical_alignment="bottom")
lookback_hours = hours_col.number_input(
    "Horas de consulta", min_value=1, value=DEFAULT_LOOKBACK_HOURS, step=1,
    key="metrics_lookback_hours", persist_state="session",
    help="Número de horas hacia atrás que se consultarán en CloudWatch.",
    disabled=account is None,
)
refresh_requested = refresh_col.button(
    "Actualizar métricas",
    disabled=account is None or lookback_hours is None,
    help="Consulta CloudWatch con una sesión válida y el modo histórico desactivado.",
    on_click=defer_auto_refresh,
)
if refresh_requested and account is not None and lookback_hours is not None:
    with st.spinner("Consultando CloudWatch…", show_time=True):
        result = refresh_from_inventory(account, lookback_hours)
    getattr(st, result.level)(result.message)

snapshot = load_metrics_snapshot(results) if results is not None else None
if snapshot is None:
    message = "No hay métricas guardadas."
    if account is not None:
        message += " Usa «Actualizar métricas» si ya has ejecutado el descubrimiento."
    st.info(message)
    st.stop()

collected_at, metrics, source = snapshot
if pd.notna(collected_at):
    captured = collected_at.tz_convert("Europe/Madrid")
    source += f" | Última actualización: {captured:%d/%m/%Y %H:%M %Z}"
st.caption(f"Captura de métricas: {source}.")

resource_col, metric_col = st.columns(2)
available = metrics.dropna(subset=["value"])
resources = sorted(available[["service", "resource_id"]].drop_duplicates().itertuples(index=False, name=None))
service, resource_id = resource_col.selectbox(
    "Recurso", resources, format_func=lambda key: f"{key[0]} - {key[1]}",
)
resource_rows = metrics[(metrics["service"] == service) & (metrics["resource_id"] == resource_id)]
metric = metric_col.selectbox("Métrica", sorted(resource_rows.dropna(subset=["value"])["metric"].unique()))
rows = resource_rows[resource_rows["metric"] == metric]
series = rows.set_index("ts")["value"].sort_index()
period_s = int(rows["period_s"].iloc[0])

history_tab, forecast_tab = st.tabs(["Histórico", "Predicción"])
with history_tab:
    show_history(rows, series, metric)
with forecast_tab:
    show_forecast(series, metric, period_s)
