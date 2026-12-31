"""Shared storefront styles."""

import streamlit as st


def apply_theme() -> None:
    st.markdown(
        """
        <style>
          .block-container { padding-top: 6rem; padding-bottom: 6rem; max-width: 1560px; }
          .stApp, [data-testid="stAppViewContainer"] { transition: background-color .2s ease, color .2s ease; }
          .st-key-storefront-header { position: fixed !important; top: 3.75rem !important; left: max(5rem, calc((100vw - 1560px) / 2)) !important; right: 1rem !important; width: auto !important; box-sizing: border-box !important; z-index: 999 !important; padding: .7rem .85rem .35rem; border-bottom: 1px solid var(--vc-border); background: var(--vc-header); backdrop-filter: blur(14px); }
          .st-key-storefront-header [data-testid="stColumn"] { min-width: 0 !important; }
          body:has([data-testid="stSidebar"][aria-expanded="true"]) .st-key-storefront-header { left: 22rem !important; }
          .store-banner { background: linear-gradient(110deg,var(--vc-hero-a),var(--vc-hero-b) 64%,var(--vc-hero-c)); border: 1px solid var(--vc-border); border-radius: 18px; padding: 1rem 1.4rem; margin: .45rem 0 .9rem; }
          .store-banner h2 { color: var(--vc-text); margin: 0 0 .25rem; font-size: 1.55rem; }
          .store-banner p { color: var(--vc-muted); margin: 0; }
          .store-brand { font-weight: 850; color: var(--vc-brand); letter-spacing: -.04em; white-space: nowrap; }
          .st-key-storefront-catalog { width: 84% !important; }
          .st-key-storefront-catalog [class*="st-key-product-card-"] { height: 100%; }
          .st-key-storefront-catalog [class*="st-key-product-card-"] [data-testid="stVerticalBlockBorderWrapper"] { height: 100%; min-height: 455px; }
          .st-key-storefront-catalog [class*="st-key-product-card-"] [data-testid="stVerticalBlock"] { min-height: 423px; }
          .st-key-storefront-catalog [class*="st-key-product-card-"] [data-testid="stImage"] { height: 176px; display:flex; align-items:center; justify-content:center; overflow:hidden; border-radius:12px; background:var(--vc-panel); }
          .st-key-storefront-catalog [class*="st-key-product-card-"] [data-testid="stImage"] img { height:176px !important; width:100% !important; object-fit:contain !important; }
          .vc-product-title { height:4.35em; line-height:1.45em; overflow:hidden; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; font-weight:700; }
          .vc-product-category { min-height:1.45em; color:var(--vc-muted); font-size:.84rem; }
          .vc-product-price { min-height:1.5em; margin:.55rem 0 .25rem; font-size:1.3rem; font-weight:800; color:var(--vc-text); }
          .vc-product-meta { min-height:1.5em; margin-bottom:.5rem; color:var(--vc-muted); font-size:.86rem; }
          .st-key-storefront-catalog [class*="st-key-product-card-"] button { min-height:2.4rem; }
          .st-key-storefront-catalog [data-testid="stHorizontalBlock"]:has([class*="st-key-product-card-"]) { align-items:stretch; }
          .st-key-voicecart-floating-assistant { position: fixed !important; right: 1.2rem !important; bottom: 7.1rem !important; z-index: 1000 !important; width: 152px !important; padding: .45rem .55rem .2rem; border: 1px solid var(--vc-border); border-radius: 20px; background: var(--vc-panel); box-shadow: 0 10px 32px #0002; }
          .st-key-voicecart-floating-assistant [data-testid="stVerticalBlock"] { gap: .25rem; }
          .st-key-voicecart-floating-assistant h3 { font-size: .95rem; margin: .1rem 0 0; text-align: center; }
          .st-key-voicecart-floating-assistant [data-testid="stCaptionContainer"] { text-align: center; }
          [data-testid="stBottom"], [data-testid="stBottomBlockContainer"],
          [data-testid="stChatInput"], [data-testid="stChatInput"] > div,
          [data-testid="stChatInput"] form, .stChatFloatingInputContainer {
            z-index: 950; background:var(--vc-page) !important; border-color:var(--vc-border) !important; box-shadow:none !important;
          }
          [data-testid="stBottomBlockContainer"], [data-testid="stBottom"] { background: var(--vc-page) !important; }
          @media (max-width: 760px) {
            .block-container { padding-top: 9rem; }
            .st-key-storefront-catalog { width: 100% !important; }
            .st-key-storefront-header > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] { display:grid !important; grid-template-columns:minmax(5.5rem, .8fr) minmax(0, 2fr); gap:.25rem .55rem; }
            .st-key-storefront-header [data-testid="stColumn"] { width:auto !important; min-width:0 !important; flex:none !important; }
            .st-key-storefront-catalog [class*="st-key-product-card-"] [data-testid="stVerticalBlockBorderWrapper"] { min-height: 455px; }
            .st-key-storefront-catalog [class*="st-key-product-card-"] [data-testid="stVerticalBlock"] { min-height: 423px; }
            .st-key-storefront-catalog [class*="st-key-product-card-"] [data-testid="stImage"],
            .st-key-storefront-catalog [class*="st-key-product-card-"] [data-testid="stImage"] img { height:138px !important; }
            .st-key-storefront-catalog [data-testid="stHorizontalBlock"]:has([class*="st-key-product-card-"]) { display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)); gap:.75rem; }
            .st-key-storefront-catalog [data-testid="stHorizontalBlock"]:has([class*="st-key-product-card-"]) > [data-testid="stColumn"] { width:auto !important; min-width:0 !important; flex:none !important; }
            .st-key-storefront-header { top: 3.75rem !important; left: .5rem !important; right: .5rem !important; padding-right: .35rem; padding-left: .35rem; }
            .store-brand { font-size: 1.05rem !important; }
            .st-key-voicecart-floating-assistant { left: .5rem !important; right: .5rem !important; bottom: 7.2rem !important; width: auto !important; padding: .15rem .35rem !important; border-radius: 16px; }
            .st-key-voicecart-floating-assistant h3,
            .st-key-voicecart-floating-assistant [data-testid="stCaptionContainer"] { display: none !important; }
            .st-key-voicecart-floating-assistant [data-testid="stVerticalBlock"] { gap: 0 !important; }
            .st-key-voicecart-microphone { height: 108px !important; overflow: visible !important; }
            .st-key-voicecart-microphone > .stBidiComponent { width: 138.9% !important; margin-left: -19.45% !important; transform: scale(.72); transform-origin: top center; }
            .store-banner { padding: .8rem 1rem; }
            .store-banner h2 { font-size: 1.25rem; }
          }
        </style>
        """,
        unsafe_allow_html=True,
    )

    dark_mode = st.session_state.get("dark_mode", False)
    if dark_mode:
        theme_vars = """
          --vc-page:#101820; --vc-panel:#17232d; --vc-header:rgba(16,24,32,.94);
          --vc-text:#edf2f5; --vc-muted:#aab7c2; --vc-border:#34434f; --vc-brand:#8de0c1;
          --vc-hero-a:#263224; --vc-hero-b:#17232d; --vc-hero-c:#17332f;
        """
    else:
        theme_vars = """
          --vc-page:#f4f6f5; --vc-panel:#ffffff; --vc-header:rgba(255,255,255,.94);
          --vc-text:#17212b; --vc-muted:#586872; --vc-border:#e2e8e7; --vc-brand:#123b35;
          --vc-hero-a:#fff5df; --vc-hero-b:#ffffff; --vc-hero-c:#e8f4ef;
        """
    st.markdown(
        f"""<style>
        :root {{ {theme_vars} }}
        .stApp, [data-testid="stAppViewContainer"] {{ background:var(--vc-page); color:var(--vc-text); }}
        [data-testid="stHeader"] {{ background:var(--vc-header); }}
        [data-testid="stSidebar"] {{ background:var(--vc-panel); }}
        .stApp p, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp h4 {{ color:var(--vc-text); }}
        .stApp [data-testid="stCaptionContainer"] {{ color:var(--vc-muted); }}
        .stApp [data-testid="stVerticalBlockBorderWrapper"] {{ border-color:var(--vc-border); }}
        .st-key-account-card [data-testid="stExpander"] {{ background:color-mix(in srgb,var(--vc-panel) 88%,var(--vc-text) 12%); border:1px solid var(--vc-border); border-radius:22px; padding:.2rem 1rem; margin:.25rem 0 1rem; box-shadow:0 8px 24px #0000000d; }}
        .st-key-account-card [data-testid="stExpander"] details {{ border:0; }}
        .st-key-account-card [data-testid="stExpander"] summary,
        .st-key-account-card [data-testid="stExpander"] summary:hover,
        .st-key-account-card [data-testid="stExpander"] summary:focus,
        .st-key-account-card [data-testid="stExpander"] summary:active {{ min-height:2.8rem; font-weight:750; color:var(--vc-text) !important; text-decoration:none !important; }}
        .st-key-account-card [data-testid="stExpander"] summary,
        .st-key-account-card [data-testid="stExpander"] summary * {{ background:transparent !important; box-shadow:none !important; }}
        .st-key-account-card [data-testid="stExpander"] [data-testid="stCaptionContainer"] {{ opacity:.9; }}
        .stApp input, .stApp textarea, .stApp [data-baseweb="select"] > div,
        .stApp button:not([data-testid="stBaseButton-primary"]) {{ background-color:var(--vc-panel); color:var(--vc-text); border-color:var(--vc-border); }}
        .stApp input::placeholder, .stApp textarea::placeholder {{ color:var(--vc-muted); opacity:.8; }}
        .st-key-voicecart-floating-assistant {{ background:var(--vc-panel); }}
        </style>""",
        unsafe_allow_html=True,
    )
