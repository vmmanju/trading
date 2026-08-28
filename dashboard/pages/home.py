import streamlit as st


def render_home_mode() -> None:
    """Home Mode: Introduction to the AI Stock Engine and its features."""
    st.title("🏡 Introduction to AI Stock Engine")
    st.markdown("---")

    st.markdown("""
    Welcome to the **AI Stock Engine**, a comprehensive platform for building, analyzing, and backtesting 
    quantitative equity portfolios on the Indian Stock Market (NSE).

    Use the sidebar on the left to navigate between different tools and configure global parameters that affect your analysis.
    
    ### 🧭 Modes Overview
    
    - **Home**: This introductory page.
    - **Portfolio Mode**: Build and manage your own custom portfolio. You can select specific stocks, adjust their weights, test Stop-Loss thresholds, and analyze their historical performance.
    - **Portfolio Comparison**: The interactive Lab environment. Pit multiple user-created portfolios or system strategies against each other to compare their metrics natively.
    - **Assistant**: Natural language AI agent ready to analyze your existing strategies, give automated market breakdowns, and answer complex financial queries dynamically using LLMs.

    ---

    ### ⚙️ Global Parameters Guide
    
    The settings in the sidebar globally dictate how the data engine builds and evaluates portfolios:

    - **Start/End Date**: The historical window for backtesting and analysis.
    - **Strategy**: The default capital allocation method used when building portfolios natively.
    - **Regime Strategy**: Defines market adaptability:
        - *Static*: Weights remain fixed through the period.
        - *Volatility Targeting*: Dynamically scales portfolio leverage/cash to target a specific volatility level (e.g., 15%).
        - *Regime Adaptive*: Advanced machine learning model that dynamically adjusts factor exposures based on the current market environment (bull, bear, volatile).
    - **Risk Profile**: Affects optimization constraints logic (Low = conservative bounds, High = aggressive growth chasing).
    - **Top N**: The maximum number of top-ranked stocks the engine will select from the universe.
    
    **To get started, expand the sidebar on the left and select 'Portfolio Mode' or 'Assistant'!**
    
    ---

    ### 🧠 Options Prediction Engine Accuracy (Reference)
    
    *This reference table documents the rigorously backtested accuracy and cumulative returns for the T & T+1 Options Prediction models. It dictates the optimal engine configuration per index and direction (as of the August 2026 Walk-Forward evaluation) and remains static unless new experiments mathematically prove a regime change.*

    | Index | Trade Direction | 🏆 Optimal Model Choice | Win Rate | Cumulative Return | Logic / Rationale |
    | :--- | :---: | :--- | :---: | :---: | :--- |
    | **NSE Midcap** | **CALL** | **Next-Day Gap ML** | **69.1%** | **+30.2%** | Unquestionable dominator. The Midcap overnight gap is highly predictable by the Bayesian GBT engine. |
    | NSE Midcap | **PUT** | **Same-Day Math Baseline** | 46.3% | +4.8% | The ML models avoid shorting Midcap gaps completely. The intraday Math baseline is the only engine capturing a positive return here. |
    | **SENSEX** | **CALL** | **Next-Day Gap ML** | 55.5% | +5.5% | Consistent edge predicting Sensex morning gap-ups vs. the intraday models which struggle with afternoon fake-outs. |
    | SENSEX | **PUT** | **Same-Day ML Engine** | **62.9%** | **+5.7%** | The standout scenario for our Same-Day ML model. It is exceptionally accurate at identifying intraday Sensex breakdowns. |
    | **Bank Nifty** | **CALL** | **Next-Day Gap ML** | 55.1% | +6.0% | Captures the overnight momentum effectively. (Same-day models resulted in negative returns for Bank Nifty Calls). |
    | Bank Nifty | **PUT** | **Same-Day Math Baseline** | 58.8% | +2.9% | The Math baseline provides a much higher win-rate (58.8% vs 47.6%) with less churn than the ML equivalent. |
    | **Nifty 50** | **CALL** | **Next-Day Gap ML** | 55.7% | +12.2% | Very solid +12% return catching the Nifty 50 gap momentum. |
    | Nifty 50 | **PUT** | **Same-Day Math Baseline** | 60.0% | +2.5% | ML models underperformed on Nifty short signals, making the strict Math baseline the safest approach. |
    | **Finnifty** | **CALL** | **Same-Day Math Baseline** | 66.7% | +2.6% | **Exception:** Finnifty gaps are notoriously noisy (Next-Day ML yielded -3%). Trade Finnifty strictly intraday! |
    | Finnifty | **PUT** | **Same-Day Math Baseline** | **77.8%** | **+6.9%** | The highest win-rate in the entire intraday suite. Finnifty intraday shorting is highly predictable. |
    """)

