import re
from typing import Any


class IntentRouter:
    """
    Intent routing entry-point.
    Delegates to the 3-stage IntentParser pipeline (Stage 1 + Stage 2).
    Keeps legacy helper methods for backward compatibility.
    """

    # ── Legacy helper: extract a stock symbol from free text ──────────────────

    @classmethod
    def extract_symbol(cls, query: str) -> str:
        # Primary path: use DB-backed symbol resolver for accurate multi-word
        # company name resolution (e.g. "Power India" → "POWERINDIA.NS")
        try:
            from app.assistant.symbol_resolver import extract_and_resolve_symbols

            resolved = extract_and_resolve_symbols(query)
            if resolved:
                return resolved[0]
        except Exception:
            pass

        # Fallback: regex-based extraction
        # 1. Look for explicit .NS symbols
        match = re.search(r"\b([A-Z0-9&-]+\.NS)\b", query, re.IGNORECASE)
        if match:
            return match.group(1).upper()

        # 2. Look for all-caps strings >= 2 chars, ignoring common words
        stop_words = {
            "SHOULD",
            "WHAT",
            "HOW",
            "WHY",
            "IS",
            "ARE",
            "CAN",
            "WILL",
            "DO",
            "DOES",
            "BUY",
            "SELL",
            "HOLD",
            "REDUCE",
            "THE",
            "A",
            "AN",
            "THIS",
            "THAT",
            "NS",
            "STOCK",
            "STOCKS",
            "INFO",
            "RESEARCH",
            "RECOMMEND",
            "TO",
            "GIVE",
            "SHOW",
            "LIST",
        }
        matches = re.findall(r"\b([A-Z]{2,6})\b", query)
        for m in matches:
            if m not in stop_words:
                return m

        # 3. Look for Capitalized words (Title Case)
        matches = re.findall(r"\b([A-Z][a-z]+)\b", query)
        for m in matches:
            if m.upper() not in stop_words:
                return m.upper()

        return "UNKNOWN"

    # ── Legacy helper: extract top-N from query ──────────────────────────────

    @classmethod
    def extract_requested_top_n(cls, query: str, default: int = 10) -> int:
        """Extract a user-requested Top N from varied natural-language phrasings."""
        patterns = [
            r"\btop\s+(\d+)\b",
            r"\bbest\s+(\d+)\b",
            r"\b(\d+)\s+top\s+(?:stocks?|sectors?)\b",
            r"\b(?:show|list|give|recommend)\s+(?:me\s+)?(\d+)\s+(?:stocks?|sectors?)\b",
            r"\b(\d+)\s+(?:stocks?|sectors?)\b",
        ]
        lowered = query.lower()
        for pattern in patterns:
            match = re.search(pattern, lowered)
            if match:
                return int(match.group(1))
        return default

    # ── Main routing entry-point ─────────────────────────────────────────────

    @classmethod
    def route_query(cls, query: str) -> tuple[str, list[dict[str, Any]]]:
        """
        Parses the query and maps to an Intent and Functions.
        Uses the 3-stage IntentParser pipeline (parse_intent → select_engine).
        Returns: Tuple[IntentName, List of Function Calls [{func_name: args}]]
        """
        from app.assistant.intent_parser import parse_intent, select_engine

        parsed = parse_intent(query)

        if parsed.get("action"):
            intent, calls = select_engine(parsed, original_query=query)
            if intent != "Unknown Intent" and calls:
                return intent, calls

        return "Unknown Intent", []
