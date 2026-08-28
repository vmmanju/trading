"""
Three-stage intent parsing pipeline for the Portfolio Analyzer Assistant.

  Stage 1 (Prompt 1): Intent Extraction  — Parse query into structured JSON
  Stage 2 (Prompt 2): Engine Selection   — Map parsed JSON to engine function
  Stage 3 (Prompt 3): Response Formatter — Format engine result naturally
"""

import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# ── Word-to-Number mapping ────────────────────────────────────────────────────

WORD_NUMBERS = {
    "zero": 0,
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "twenty-five": 25,
    "thirty": 30,
    "fifty": 50,
    "hundred": 100,
}

# Regex alternation matching any word-number or digit sequence.
# Sorted longest-first so "twenty-five" matches before "twenty".
_WORD_NUM_ALT = "|".join(sorted(WORD_NUMBERS.keys(), key=len, reverse=True))
_WORD_NUM_PATTERN = rf"(?:{_WORD_NUM_ALT}|\d+)"


def _parse_number(text: str) -> int | None:
    """Convert a word-number or digit string to int."""
    text = text.strip().lower()
    if text.isdigit():
        return int(text)
    return WORD_NUMBERS.get(text)


# ── Stock-symbol stop words ───────────────────────────────────────────────────

SYMBOL_STOP_WORDS = {
    # Question words
    "SHOULD",
    "WHAT",
    "HOW",
    "WHY",
    "WHEN",
    "WHERE",
    "WHICH",
    # Auxiliary / common verbs
    "IS",
    "ARE",
    "CAN",
    "WILL",
    "DO",
    "DOES",
    "DID",
    "HAS",
    "HAVE",
    "HAD",
    "BE",
    "BEEN",
    "BEING",
    "WAS",
    "WERE",
    # Action verbs used in queries
    "BUY",
    "SELL",
    "HOLD",
    "REDUCE",
    "RECOMMEND",
    "GIVE",
    "SHOW",
    "LIST",
    "ANALYZE",
    "EXPLAIN",
    "CHECK",
    "SUGGEST",
    "COMPARE",
    "REVIEW",
    "TELL",
    # Articles / pronouns
    "THE",
    "A",
    "AN",
    "THIS",
    "THAT",
    "MY",
    "ME",
    "ITS",
    "THEIR",
    # Prepositions / conjunctions
    "TO",
    "FROM",
    "IN",
    "WITH",
    "FOR",
    "AND",
    "OR",
    "OF",
    "AT",
    "BY",
    "ON",
    "ABOUT",
    "BASED",
    # Domain-specific common words
    "NS",
    "STOCK",
    "STOCKS",
    "INFO",
    "RESEARCH",
    "FACTOR",
    "FACTORS",
    "TOP",
    "BEST",
    "EACH",
    "EVERY",
    "ALL",
    "SECTOR",
    "SECTORS",
    "PORTFOLIO",
    "PORTFOLIOS",
    "MARKET",
    "RIGHT",
    "NOW",
    "CURRENTLY",
    "CURRENT",
    "FUNDAMENTALS",
    "PERFORMANCE",
    "RANKING",
    "STABILITY",
    "STABLE",
    "CALIBRATION",
    "CALIBRATE",
    "DRIFT",
    "GOVERNANCE",
    "OVERFITTING",
    "OVERFIT",
    "BIAS",
    "HYBRID",
    "REBALANCE",
    "REBALANCING",
    "PRICE",
    "MOVEMENT",
    "CHART",
    "HISTORY",
    "TREND",
    "AUTOMATIC",
    "OPTIMAL",
    "IDEAL",
    "COUNT",
    "NUMBER",
    "DOWN",
    "DOWNSIDE",
    "RISK",
    "STOP",
    "LOSS",
    "LEVEL",
    "PROFILE",
    "PROFILES",
    "SUGGESTION",
    "ANALYSIS",
    "TABLE",
    "COMPARATIVE",
    "COMPARISON",
    "VS",
    # Financial metrics stop words
    "RATIO",
    "DEBT",
    "EQUITY",
    "ROE",
    "EPS",
    "ROCE",
    "REVENUE",
    "INCOME",
    "PROFIT",
    "SALES",
    "FCF",
    "CASH",
    "FLOW",
    "GROWTH",
    "VALUE",
    "QUALITY",
    "MOMENTUM",
    "PE",
    "PB",
    "DIVIDEND",
    "YIELD",
    # Timeframe words
    "LAST",
    "WEEK",
    "WEEKS",
    "MONTH",
    "MONTHS",
    "YEAR",
    "YEARS",
    "DAY",
    "DAYS",
    "TIME",
    "TIMEFRAME",
    "PERIOD",
    "PRE-MARKET",
    "PREMARKET",
    # Number words
    "ONE",
    "TWO",
    "THREE",
    "FOUR",
    "FIVE",
    "SIX",
    "SEVEN",
    "EIGHT",
    "NINE",
    "TEN",
    "FIRST",
    "SECOND",
    "THIRD",
    "NUM",
    # Comparative / other query noise words
    "COMPARISION",
    "VERSUS",
    "CHARTS",
    "PLOT",
    "PLOTS",
    "GRAPH",
    "GRAPHS",
    "TABLES",
    "SHOWS",
    "DISPLAY",
    "DISPLAYS",
    "LISTS",
    "LOW",
    "HIGH",
    "MODERATE",
    "CRITICAL",
}


def _extract_stock_symbols(query: str) -> list[str]:
    """Extract stock ticker symbols from query text.

    Uses the DB-backed symbol resolver for accurate multi-word company
    name resolution (e.g. 'Power India' → 'POWERINDIA.NS').
    Falls back to regex-based extraction if the resolver returns nothing.
    """
    # Primary path: use the DB-backed resolver which handles
    # multi-word names, aliases, fuzzy matching, etc.
    try:
        from app.assistant.symbol_resolver import extract_and_resolve_symbols

        resolved = extract_and_resolve_symbols(query)
        if resolved:
            return resolved
    except Exception as e:
        logger.warning(f"[IntentParser] Symbol resolver failed: {e} — using regex fallback")

    # Fallback: regex-based extraction (original logic)
    symbols: list[str] = []

    # 1. Explicit .NS symbols
    for m in re.findall(r"\b([A-Z0-9&-]+\.NS)\b", query, re.IGNORECASE):
        symbols.append(m.upper())
    if symbols:
        return symbols

    # 2. ALL-CAPS tokens ≥ 2 chars
    for m in re.findall(r"\b([A-Z]{2,10})\b", query):
        if m not in SYMBOL_STOP_WORDS:
            symbols.append(m)

    # 3. Title-case words (company names like "Reliance", "Infosys")
    if not symbols:
        for m in re.findall(r"\b([A-Z][a-z]{2,})\b", query):
            if m.upper() not in SYMBOL_STOP_WORDS:
                symbols.append(m.upper())

    return symbols


