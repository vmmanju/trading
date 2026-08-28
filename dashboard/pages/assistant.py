import os
import pandas as pd
import plotly.graph_objects as go
import streamlit as st


def render_chadi_mode() -> None:
    st.title("📱 chADi WhatsApp Bot Settings")
    st.markdown(
        "Manage your WhatsApp alerting rules and API keys directly from the chADi dashboard below."
    )

    if os.environ.get("K_SERVICE"):
        chadi_url = "https://chadi.jooju.in/chadi/"
    else:
        chadi_url = "http://localhost:5174"

    st.components.v1.iframe(chadi_url, height=850, scrolling=True)

    with st.expander("🧪 Developer Testing: Dummy Trade Alert"):
        st.write(
            "Click the button below to simulate a trade execution and test your WhatsApp notification integration via your custom chADi Gateway."
        )
        if st.button("Trigger Dummy Trade Alert"):
            import time

            from services.notifier import send_whatsapp_message

            st.info("Simulating algorithmic trade execution...")
            time.sleep(1)
            msg = "🚨 *Trade Alert (DUMMY)*\n\n*Action:* BUY 100 shares of AAPL\n*Price:* $185.50\n*Strategy:* Momentum Breakout\n*Risk:* 1.2%"
            success = send_whatsapp_message(msg)
            if success:
                st.success(
                    "Dummy trade executed and WhatsApp message successfully queued in chADi!"
                )
            else:
                st.error(
                    "Failed to route WhatsApp message. Ensure `CHADI_API_KEY` and `USER_PHONE_NUMBER` are configured in your `.env` file."
                )


def render_assistant_mode() -> None:
    st.header("🤖 AI Assistant (V3 - Live Data Patch)")
    st.markdown(
        "Ask natural language questions about the engine, your portfolios, or stock recommendations."
    )

    if "assistant_pending_prompt" not in st.session_state:
        st.session_state.assistant_pending_prompt = None

    from app.assistant.llm_engine import GEMINI_MODEL, _ensure_model

    with st.expander("🌐 Engine Connectivity Status"):
        st.code(f"LLM Backend: Gemini API ({GEMINI_MODEL})")
        if _ensure_model():
            st.success(f"✅ Gemini API is reachable — model `{GEMINI_MODEL}` ready")
        else:
            st.error("❌ Gemini API is not reachable. Check that GEMINI_API_KEY is set.")

    if "assistant_messages" not in st.session_state:
        st.session_state.assistant_messages = []

    for msg in st.session_state.assistant_messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("details"):
                with st.expander("🛠️ Diagnostics & Factors Used"):
                    st.json(msg["details"])

    pending_prompt = st.session_state.pop("assistant_pending_prompt", None)
    chat_prompt = st.chat_input("Ask me about TCS, hybrid portfolios, or overfitting...")
    prompt = chat_prompt or pending_prompt

    if prompt:
        st.session_state.assistant_messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Analyzing engine data..."):
                from app.assistant.assistant import process_query
                from app.assistant.schemas import AssistantRequest

                req = AssistantRequest(user_query=prompt)
                res = process_query(req)

                symbol_debug = res.raw_outputs.get("get_stock_summary", {}).get("symbol", "N/A")
                if symbol_debug == "N/A":
                    symbol_debug = res.raw_outputs.get("get_stop_loss", {}).get("symbol", "N/A")

                response_text = f"**Intent:** {res.intent} | **Symbol Detected:** {symbol_debug}\n\n**Analysis:**\n{res.explanation}"
                st.markdown(response_text)

                pm_data = res.raw_outputs.get("get_price_movement", {})
                if pm_data and "history" in pm_data:
                    df_chart = pd.DataFrame(pm_data["history"])
                    df_chart["date"] = pd.to_datetime(df_chart["date"])

                    fig = go.Figure()
                    fig.add_trace(
                        go.Scatter(
                            x=df_chart["date"],
                            y=df_chart["close"],
                            mode="lines",
                            name=pm_data.get("symbol", "Price"),
                            line=dict(color="#00d4ff", width=2),
                        )
                    )
                    fig.update_layout(
                        title=f"Price Movement: {pm_data.get('symbol')}",
                        xaxis_title="Date",
                        yaxis_title="Price",
                        template="plotly_dark",
                        height=400,
                        margin=dict(l=20, r=20, t=40, b=20),
                    )
                    st.plotly_chart(fig, use_container_width=True)

                details = {"functions_called": res.functions_called, "raw_outputs": res.raw_outputs}
                with st.expander("🛠️ Diagnostics & Factors Used"):
                    st.json(details)

        st.session_state.assistant_messages.append(
            {"role": "assistant", "content": response_text, "details": details}
        )
