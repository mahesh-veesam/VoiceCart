"""Storefront controls and product cards shared by typed and voice users."""

import html

import streamlit as st

from voicecart.domain.languages import LANGUAGE_LABELS
from voicecart.ui.copy import CATEGORY_NAMES, ui_text


def render_header() -> str:
    pending_language_choice = st.session_state.pop("voice_language_choice_pending", None)
    if pending_language_choice:
        st.session_state["storefront-language"] = LANGUAGE_LABELS.get(pending_language_choice, LANGUAGE_LABELS["en"])
    language = next(
        (code for code, label in LANGUAGE_LABELS.items() if label == st.session_state.get("storefront-language", LANGUAGE_LABELS["en"])),
        "en",
    )

    with st.container(key="storefront-header"):
        brand_col, search_col, language_col, theme_col = st.columns([1.2, 5, 1.3, 1.1], vertical_alignment="center")
        with brand_col:
            st.markdown('<div class="store-brand" style="font-size:1.08rem">🛍️ VoiceCart</div>', unsafe_allow_html=True)
        with search_col:
            with st.form("storefront-search", border=False):
                search_input, search_button = st.columns([6, 1], vertical_alignment="center")
                search_text = search_input.text_input(
                    "Search products",
                    placeholder=ui_text(language, "search"),
                    label_visibility="collapsed",
                    key="storefront-search-input",
                )
                if search_button.form_submit_button(" ", type="primary", icon=":material/search:", width="stretch"):
                    st.session_state.store_query = search_text.strip()
        with language_col:
            language_label = st.selectbox(
                "Language / భాష",
                tuple(LANGUAGE_LABELS.values()),
                label_visibility="collapsed",
                key="storefront-language",
                help=ui_text(language, "language_help"),
            )
        with theme_col:
            st.toggle("Dark", value=st.session_state.get("dark_mode", False), key="dark_mode")
    language = next(code for code, label in LANGUAGE_LABELS.items() if label == language_label)
    language_change_notice = st.session_state.pop("voice_language_change_notice", None)
    if language_change_notice:
        st.toast(language_change_notice)
    if "voice_language" not in st.session_state:
        st.session_state.voice_language = language
    elif st.session_state.voice_language != language:
        st.session_state.voice_language = language
        st.session_state.greeting_id += 1
    banner_text = {
        "en": ("Shopping made easy, in your language", "Browse the catalog or ask VoiceCart to find, compare, or help with an order."),
        "te": ("మీ భాషలో సులభమైన షాపింగ్", "కేటలాగ్ చూడండి లేదా ఉత్పత్తులు వెతకడం, పోల్చడం, ఆర్డర్ సహాయం కోసం వాయిస్ కార్ట్‌ను అడగండి."),
        "hi": ("अपनी भाषा में आसान खरीदारी", "कैटलॉग देखें या उत्पाद खोजने, तुलना करने और ऑर्डर में मदद के लिए VoiceCart से पूछें।"),
    }[language]
    st.markdown(
        f'<div class="store-banner"><h2>{html.escape(banner_text[0])}</h2>'
        f'<p>{html.escape(banner_text[1])}</p></div>',
        unsafe_allow_html=True,
    )
    return language