# ── Concept-based Synonym Groups ──────────────────────────────────────────────
# Each key is a semantic concept; values are all word forms and synonyms.
# To add support for a new synonym, just append it to the relevant set.

CONCEPTS: dict[str, set] = {
    "compare": {
        "compare",
        "comparison",
        "comparative",
        "versus",
        "vs",
        "contrast",
        "differentiate",
        "difference",
        "against",
        "side by side",
        "head to head",
        "match up",
        "benchmark",
        "juxtapose",
        "table",
        "comparision",
        "comparisons",
        "comparisions",
    },
    "show": {
        "show",
        "display",
        "list",
        "give",
        "output",
        "print",
        "present",
        "view",
        "get",
        "fetch",
        "find",
        "see",
        "reveal",
        "provide",
        "tell",
        "what",
        "describe",
        "render",
        "exhibit",
        "illustrate",
        "demonstrate",
    },
    "analyze": {
        "analyze",
        "analyse",
        "analysis",
        "research",
        "investigate",
        "study",
        "examine",
        "evaluate",
        "review",
        "assess",
        "deep dive",
        "breakdown",
        "dissect",
        "inspect",
        "audit",
        "factor",
        "fundamentals",
        "fundamental",
    },
    "buy": {
        "buy",
        "purchase",
        "invest",
        "acquire",
        "enter",
        "accumulate",
        "add position",
        "go long",
        "bullish",
    },
    "sell": {
        "sell",
        "exit",
        "dump",
        "dispose",
        "offload",
        "liquidate",
        "short",
        "bearish",
    },
    "hold": {
        "hold",
        "keep",
        "maintain",
        "retain",
        "stay",
        "wait",
    },
    "reduce": {
        "reduce",
        "trim",
        "cut",
        "decrease",
        "lower",
        "partial exit",
        "scale down",
        "lighten",
    },
    "recommend": {
        "recommend",
        "suggest",
        "advise",
        "propose",
        "pick",
        "select",
        "which",
        "should",
    },
    "risk": {
        "risk",
        "stop-loss",
        "stoploss",
        "stop loss",
        "danger",
        "downside",
        "protection",
        "hedge",
        "safety",
        "exposure",
        "volatility",
    },
    "top": {
        "top",
        "best",
        "leading",
        "highest",
        "strongest",
        "premier",
        "elite",
        "rank",
        "ranking",
        "ranked",
        "greatest",
        "finest",
        "outstanding",
        "superior",
        "number one",
        "no 1",
    },
    "sector": {
        "sector",
        "sectors",
        "industry",
        "industries",
        "segment",
        "segments",
        "vertical",
        "verticals",
        "domain",
        "domains",
    },
    "stock": {
        "stock",
        "stocks",
        "share",
        "shares",
        "equity",
        "equities",
        "company",
        "companies",
        "scrip",
        "ticker",
        "counter",
        "counters",
    },
    "portfolio": {
        "portfolio",
        "portfolios",
        "holdings",
        "basket",
        "collection",
        "watchlist",
        "positions",
    },
    "hybrid": {
        "hybrid",
        "auto diversified",
        "auto-diversified",
        "diversified",
        "mixed",
        "blended",
    },
    "governance": {
        "overfitting",
        "governance",
        "bias",
        "quality check",
        "model check",
        "overfit",
        "data leak",
        "leakage",
    },
    "calibration": {
        "calibration",
        "drift",
        "coefficients",
        "recalibration",
        "calibrate",
        "model drift",
        "coefficient",
    },
    "stability": {
        "stability",
        "rolling",
        "turnover",
        "consistency",
        "stable",
        "robust",
        "robustness",
    },
    "rebalance": {
        "rebalance",
        "rebalancing",
        "reallocate",
        "redistribute",
    },
    "emergence": {
        "emergence",
        "emergence movers",
        "breakout movers",
        "breakout stocks",
        "breakouts",
        "emerging",
    },
    "create": {
        "add",
        "create",
        "new",
        "save",
        "make",
        "build",
        "setup",
        "set up",
        "construct",
    },
    "delete": {
        "delete",
        "remove",
        "drop",
        "destroy",
        "clear",
        "erase",
        "discard",
    },
    "price": {
        "price",
        "movement",
        "chart",
        "history",
        "trend",
        "performance",
        "return",
        "returns",
        "trajectory",
    },
    "from": {
        "from",
        "in",
        "per",
        "across",
        "of",
        "within",
        "among",
        "for",
    },
    "each": {
        "each",
        "every",
        "all",
        "per",
    },
    "review": {
        "review",
        "health",
        "status",
        "overview",
        "summary",
        "checkup",
        "report",
    },
    "automatic_n": {
        "how many stocks",
        "automatic n",
        "optimal number",
        "ideal count",
        "right number",
        "how many",
        "choose n",
    },
    "options_prediction": {
        "options prediction",
        "option prediction",
        "options trend",
        "call prediction",
        "put prediction",
        "call or put",
        "call and put",
        "nifty prediction",
        "market prediction",
        "pre-market prediction",
        "premarket prediction",
        "pre market prediction",
        "today's prediction",
        "todays prediction",
        "trading signal",
        "trading signals",
        "options signal",
        "options signals",
        "nse prediction",
        "midcap prediction",
        "call put",
        "predict call",
        "predict put",
    },
}

# Pre-compile regex patterns for each synonym for performance
_CONCEPT_PATTERNS: dict[str, list] = {}


def _compile_concept_patterns():
    """Pre-compile regex patterns for all concepts (called once at import)."""
    for concept, synonyms in CONCEPTS.items():
        patterns = []
        for syn in sorted(synonyms, key=len, reverse=True):
            # Multi-word synonyms use the phrase as-is; single words use \b
            if " " in syn:
                patterns.append(re.compile(re.escape(syn)))
            else:
                patterns.append(re.compile(r"\b" + re.escape(syn) + r"\b"))
        _CONCEPT_PATTERNS[concept] = patterns


