"""Selección compartida entre las páginas de Streamlit."""
import streamlit as st
from botocore.exceptions import BotoCoreError, ClientError
from discovery.account_context import AccountContext, available_profiles, resolve_account


def check_account(*, show_selector: bool = False) -> AccountContext | None:
    state = st.session_state
    profile = state.get("aws_profile")
    if show_selector or "aws_profile" not in state:
        try:
            options = available_profiles()
        except (BotoCoreError, ClientError) as error:
            state.pop("aws_context", None)
            _show_check_error(f"No se pudieron leer los perfiles de AWS. {error}")
            return None
        if profile not in options:
            profile = "default" if "default" in options else next(iter(options), None)
        if show_selector and options:
            profile = st.selectbox(
                "Perfil de AWS", options, index=options.index(profile),
                key="aws_profile_selector", on_change=_clear_aws_context,
            )

    context = state.get("aws_context")
    if context is not None and context.profile == profile:
        return context

    state.aws_profile = profile
    state.pop("aws_context", None)
    failed_profile, message = state.get("aws_session_error", (None, None))
    if message is None or failed_profile != profile:
        try:
            context = resolve_account(profile)
        except (BotoCoreError, ClientError) as error:
            message = f"No se pudo validar la sesión de AWS. {error}"
            state.aws_session_error = profile, message
        else:
            state.pop("aws_session_error", None)
            state.aws_context = context
            return context

    _show_check_error(message)
    return None


def _clear_aws_context() -> None:
    st.session_state.pop("aws_context", None)


def _show_check_error(message: str) -> None:
    st.error(message)
    if st.button("Volver a comprobar la sesión"):
        st.session_state.pop("aws_session_error", None)
        st.rerun()


def active_account(*, show_selector: bool = False) -> AccountContext:
    context = check_account(show_selector=show_selector)
    if context is None:
        st.stop()
    return context