def render_catalog(products: list[dict], language: str) -> str | None:
    with st.container(key="storefront-catalog"):
        categories = ["All"] + sorted({item.get("category", "Other") for item in products})
        if st.session_state.store_category not in categories:
            st.session_state.store_category = "All"
        translated_categories = CATEGORY_NAMES.get(language, {})
        category_labels = {category: translated_categories.get(category, category) for category in categories}
        category_labels["All"] = ui_text(language, "all")
        category_column, suggestion_column = st.columns([4, 1.6], vertical_alignment="bottom")
        selected_category_label = category_column.pills(
            ui_text(language, "browse"),
            list(category_labels.values()),
            selection_mode="single",
            default=category_labels[st.session_state.store_category],
            key=f"storefront-category-{language}",
        )
        category_codes = {label: code for code, label in category_labels.items()}
        st.session_state.store_category = category_codes.get(selected_category_label, "All")
        suggestion_label, suggestion_request = {
            "en": ("Picks for you", "Recommend products for me"),
            "te": ("మీ కోసం సూచనలు", "నాకు ఉత్పత్తులు సూచించండి"),
            "hi": ("आपके लिए सुझाव", "मेरे लिए उत्पाद सुझाएँ"),
        }[language]
        suggest_products = suggestion_column.button(
            suggestion_label, icon=":material/auto_awesome:", width="stretch", disabled=st.session_state.voice_processing,
        )

        visible_products = list(products)
        if st.session_state.store_query:
            query = st.session_state.store_query.casefold()
            visible_products = [
                item for item in visible_products
                if query in " ".join(str(value) for value in (
                    item.get("name", ""), item.get("name_te", ""), item.get("name_hi", ""), item.get("category", ""),
                    translated_categories.get(item.get("category", ""), ""),
                    item.get("brand", ""), item.get("description", ""), *item.get("tags", []),
                )).casefold()
            ]
        if st.session_state.store_category != "All":
            visible_products = [item for item in visible_products if item.get("category", "Other") == st.session_state.store_category]

        sort_row = st.columns([4, 1.4, 1.2], vertical_alignment="bottom")
        with sort_row[0]:
            heading = ui_text(language, "popular") if not st.session_state.store_query else ui_text(language, "results", query=st.session_state.store_query)
            st.subheader(heading)
        with sort_row[1]:
            sort_labels = {
                "recommended": ui_text(language, "recommended"),
                "price_low": ui_text(language, "price_low"),
                "price_high": ui_text(language, "price_high"),
                "top_rated": ui_text(language, "top_rated"),
            }
            selected_sort = st.selectbox(
                ui_text(language, "sort"),
                tuple(sort_labels.values()),
                label_visibility="collapsed",
                key=f"storefront-sort-{language}",
            )
            sort_by = {label: key for key, label in sort_labels.items()}[selected_sort]
        with sort_row[2]:
            st.caption(ui_text(language, "items", count=len(visible_products)))

        if sort_by == "price_low":
            visible_products.sort(key=lambda item: item.get("price_inr", 0))
        elif sort_by == "price_high":
            visible_products.sort(key=lambda item: item.get("price_inr", 0), reverse=True)
        elif sort_by == "top_rated":
            visible_products.sort(key=lambda item: item.get("rating") or 0, reverse=True)

        if visible_products:
            products_to_render = visible_products[: st.session_state.product_limit]
            for row_start in range(0, len(products_to_render), 4):
                card_columns = st.columns(4, gap="medium")
                for column, item in zip(card_columns, products_to_render[row_start:row_start + 4]):
                    with column:
                        with st.container(border=True, key=f"product-card-{item['product_id']}"):
                            image_url = item.get("image_url")
                            if image_url:
                                try:
                                    st.image(image_url, alt=item.get("name", "Product"), width="stretch")
                                except Exception:
                                    st.caption(ui_text(language, "image_unavailable"))
                            product_name_key = {"te": "name_te", "hi": "name_hi"}.get(language, "name")
                            product_name = item.get(product_name_key) or item["name"]
                            st.markdown(
                                f'<div class="vc-product-title" title="{html.escape(product_name, quote=True)}">{html.escape(product_name)}</div>',
                                unsafe_allow_html=True,
                            )
                            st.markdown(
                                f'<div class="vc-product-category">{html.escape(category_labels.get(item.get("category", "Other"), item.get("category", "Everyday essentials")))}</div>',
                                unsafe_allow_html=True,
                            )
                            price = item.get("price_inr", 0)
                            st.markdown(f'<div class="vc-product-price">₹{price:,.0f}</div>', unsafe_allow_html=True)
                            rating = item.get("rating")
                            delivery = item.get("delivery_days")
                            details = []
                            if rating is not None:
                                details.append(f"⭐ {rating:.1f}")
                            if delivery is not None:
                                details.append(ui_text(language, "delivery", days=delivery))
                            st.markdown(
                                f'<div class="vc-product-meta">{html.escape("  ·  ".join(details) if details else ui_text(language, "product_details"))}</div>',
                                unsafe_allow_html=True,
                            )
                            if st.button(ui_text(language, "ask_voicecart"), key=f"ask-product-{item['product_id']}", width="stretch"):
                                st.session_state.pending_voice_request = (
                                    f"{product_name} के बारे में बताएं" if language == "hi"
                                    else f"Tell me about {product_name}"
                                )
                                st.session_state.voice_processing = True
                                st.rerun()
            if len(visible_products) > st.session_state.product_limit:
                if st.button(ui_text(language, "show_more"), icon=":material/expand_more:"):
                    st.session_state.product_limit += 12
                    st.rerun()
        else:
            st.info(ui_text(language, "no_results"))

        st.caption(ui_text(language, "disclaimer"))
    return suggestion_request if suggest_products else None