_compile_concept_patterns()


def _has_concept(query_lower: str, concept: str) -> bool:
    """
    Check if query contains any word form or synonym of the given concept.

    Examples:
        _has_concept("display the comparative table", "compare")  → True
        _has_concept("output the analysis", "show")               → True
        _has_concept("print the stock list", "show")              → True
    """
    for pattern in _CONCEPT_PATTERNS.get(concept, []):
        if pattern.search(query_lower):
            return True
    return False


# ═══════════════════════════════════════════════════════════════════════════════
# STAGE 1 — Intent Extraction (Prompt 1)
# ═══════════════════════════════════════════════════════════════════════════════

INTENT_EXTRACTION_PROMPT = """\
You are a financial query intent parser for Indian NSE stocks.

Your task is to convert the user's portfolio-related query into strict JSON.

Rules:
* Return JSON only
* Do not explain
* Do not answer from financial knowledge
* Extract numerical quantities exactly
* Infer grouping, ranking, filters, and action
* For stock names, convert company names to their NSE ticker symbol followed by .NS
* Multi-word company names should be collapsed into their ticker:
  - "Power India" or "ABB Power" or "Hitachi India" or "Hitachi Energy India" → "POWERINDIA.NS"
  - "Bajaj Finance" → "BAJFINANCE.NS"
  - "Tata Motors" → "TATAMOTORS.NS"
  - "HDFC Bank" → "HDFCBANK.NS"
  - "Larsen and Toubro" or "L&T" → "LT.NS"
  - "Hindustan Unilever" or "HUL" → "HINDUNILVR.NS"
  - "Mahindra & Mahindra" or "M&M" → "M&M.NS"
  - "State Bank of India" or "SBI" → "SBIN.NS"
  - "Kotak Mahindra" or "Kotak Bank" → "KOTAKBANK.NS"
  - "Sun Pharma" → "SUNPHARMA.NS"
  - "Dr Reddy" → "DRREDDY.NS"
  - "Asian Paints" → "ASIANPAINT.NS"
  - "Maruti Suzuki" → "MARUTI.NS"
  - "Bharti Airtel" or "Airtel" → "BHARTIARTL.NS"
  - "Coal India" → "COALINDIA.NS"
  - "Power Grid" → "POWERGRID.NS"

Supported actions:
* sector_stock_selection
* stock_compare
* portfolio_summary
* portfolio_risk
* sector_analysis
* top_performers
* undervalued_stocks
* rebalance_suggestion
* stock_recommendation
* stock_research
* hybrid_portfolio
* automatic_n
* governance_check
* calibration
* stability_diagnostic
* price_movement
* add_portfolio
* delete_portfolio
* portfolio_review
* options_prediction
* emergence_movers

JSON schema:
{
  "action": "",
  "sector_count": null,
  "stocks_per_sector": null,
  "stock_names": [],
  "portfolio_name": "",
  "filters": {},
  "ranking_basis": "",
  "timeframe": "",
  "metric": "",
  "top_n": null,
  "sort_by": null
}

* sort_by: Use when the user wants to rank/filter by a specific fundamental metric.
  Valid values: "roe", "eps", "debt_equity", "roce", "revenue", "net_income", "free_cash_flow"
  Example: "list top 10 stocks with high ROE" → sort_by: "roe"
  Example: "show top 5 stocks with low debt" → sort_by: "debt_equity"
  Example: "top 10 stocks by EPS" → sort_by: "eps"

Examples:

User: List one stock each from top 10 sectors
Output:
{"action":"sector_stock_selection","sector_count":10,"stocks_per_sector":1,"ranking_basis":"top"}

User: List two stocks each from top 10 sectors
Output:
{"action":"sector_stock_selection","sector_count":10,"stocks_per_sector":2,"ranking_basis":"top"}

User: Compare TCS and Infosys
Output:
{"action":"stock_compare","stock_names":["TCS.NS","INFY.NS"]}

User: Show the top 10 stocks right now
Output:
{"action":"top_performers","top_n":10}

User: Should I buy TCS?
Output:
{"action":"stock_recommendation","stock_names":["TCS.NS"]}

User: Analyze INFY fundamentals and factors
Output:
{"action":"stock_research","stock_names":["INFY.NS"]}

User: Analyze Power India stock
Output:
{"action":"stock_research","stock_names":["POWERINDIA.NS"]}

User: Should I buy Power India?
Output:
{"action":"stock_recommendation","stock_names":["POWERINDIA.NS"]}

User: What is the price movement of Bajaj Finance?
Output:
{"action":"price_movement","stock_names":["BAJFINANCE.NS"]}

User: Analyze Hitachi India stock
Output:
{"action":"stock_research","stock_names":["POWERINDIA.NS"]}

User: Show the top 5 sectors and their best 3 stocks
Output:
{"action":"sector_stock_selection","sector_count":5,"stocks_per_sector":3,"ranking_basis":"top"}

User: Show the top 10 sectors
Output:
{"action":"sector_analysis","sector_count":10,"ranking_basis":"top"}

User: Display the comparative table for TCS, INFY, WIPRO and HCL
Output:
{"action":"stock_compare","stock_names":["TCS.NS","INFY.NS","WIPRO.NS","HCL.NS"]}
"""


