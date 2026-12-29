"""Selector de capturas locales del dashboard."""
from typing import Literal
import streamlit as st
from discovery import account_context
from discovery.result_files import ResultFiles, local_result_sets


def select_local_results(view: Literal["home", "graph", "performance"]) -> ResultFiles | None:
    results = local_result_sets(account_context.PROJECT_ROOT, include_metrics=view == "performance")
    accounts = list(results)
    if view == "graph":
        accounts = [
            account for account, files in results.items()
            if files.inventory.is_file() and files.inspection.is_file()
        ]
    elif view == "performance":
        accounts = [
            account for account, files in results.items()
            if files.metrics.is_file() or files.inspection.is_file()
        ]
        accounts.sort(key=lambda account: not results[account].metrics.is_file())
    if not accounts:
        return None

    account = st.selectbox(
        "Resultados guardados", accounts,
        format_func=lambda account_id: f"Cuenta {account_id}" if account_id else "Sin cuenta asociada",
    )
    return results[account]
