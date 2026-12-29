"""Selección de la fuente de datos del dashboard."""
from typing import Literal
import streamlit as st
from dashboard.aws_account import check_account
from dashboard.local_results import select_local_results
from discovery.account_context import AccountContext
from discovery.result_files import ResultFiles


def select_data_source(
    view: Literal["home", "graph", "performance"],
) -> tuple[AccountContext | None, AccountContext | ResultFiles | None]:
    historical = st.sidebar.checkbox(
        "Consultar datos históricos",
        value=st.session_state.get("use_historical_results", False),
        key="historical_results_checkbox",
        on_change=_remember_historical_mode,
    )
    st.session_state.use_historical_results = historical

    if historical:
        with st.sidebar:
            return None, select_local_results(view)

    account = check_account(show_selector=view == "home")
    return account, account


def _remember_historical_mode() -> None:
    st.session_state.use_historical_results = st.session_state.historical_results_checkbox