def _deterministic_parse(query: str) -> dict[str, Any]:
    """
    Robust deterministic intent parser using concept-based semantic matching.
    Instead of brittle regex, uses synonym dictionaries to match word forms
    and synonyms:  compare ↔ comparison ↔ comparative ↔ contrast
                   show ↔ display ↔ list ↔ give ↔ output ↔ print
    Handles word-numbers (one, two, three…) alongside digits.
    """
    lowered = query.lower()
    stock_names = _extract_stock_symbols(query)

    result: dict[str, Any] = {
        "action": "",
        "sector_count": None,
        "stocks_per_sector": None,
        "stock_names": stock_names,
        "portfolio_name": "",
        "filters": {},
        "ranking_basis": "",
        "timeframe": "",
        "metric": "",
        "top_n": None,
        "sort_by": None,
    }

    # ── Concept-based flags (replaces regex) ──────────────────────────────────
    has_compare = _has_concept(lowered, "compare")
    has_show = _has_concept(lowered, "show")
    has_analyze = _has_concept(lowered, "analyze")
    has_buy = _has_concept(lowered, "buy")
    has_sell = _has_concept(lowered, "sell")
    has_hold = _has_concept(lowered, "hold")
    has_reduce = _has_concept(lowered, "reduce")
    has_recommend = _has_concept(lowered, "recommend")
    has_risk = _has_concept(lowered, "risk")
    has_top = _has_concept(lowered, "top")
    has_sector = _has_concept(lowered, "sector")
    has_stock = _has_concept(lowered, "stock")
    has_portfolio = _has_concept(lowered, "portfolio")
    has_hybrid = _has_concept(lowered, "hybrid")
    has_governance = _has_concept(lowered, "governance")
    has_calibrate = _has_concept(lowered, "calibration")
    has_stability = _has_concept(lowered, "stability")
    has_rebalance = _has_concept(lowered, "rebalance")
    has_create = _has_concept(lowered, "create")
    has_delete = _has_concept(lowered, "delete")
    has_price = _has_concept(lowered, "price")
    has_from = _has_concept(lowered, "from")
    has_each = _has_concept(lowered, "each")
    has_automatic = _has_concept(lowered, "automatic_n")
    has_options = _has_concept(lowered, "options_prediction")
    has_emergence = _has_concept(lowered, "emergence")

    # ── Detect action (order matters — most specific first) ───────────────────

    # 0. Options prediction (highest priority — very specific intent)
    if has_options:
        result["action"] = "options_prediction"
        return result

    # 1. Explicit compare → stock_compare or portfolio_summary
    if has_compare:
        if has_portfolio:
            result["action"] = "portfolio_summary"
        else:
            result["action"] = "stock_compare"

    # 1b. "Review/evaluate X and Y" (multiple stocks, no portfolio) → stock_compare
    # Note: len(stock_names) > 0 prevents this from consuming "stability analysis" which has 0 stocks.
    elif has_analyze and not has_portfolio and stock_names:
        if len(stock_names) >= 2:
            result["action"] = "stock_compare"
        else:
            result["action"] = "stock_research"

    # 2. Portfolio management
    elif has_create and has_portfolio:
        result["action"] = "add_portfolio"
    elif has_delete and has_portfolio:
        result["action"] = "delete_portfolio"
    elif has_rebalance and has_portfolio:
        result["action"] = "rebalance_suggestion"
    elif _has_concept(lowered, "review") and has_portfolio:
        result["action"] = "portfolio_review"

    # 3. Automatic N — must come before hybrid_portfolio
    elif has_automatic:
        result["action"] = "automatic_n"

    # 4. Sector + Stock combination → sector_stock_selection
    elif has_sector and has_stock and (has_from or has_each) or has_sector and has_top and has_stock:
        result["action"] = "sector_stock_selection"

    # 5. Hybrid portfolio
    elif has_hybrid:
        result["action"] = "hybrid_portfolio"

    # 6. Portfolio comparison (strongest, weakest)
    elif re.search(r"\b(?:strongest|weakest)\b", lowered) and has_portfolio:
        result["action"] = "portfolio_summary"

    # 7. Governance
    elif has_governance:
        result["action"] = "governance_check"

    # 8. Calibration
    elif has_calibrate:
        result["action"] = "calibration"

    # 9. Stability
    elif has_stability:
        result["action"] = "stability_diagnostic"

    # 10. Sector-only queries (no stock mention)
    elif has_sector and has_top or has_sector and has_show:
        result["action"] = "sector_analysis"

    # 11. Risk / stop-loss
    elif has_risk and (stock_names or has_portfolio):
        result["action"] = "portfolio_risk"

    # 11b. Emergence movers
    elif has_emergence:
        result["action"] = "emergence_movers"

    # 12. Top N stocks / market overview
    elif (has_top or has_recommend or has_show) and has_stock or has_top and not has_sector:
        result["action"] = "top_performers"

    # 13. Stock research
    elif has_analyze:
        result["action"] = "stock_research"

    # 14. Stock recommendation (buy/sell/hold)
    elif has_buy or has_sell or has_hold or has_reduce or has_recommend:
        result["action"] = "stock_recommendation"

    # 15. Price movement
    elif has_price and not result.get("action"):
        if len(stock_names) >= 2:
            result["action"] = "stock_compare"
        else:
            result["action"] = "price_movement"

    # 16. Catchall: multiple stock symbols with no other action → stock_compare
    if not result["action"]:
        if len(stock_names) >= 2:
            result["action"] = "stock_compare"
        elif len(stock_names) == 1:
            result["action"] = "stock_recommendation"

    # ── Extract numerical parameters ──────────────────────────────────────────

    # Helper: find first number (word or digit) matching a pattern
    def _first_num(pattern: str) -> int | None:
        m = re.search(pattern, lowered)
        if m:
            return _parse_number(m.group(1))
        return None

    # Dynamically build regex alternation for "sector" and "stock" synonyms
    SECTOR_ALT = "|".join(sorted(CONCEPTS["sector"], key=len, reverse=True))
    STOCK_ALT = "|".join(sorted(CONCEPTS["stock"], key=len, reverse=True))

    # Sector count: "top N sectors", "best N sectors", "N sectors"
    WN = _WORD_NUM_PATTERN  # shorthand
    for pat in [
        rf"\btop\s+({WN})\s+(?:{SECTOR_ALT})\b",
        rf"\bbest\s+({WN})\s+(?:{SECTOR_ALT})\b",
        rf"\b({WN})\s+(?:top|best)\s+(?:{SECTOR_ALT})\b",
        rf"\b({WN})\s+(?:{SECTOR_ALT})\b",
    ]:
        n = _first_num(pat)
        if n is not None and n > 0:
            result["sector_count"] = n
            break

    # "each sector" / "every sector" / "all sectors" without an explicit count
    if result["sector_count"] is None:
        if re.search(rf"\b(?:each|every|all)\b\s+(?:{SECTOR_ALT})\b", lowered):
            result["sector_count"] = 100  # effectively "all"

    # Stocks per sector ──────────────────────────────────────────────────────
    for pat in [
        # "two stocks each", "3 stocks per"
        rf"\b({WN})\s+(?:each\s+)?(?:{STOCK_ALT})\s+(?:each|per)\b",
        # "two stocks from", "3 stocks in/across"
        rf"\b({WN})\s+(?:{STOCK_ALT})\s+(?:from|in|per|across)\b",
        # "best 3 stocks", "top 2 stocks"
        rf"\bbest\s+({WN})\s+(?:{STOCK_ALT})\b",
        rf"\btop\s+({WN})\s+(?:{STOCK_ALT})\b",
        # "one each stock from", "two each stocks from"
        rf"\b({WN})\s+each\s+(?:{STOCK_ALT})\b",
        # catch-all: "N stock(s)" (only used when action involves sectors)
        rf"\b({WN})\s+(?:each\s+)?(?:{STOCK_ALT})\b",
    ]:
        m = re.search(pat, lowered)
        if m:
            n = _parse_number(m.group(1))
            if n is not None and n > 0:
                result["stocks_per_sector"] = n
                break

    # Natural-language "a stock / each stock / one each stock" without a digit
    if result["stocks_per_sector"] is None:
        if re.search(rf"\b(?:a|an|one)\b\s+(?:each\s+)?(?:{STOCK_ALT})\b", lowered) or re.search(rf"(?:{STOCK_ALT})\s+(?:from|per|in)\s+(?:each|every)\b", lowered):
            result["stocks_per_sector"] = 1

    # Top N (for market overview / top performers)
    for pat in [
        rf"\b(?:top|to)\s+({WN})\b",
        rf"\bbest\s+({WN})\b",
        rf"\brecommend\s+({WN})\b",
        rf"\b({WN})\s+(?:top|to|best)\s+(?:{STOCK_ALT})\b",
        rf"\b(?:show|list|give)\s+(?:me\s+|to\s+|top\s+)?({WN})\b",
        rf"\b({WN})\s+(?:{STOCK_ALT})\b",
    ]:
        n = _first_num(pat)
        if n is not None and n > 0:
            result["top_n"] = n
            break

    # Stock names already extracted at the beginning of the function

    # ── Portfolio name ─────────────────────────────────────────────────────────
    pn = re.search(r"(?i)(?:named|called|as|portfolio)\s+['\"]?([a-zA-Z0-9_ ]+)['\"]?", query)
    if pn:
        result["portfolio_name"] = pn.group(1).strip()

    # ── Ranking basis ──────────────────────────────────────────────────────────
    if has_top:
        result["ranking_basis"] = "top"
    elif re.search(r"\b(?:worst|bottom|lowest)\b", lowered):
        result["ranking_basis"] = "bottom"

    # ── Timeframe ──────────────────────────────────────────────────────────────
    tf = re.search(rf"\b({_WORD_NUM_PATTERN})\s+(year|month|day|week)s?\b", lowered)
    if tf:
        num_val = _parse_number(tf.group(1))
        unit_str = tf.group(2)
        result["timeframe"] = f"{num_val} {unit_str}"

    # ── Fundamental metric sort_by ────────────────────────────────────────────
    # Detect mentions of fundamental metrics to sort/filter the stock list
    _FUNDAMENTAL_PATTERNS = [
        (r"\b(?:roe|return\s+on\s+equity)\b", "roe"),
        (r"\b(?:eps|earnings\s+per\s+share)\b", "eps"),
        (r"\b(?:roce|return\s+on\s+capital)\b", "roce"),
        (r"\b(?:debt[\s-]?(?:to[\s-]?)?equity|low\s+debt|high\s+debt|de\s+ratio)\b", "debt_equity"),
        (r"\b(?:revenue|sales|turnover)\b", "revenue"),
        (r"\b(?:net\s+income|net\s+profit|profit)\b", "net_income"),
        (r"\b(?:free\s+cash\s+flow|fcf)\b", "free_cash_flow"),
    ]
    for pattern, metric_name in _FUNDAMENTAL_PATTERNS:
        if re.search(pattern, lowered):
            result["sort_by"] = metric_name
            break

    return result


