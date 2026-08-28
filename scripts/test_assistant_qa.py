import os
import sys

# Add the parent directory to sys.path so we can import from app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.assistant.assistant import process_query
from app.assistant.schemas import AssistantRequest


def run_qa():
    questions = [
        "Create a new portfolio named 'QA Portfolio' with RELIANCE, TCS, INFY",
        "Rebalance QA Portfolio",
        "Compare my portfolios",
        "Delete QA Portfolio",
    ]

    with open("qa_results.txt", "w", encoding="utf-8") as f:
        f.write("====================================\n")
        f.write("      PORTFOLIO ASSISTANT QA        \n")
        f.write("====================================\n")

        for q in questions:
            f.write(f"\n[Q] {q}\n")
            req = AssistantRequest(user_query=q)
            try:
                resp = process_query(req)
                f.write(f"[Intent Detective]: {resp.intent}\n")
                f.write(f"[Called Functions]: {resp.functions_called}\n")
                f.write(f"[A] {resp.explanation}\n")
            except Exception as e:
                f.write(f"[ERROR]: {e}\n")


if __name__ == "__main__":
    run_qa()
