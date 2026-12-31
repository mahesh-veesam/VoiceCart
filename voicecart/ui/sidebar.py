"""Preferences, order management and optional feedback for the current account."""

import logging
import re

import streamlit as st

from voicecart.repositories.ports import ShopperRepository
from voicecart.services.firebase_auth_service import FirebaseAuthError, FirebaseAuthService

logger = logging.getLogger(__name__)


def clear_history(repository: ShopperRepository, user_id: str) -> None:
    # One scoped delete. A failed delete must leave history visible and retryable.
    try:
        repository.clear_chat_history(user_id)
    except Exception as error:
        logger.warning("voicecart_stage=clear_chat_history error_type=%s", type(error).__name__)
        st.session_state.history_clear_failed = True
    else:
        st.session_state.speech_audio = ""
        st.session_state.speech_id += 1


def render_sidebar(
    account: dict, firebase_auth: FirebaseAuthService, repository: ShopperRepository,
    language: str, products: list[dict],
) -> tuple[float, bool]:
    user_id = account["uid"]
    with st.sidebar:
        if account["role"] == "admin":
            with st.expander("Admin overview"):
                try:
                    firebase_users = firebase_auth.list_users(account)
                    users_metric, orders_metric = st.columns(2)
                    users_metric.metric("Accounts shown", len(firebase_users))
                    orders_metric.metric("Confirmed orders", repository.count_confirmed_orders())
                    st.dataframe(firebase_users, hide_index=True, width="stretch")
                except FirebaseAuthError as error:
                    st.warning(str(error))

        st.header("Your settings")
        speech_speed = st.select_slider(
            "Voice speed",
            options=(0.9, 1.0, 1.1, 1.2, 1.3, 1.4),
            value=1.2,
            format_func=lambda speed: f"{speed:.1f}×",
            help="Adjust how quickly the spoken greeting and replies play.",
        )
        preferences = repository.get_preferences(user_id)
        with st.form(f"preferences-{user_id}"):
            address = st.text_input("Delivery address", value=preferences["address"], placeholder="For example: Hyderabad, Telangana")
            payment_method = st.selectbox(
                "Payment method", ("UPI", "Cash on Delivery"),
                index=0 if preferences["payment_method"] in {"UPI", "Mock UPI"} else 1,
            )
            updates = st.checkbox("Show delivery updates", value=bool(preferences["delivery_updates"]))
            st.caption("Updates appear in this app only; no messages are sent outside VoiceCart.")
            if st.form_submit_button("Save preferences"):
                repository.save_preferences(user_id, updates, address, payment_method)
                st.success("Preferences saved.")
                preferences = repository.get_preferences(user_id)

        st.button("Clear chat history", on_click=clear_history, args=(repository, user_id))
        if st.session_state.pop("history_clear_failed", False):
            st.warning("Chat history could not be cleared. Please try again.")
        render_orders(repository, user_id, language, products, preferences)
        render_feedback(repository, user_id)
    return speech_speed, bool(preferences["delivery_updates"])


def render_orders(
    repository: ShopperRepository, user_id: str, language: str, products: list[dict], preferences: dict,
) -> None:
    st.divider()
    st.subheader("Your orders")
    orders = repository.list_orders(user_id)
    if orders:
        order_products = {item["product_id"]: item for item in products}
        for order in orders:
            product = order_products.get(str(order.get("product_id", "")), {})
            product_id = str(order.get("product_id", ""))
            readable_product_id = re.sub(r"[-_]\d+$", "", product_id).replace("-", " ").replace("_", " ").title()
            product_name_key = {"te": "name_te", "hi": "name_hi"}.get(language, "name")
            product_name = product.get(product_name_key) or order.get("product_name") or product.get("name") or readable_product_id or "Unknown product"
            quantity = int(order.get("quantity", 1))
            order_col, delete_col = st.columns([4, 1])
            order_col.caption(
                f"{order['order_id']} · {product_name} × {quantity} · ₹{order['total_inr']} · {order['delivery_status']}"
            )
            if delete_col.button(
                ":material/delete:",
                help="Delete this order",
                key=f"delete-demo-order-{order['order_id']}",
            ):
                st.session_state.confirm_delete_demo_order_id = order["order_id"]
                st.rerun()
            with st.expander(f"Order details · {order['order_id']}"):
                image_url = product.get("image_url")
                if image_url:
                    st.image(image_url, alt=product_name, width=150)
                st.write(f"**Product:** {product_name}")
                st.write(f"**Quantity:** {quantity}")
                quote = repository.get_quote(order["quote_id"], user_id)
                if quote:
                    st.write(f"**Unit price:** ₹{quote['unit_price_inr']}")
                    st.write(f"**Payment:** {quote['payment_method']}")
                    st.write(f"**Delivery address:** {quote['address']}")
                st.write(f"**Order total:** ₹{order['total_inr']}")
                st.write(f"**Delivery status:** {order['delivery_status'].title()}")
                st.caption(f"Placed: {order['created_at']}")
            if st.session_state.confirm_delete_demo_order_id == order["order_id"]:
                st.warning(f"Delete order {order['order_id']} and its linked return and quote details? Chat history and preferences stay saved.")
                confirm_col, cancel_col = st.columns(2)
                if confirm_col.button("Confirm delete", type="primary", key=f"confirm-delete-demo-order-{order['order_id']}"):
                    deleted = repository.delete_demo_order_detail(user_id, order["order_id"])
                    st.session_state.confirm_delete_demo_order_id = ""
                    st.session_state.demo_order_delete_notice = (
                        f"Deleted order {order['order_id']} and its related records."
                        if deleted else "That order was already deleted."
                    )
                    st.rerun()
                if cancel_col.button("Cancel", key=f"cancel-delete-demo-order-{order['order_id']}"):
                    st.session_state.confirm_delete_demo_order_id = ""
                    st.rerun()
        if preferences["delivery_updates"] and st.button("Check order update"):
            latest = orders[0]
            st.success(f"Order update for {latest['order_id']}: {latest['delivery_status']}.")
    else:
        st.caption("No orders yet.")

    if st.session_state.demo_order_delete_notice:
        st.success(st.session_state.demo_order_delete_notice)
        st.session_state.demo_order_delete_notice = ""



def render_feedback(repository: ShopperRepository, user_id: str) -> None:
    st.divider()
    with st.expander("Share optional feedback"):
        consent = st.checkbox("I agree to save this feedback", key="feedback_consent")
        rating = st.slider("Rating", 1, 5, 5, key="feedback_rating")
        comment = st.text_area("Comment", key="feedback_comment")
        if st.button("Submit feedback", disabled=not consent):
            repository.save_feedback(user_id, rating, comment.strip())
            st.success("Thank you. Your feedback has been saved.")