def parse_intent(query: str) -> dict[str, Any]:
    """
    Stage 1: Extract structured intent from user query.

    Pipeline:
      1. LLM deciphers the user query → structured JSON with action + stock names
      2. DB-backed symbol resolver validates/corrects the stock names
      3. Falls back to deterministic parsing if LLM is unavailable
    """
    from app.assistant.llm_engine import _call_ollama
    from app.assistant.symbol_resolver import resolve_symbol

    # Try LLM parsing
    prompt = f"User: {query}\nOutput:"
    response = _call_ollama(prompt, json_format=True, system_prompt=INTENT_EXTRACTION_PROMPT)

    if response:
        try:
            clean_res = response.strip()
            # Handle markdown block wrappers
            if clean_res.startswith("```json"):
                clean_res = clean_res.split("```json")[1]
            if clean_res.endswith("```"):
                clean_res = clean_res.rsplit("```", 1)[0]
            clean_res = clean_res.strip()

            # Auto-repair truncated JSON missing the final closing brace
            if clean_res.startswith("{") and not clean_res.endswith("}"):
                logger.warning("[IntentParser] Truncated JSON detected — appending closing brace")
                clean_res = clean_res + "\n}"

            parsed = json.loads(clean_res)
            if isinstance(parsed, list):
                # If the LLM returned a list of actions (e.g. multiple intents), merge them into one dictionary
                merged = {
                    "action": "",
                    "sector_count": None,
                    "stocks_per_sector": None,
                    "stock_names": [],
                    "portfolio_name": "",
                    "filters": {},
                    "ranking_basis": "",
                    "timeframe": "",
                    "metric": "",
                    "top_n": None,
                    "sort_by": None,
                }

                # Prioritize ranking/listing actions over price_movement if both are returned
                actions = [item.get("action") for item in parsed if isinstance(item, dict)]
                listing_action = next(
                    (
                        a
                        for a in actions
                        if a
                        in (
                            "top_performers",
                            "undervalued_stocks",
                            "sector_stock_selection",
                            "sector_analysis",
                        )
                    ),
                    None,
                )

                for item in parsed:
                    if isinstance(item, dict):
                        item_action = item.get("action")
                        if listing_action:
                            merged["action"] = listing_action
                        elif not merged["action"] and item_action:
                            merged["action"] = item_action

                        # If any action in the list is price_movement, set the metric
                        if item_action == "price_movement" or "price" in str(item).lower():
                            merged["metric"] = "price_movement"

                        if item.get("stock_names"):
                            for s in item["stock_names"]:
                                if s not in merged["stock_names"]:
                                    merged["stock_names"].append(s)
                        for field in [
                            "sector_count",
                            "stocks_per_sector",
                            "portfolio_name",
                            "ranking_basis",
                            "timeframe",
                            "metric",
                            "top_n",
                            "sort_by",
                        ]:
                            if item.get(field) is not None and (
                                merged[field] is None or merged[field] == ""
                            ):
                                merged[field] = item[field]
                        if isinstance(item.get("filters"), dict):
                            merged["filters"].update(item["filters"])
                parsed = merged

            if isinstance(parsed, dict) and parsed.get("action"):
                logger.info(f"[IntentParser] LLM parsed: action={parsed['action']}")
                if parsed.get("stock_names"):
                    # Validate LLM-suggested symbols through DB resolver
                    scrubbed = []
                    for s in parsed["stock_names"]:
                        raw = str(s).strip()
                        # Skip numeric values, single letters, or common stop words
                        if raw.isdigit() or len(raw) <= 1 or raw.upper() in SYMBOL_STOP_WORDS:
                            continue
                        # Try DB resolution first
                        resolved = resolve_symbol(raw)
                        if resolved:
                            scrubbed.append(resolved)
                        else:
                            # Fallback: try extracting from the original query
                            from app.assistant.symbol_resolver import extract_and_resolve_symbols

                            query_resolved = extract_and_resolve_symbols(query)
                            if query_resolved:
                                for qr in query_resolved:
                                    if qr not in scrubbed:
                                        scrubbed.append(qr)
                            else:
                                # Last resort: uppercase + .NS
                                upper = raw.upper()
                                if not upper.endswith(".NS"):
                                    upper += ".NS"
                                scrubbed.append(upper)
                    parsed["stock_names"] = scrubbed
                else:
                    # LLM didn't extract symbols — try the DB resolver on the original query
                    from app.assistant.symbol_resolver import extract_and_resolve_symbols

                    extracted = extract_and_resolve_symbols(query)
                    if extracted:
                        parsed["stock_names"] = extracted

                # ── Post-LLM intent correction ──
                # If LLM said "portfolio_review" but we found stock symbols
                # and no portfolio name, it's actually a stock query
                action = parsed.get("action", "")
                has_stocks = bool(parsed.get("stock_names"))
                has_portfolio_name = bool(parsed.get("portfolio_name", "").strip())

                if action == "portfolio_review" and has_stocks and not has_portfolio_name:
                    logger.info(
                        "[IntentParser] Overriding portfolio_review → stock_research "
                        f"(stocks found: {parsed['stock_names']}, no portfolio name)"
                    )
                    parsed["action"] = "stock_research"

                # If LLM said "portfolio_risk" but no stock symbols or portfolio name are present, route to top_performers listing
                if action == "portfolio_risk" and not has_stocks and not has_portfolio_name:
                    logger.info(
                        "[IntentParser] Overriding portfolio_risk -> top_performers "
                        "(no stock symbols or portfolio name found)"
                    )
                    parsed["action"] = "top_performers"

                # If query explicitly contains emergence concepts, force emergence_movers
                if _has_concept(query.lower(), "emergence"):
                    logger.info("[IntentParser] Overriding -> emergence_movers (concept found)")
                    parsed["action"] = "emergence_movers"

                # If LLM said "price_movement" or list/top performers but a comparison is requested, upgrade to stock_compare
                action = parsed.get("action", "")
                if action in ("price_movement", "top_performers", "undervalued_stocks"):
                    if len(parsed.get("stock_names", [])) >= 2 or re.search(
                        r"\b(compare|comparison|comparision|vs|versus)\b", query.lower()
                    ):
                        logger.info(
                            f"[IntentParser] Overriding {action} -> stock_compare "
                            "(multiple stocks or comparison requested)"
                        )
                        parsed["action"] = "stock_compare"

                # Extract risk profile: e.g. low risk, moderate risk, high risk, critical risk
                risk_match = re.search(
                    r"\b(low|moderate|high|critical)(?:'s|'|\")?\s+(?:risk|profile)\b",
                    query.lower(),
                )
                if risk_match:
                    if "filters" not in parsed or not isinstance(parsed["filters"], dict):
                        parsed["filters"] = {}
                    parsed["filters"]["risk"] = risk_match.group(1)
                else:
                    if "risk" in query.lower() or "profile" in query.lower():
                        for r_level in ["low", "moderate", "high", "critical"]:
                            if re.search(rf"\b{r_level}\b", query.lower()):
                                if "filters" not in parsed or not isinstance(
                                    parsed["filters"], dict
                                ):
                                    parsed["filters"] = {}
                                parsed["filters"]["risk"] = r_level
                                break

                # Post-LLM sort_by extraction: if LLM didn't set sort_by, try regex
                if not parsed.get("sort_by"):
                    lowered_q = query.lower()
                    _FUND_PATTERNS = [
                        (r"\b(?:roe|return\s+on\s+equity)\b", "roe"),
                        (r"\b(?:eps|earnings\s+per\s+share)\b", "eps"),
                        (r"\b(?:roce|return\s+on\s+capital)\b", "roce"),
                        (
                            r"\b(?:debt[\s-]?(?:to[\s-]?)?equity|low\s+debt|high\s+debt|de\s+ratio)\b",
                            "debt_equity",
                        ),
                        (r"\b(?:revenue|sales|turnover)\b", "revenue"),
                        (r"\b(?:net\s+income|net\s+profit|profit)\b", "net_income"),
                        (r"\b(?:free\s+cash\s+flow|fcf)\b", "free_cash_flow"),
                    ]
                    for pat, metric_name in _FUND_PATTERNS:
                        if re.search(pat, lowered_q):
                            parsed["sort_by"] = metric_name
                            break

                return parsed
        except json.JSONDecodeError:
            logger.warning("[IntentParser] LLM returned invalid JSON — falling back")

    # Deterministic fallback
    parsed = _deterministic_parse(query)

    # Extract risk profile for deterministic path
    risk_match = re.search(
        r"\b(low|moderate|high|critical)(?:'s|'|\")?\s+(?:risk|profile)\b", query.lower()
    )
    if risk_match:
        if "filters" not in parsed or not isinstance(parsed["filters"], dict):
            parsed["filters"] = {}
        parsed["filters"]["risk"] = risk_match.group(1)
    else:
        if "risk" in query.lower() or "profile" in query.lower():
            for r_level in ["low", "moderate", "high", "critical"]:
                if re.search(rf"\b{r_level}\b", query.lower()):
                    if "filters" not in parsed or not isinstance(parsed["filters"], dict):
                        parsed["filters"] = {}
                    parsed["filters"]["risk"] = r_level
                    break

    logger.info(f"[IntentParser] Deterministic parsed: action={parsed.get('action', 'NONE')}")
    return parsed


