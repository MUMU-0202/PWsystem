from __future__ import annotations

try:
    import streamlit as st
except ModuleNotFoundError:  # pragma: no cover - exercised indirectly in tests
    class _StreamlitStub:
        def markdown(self, *_args, **_kwargs) -> None:
            raise ModuleNotFoundError("streamlit is required to inject the case file theme")

    st = _StreamlitStub()


def build_case_file_css() -> str:
    return """
    <style>
    .pw-shell {
        background: linear-gradient(180deg, #f8f4ea 0%, #efe6d3 100%);
        border: 1px solid #c7b691;
        border-radius: 18px;
        box-shadow: 0 12px 30px rgba(74, 52, 24, 0.08);
        padding: 1.25rem;
    }

    .pw-section-title {
        color: #4f3b1f;
        font-size: 0.95rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
    }

    .pw-queue-card,
    .pw-case-card {
        background: rgba(255, 251, 243, 0.92);
        border: 1px solid #d4c3a3;
        border-radius: 14px;
        padding: 1rem;
    }

    .pw-chip {
        background: #d8c39b;
        border-radius: 999px;
        color: #3b2c18;
        display: inline-block;
        font-size: 0.78rem;
        font-weight: 600;
        padding: 0.18rem 0.6rem;
    }

    .pw-muted {
        color: #7b6a52;
    }
    </style>
    """


def inject_case_file_theme() -> None:
    st.markdown(build_case_file_css(), unsafe_allow_html=True)