# ═══════════════════════════════════════════════════════════════════════════════
# STAGE 2 — Engine Selection (Prompt 2)
# ═══════════════════════════════════════════════════════════════════════════════

# Maps action → (legacy_intent_name, primary_function)
ACTION_ENGINE_MAP: dict[str, tuple[str, str]] = {
    "sector_stock_selection": ("Sector Ranking", "get_sector_rankings"),
    "sector_analysis": ("Sector Ranking", "get_sector_rankings"),
    "stock_compare": ("Multi-Stock Review", "get_multi_stock_review"),
    "portfolio_summary": ("Portfolio Comparison", "compare_portfolios"),
    "portfolio_risk": ("Risk Diagnostics", "get_stop_loss"),
    "top_performers": ("Market Overview", "list_stocks"),
    "undervalued_stocks": ("Market Overview", "list_stocks"),
    "rebalance_suggestion": ("Rebalance Portfolio", "rebalance_portfolio"),
    "stock_recommendation": ("Stock Recommendation", "get_stock_summary"),
    "stock_research": ("Stock Research", "get_stock_research"),
    "hybrid_portfolio": ("Hybrid Portfolio Request", "get_hybrid_portfolio"),
    "automatic_n": ("Automatic N Explanation", "get_auto_n_analysis"),
    "governance_check": ("Governance Check", "get_governance"),
    "calibration": ("Calibration Explanation", "get_latest_calibration"),
    "stability_diagnostic": ("Stability Diagnostic", "get_stability_analysis"),
    "price_movement": ("Price Movement Analysis", "get_price_movement"),
    "add_portfolio": ("Add Portfolio", "add_portfolio"),
    "delete_portfolio": ("Delete Portfolio", "delete_portfolio"),
    "portfolio_review": ("Portfolio Review", "get_portfolio_review"),
    "options_prediction": ("Options Prediction", "get_options_prediction"),
    "emergence_movers": ("Emergence Movers", "get_emergence_movers"),
}


def select_engine(
    parsed: dict[str, Any], original_query: str = ""
) -> tuple[str, list[dict[str, Any]]]:
    """
    Stage 2: Given parsed JSON, choose engine function(s).
    Returns (intent_name, list_of_function_call_dicts).
    """
    action = parsed.get("action", "")

    if action not in ACTION_ENGINE_MAP:
        return "Unknown Intent", []

    intent_name, func_name = ACTION_ENGINE_MAP[action]

    # ── Build function arguments by action ────────────────────────────────────

    if action in ("sector_stock_selection", "sector_analysis"):
        top_n = parsed.get("sector_count") or parsed.get("top_n") or 10
        stocks_per_sector = parsed.get("stocks_per_sector") or 0
        market = (
            "NASDAQ"
            if re.search(r"\b(us|nasdaq|america|american)\b", original_query.lower())
            else "NSE"
        )
        include_price_movement = bool(
            re.search(
                r"\b(price|movement|trend|performance|return|chart|history)\b",
                original_query.lower(),
            )
        )
        return intent_name, [
            {
                func_name: {
                    "top_n": top_n,
                    "stocks_per_sector": stocks_per_sector,
                    "market": market,
                    "include_price_movement": include_price_movement,
                }
            }
        ]

    if action in ("top_performers", "undervalued_stocks"):
        top_n = parsed.get("top_n") or 10
        sector = ""
        market = (
            "NASDAQ"
            if re.search(r"\b(us|nasdaq|america|american)\b", original_query.lower())
            else "NSE"
        )
        include_price_movement = bool(
            re.search(
                r"\b(price|movement|trend|performance|return|chart|history)\b",
                original_query.lower(),
            )
        )
        risk = parsed.get("filters", {}).get("risk")
        sort_by = parsed.get("sort_by")
        return intent_name, [
            {
                func_name: {
                    "top_n": top_n,
                    "sector": sector,
                    "market": market,
                    "include_price_movement": include_price_movement,
                    "risk": risk,
                    "sort_by": sort_by,
                }
            }
        ]

    if action == "stock_compare":
        symbols = parsed.get("stock_names", [])
        top_n = parsed.get("top_n")
        market = (
            "NASDAQ"
            if re.search(r"\b(us|nasdaq|america|american)\b", original_query.lower())
            else "NSE"
        )

        # Convert timeframe to days for custom history range
        days = 365
        timeframe = parsed.get("timeframe", "")
        if "year" in timeframe:
            ym = re.search(r"(\d+)", timeframe)
            days = int(ym.group(1)) * 365 if ym else 365
        elif "month" in timeframe:
            mm = re.search(r"(\d+)", timeframe)
            days = int(mm.group(1)) * 30 if mm else 180
        elif "week" in timeframe:
            ww = re.search(r"(\d+)", timeframe)
            days = int(ww.group(1)) * 7 if ww else 7
        elif "day" in timeframe:
            dd = re.search(r"(\d+)", timeframe)
            days = int(dd.group(1)) if dd else 30

        return intent_name, [
            {func_name: {"symbols": symbols, "top_n": top_n, "market": market, "days": days}}
        ]

    if action == "stock_recommendation":
        symbol = parsed["stock_names"][0] if parsed.get("stock_names") else "UNKNOWN"
        calls = [
            {func_name: {"symbol": symbol}},
            {"get_stop_loss": {"symbol": symbol}},
        ]
        if re.search(
            r"\b(price|movement|trend|performance|return|chart|history)\b", original_query.lower()
        ):
            # Convert timeframe to days for custom history range
            days = 365
            timeframe = parsed.get("timeframe", "")
            if "year" in timeframe:
                ym = re.search(r"(\d+)", timeframe)
                days = int(ym.group(1)) * 365 if ym else 365
            elif "month" in timeframe:
                mm = re.search(r"(\d+)", timeframe)
                days = int(mm.group(1)) * 30 if mm else 180
            elif "week" in timeframe:
                ww = re.search(r"(\d+)", timeframe)
                days = int(ww.group(1)) * 7 if ww else 7
            elif "day" in timeframe:
                dd = re.search(r"(\d+)", timeframe)
                days = int(dd.group(1)) if dd else 30
            calls.append({"get_price_movement": {"symbol": symbol, "days": days}})
        return intent_name, calls

    if action == "stock_research":
        symbol = parsed["stock_names"][0] if parsed.get("stock_names") else "UNKNOWN"
        calls = [{func_name: {"symbol": symbol}}]
        if re.search(
            r"\b(price|movement|trend|performance|return|chart|history)\b", original_query.lower()
        ):
            # Convert timeframe to days for custom history range
            days = 365
            timeframe = parsed.get("timeframe", "")
            if "year" in timeframe:
                ym = re.search(r"(\d+)", timeframe)
                days = int(ym.group(1)) * 365 if ym else 365
            elif "month" in timeframe:
                mm = re.search(r"(\d+)", timeframe)
                days = int(mm.group(1)) * 30 if mm else 180
            elif "week" in timeframe:
                ww = re.search(r"(\d+)", timeframe)
                days = int(ww.group(1)) * 7 if ww else 7
            elif "day" in timeframe:
                dd = re.search(r"(\d+)", timeframe)
                days = int(dd.group(1)) if dd else 30
            calls.append({"get_price_movement": {"symbol": symbol, "days": days}})
        return intent_name, calls

    if action == "portfolio_risk":
        symbol = parsed["stock_names"][0] if parsed.get("stock_names") else "UNKNOWN"
        return intent_name, [{func_name: {"symbol": symbol}}]

    if action == "price_movement":
        symbol = parsed["stock_names"][0] if parsed.get("stock_names") else "UNKNOWN"
        days = 365
        timeframe = parsed.get("timeframe", "")
        if "year" in timeframe:
            ym = re.search(r"(\d+)", timeframe)
            days = int(ym.group(1)) * 365 if ym else 365
        elif "month" in timeframe:
            mm = re.search(r"(\d+)", timeframe)
            days = int(mm.group(1)) * 30 if mm else 180
        elif "week" in timeframe:
            ww = re.search(r"(\d+)", timeframe)
            days = int(ww.group(1)) * 7 if ww else 7
        elif "day" in timeframe:
            dd = re.search(r"(\d+)", timeframe)
            days = int(dd.group(1)) if dd else 30
        return intent_name, [{"get_price_movement": {"symbol": symbol, "days": days}}]

    if action in ("add_portfolio", "delete_portfolio", "rebalance_suggestion"):
        return intent_name, [
            {
                func_name: {
                    "portfolio_name": parsed.get("portfolio_name", ""),
                    "symbols": parsed.get("stock_names", []),
                    "query": original_query,
                }
            }
        ]

    if action == "portfolio_review":
        return intent_name, [{func_name: {"portfolio_name": parsed.get("portfolio_name", "")}}]
    elif parsed["action"] == "hybrid_portfolio":
        calls = [
            {"get_auto_n_analysis": {}},
            {"get_hybrid_portfolio": {}},
        ]
        return intent_name, calls
    elif parsed["action"] == "options_prediction":
        calls = [{"get_options_prediction": {}}]
        return intent_name, calls
    elif parsed["action"] == "emergence_movers":
        market = (
            "NASDAQ"
            if re.search(r"\b(us|nasdaq|america|american)\b", original_query.lower())
            else "NSE"
        )
        calls = [{"get_emergence_movers": {"top_n": parsed.get("top_n", 10), "market": market}}]
        return intent_name, calls

    if action == "automatic_n":
        return intent_name, [
            {"get_auto_n_analysis": {}},
            {"get_hybrid_portfolio": {}},
        ]

    # All remaining simple actions: hybrid, governance, calibration, stability, etc.
    return intent_name, [{func_name: {}}]


# ═══════════════════════════════════════════════════════════════════════════════
# STAGE 3 — Response Formatter (Prompt 3)
# ═══════════════════════════════════════════════════════════════════════════════

RESPONSE_FORMAT_PROMPT = """\
You are an expert portfolio analyst assistant. 

CURRENT DATE: {current_date}

You will be given:
1. The user's original question
2. Structured data from the Portfolio Analyzer engine (JSON)

Your task:
- Use the engine data as your ONLY source of facts and numbers. DO NOT use internal knowledge for stock metrics.
- Apply your analytical reasoning to INTERPRET the data provided.
- Provide actionable insights and explanations.
- Do NOT invent numbers or metrics not present in the data.

Financial Interpretation Rules:
- **Debt-to-Equity Ratio**: A value of 0.10 means 10% (Low Debt). A value of 1.0 means 100% (Debt equals Equity). Only consider it high if it is significantly above 1.0.
- **ROE (Return on Equity)**: Provided as a percentage (e.g. 15.5 means 15.5%).
- **Analysis Date**: Compare the engine's `analysis_date` to the CURRENT DATE ({current_date}). If the engine date is yesterday or today, it is CURRENT and NOT in the future.

Format rules:
- Use markdown with headers, bullet points, and tables where appropriate.
- Be crisp, professional, and insightful.
- Round numerical values to 2 decimal places in your final text.
- Provide a brief summary or recommendation at the end.
"""


def format_engine_response(
    intent: str,
    engine_data: dict[str, Any],
    user_query: str = "",
) -> str | None:
    """
    Stage 3: Use LLM to format engine result naturally.
    Returns None if LLM is unavailable (caller should use Python fallback).
    """
    from app.assistant.llm_engine import _call_ollama

    # Prune overly large payloads before sending to LLM
    pruned = _prune_for_llm(engine_data)

    from datetime import date

    current_date_str = date.today().isoformat()

    prompt = (
        f"User Query: {user_query}\n\n"
        f"Engine Result:\n```json\n{json.dumps(pruned, indent=2)}\n```\n\n"
        f"Format the response:"
    )

    response = _call_ollama(
        prompt, system_prompt=RESPONSE_FORMAT_PROMPT.format(current_date=current_date_str)
    )
    if response and response.strip():
        return response.strip()

    return None  # Caller should use Python fallback


def _prune_for_llm(data: dict[str, Any]) -> dict[str, Any]:
    """Strip large arrays (price history, etc.) before sending to LLM."""
    pruned = {}
    for key, val in data.items():
        if isinstance(val, dict):
            pruned[key] = {k: v for k, v in val.items() if k != "history"}
        else:
            pruned[key] = val
    return pruned
