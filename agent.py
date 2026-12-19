"""Minimal interactive terminal agent using Google's current GenAI SDK."""
from __future__ import annotations

import json
import os
import sys

from dotenv import load_dotenv
from google import genai
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from conversation import recent, local_answer
from db import PROJECT_DIR, SessionLocal
from models import TimetableEntry
from tools import TOOL_DECLARATIONS, execute_tool

load_dotenv(PROJECT_DIR / ".env")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
MAX_TOOL_ROUNDS = 3

SYSTEM_INSTRUCTION = """
Use prior_turns only to resolve references. Recheck all facts with tools for current_question.\nYou are a careful assistant for a college timetable database.
You must use the provided tools for questions about timetable facts, faculty availability,
room availability, and division schedules. Never invent database results, faculty abbreviations,
room assignments, event times, or availability.
The workbook contains numbered periods, but this MVP has no verified period-to-clock-time mapping.
Use period numbers only; do not convert them into clock times.
The database has a small number of faculty names marked unverified because the source workbook
contains CHECK: placeholders or ambiguous names. If a tool reports unverified_identity or ambiguous,
explain that the workbook needs an administrator to confirm the correct person; do not guess.
If the question lacks a required day, division, period or identity, ask the user a concise clarification
instead of calling a tool with invented values. When presenting a result, be explicit about the day,
period range and division/room/faculty involved. A period range is inclusive.
""".strip()


def _get_text(interaction) -> str:
    text = getattr(interaction, "output_text", None)
    if text:
        return str(text).strip()
    # Defensive fallback for SDK/API responses without output_text populated.
    chunks: list[str] = []
    for step in getattr(interaction, "steps", []) or []:
        if getattr(step, "type", None) == "model_output":
            for part in getattr(step, "content", []) or []:
                part_text = getattr(part, "text", None)
                if part_text:
                    chunks.append(str(part_text))
    return "\n".join(chunks).strip()


def _function_calls(interaction) -> list:
    return [step for step in (getattr(interaction, "steps", []) or []) if getattr(step, "type", None) == "function_call"]


def ask_agent(client, question: str, history=None) -> str:
    """History belongs to the caller and must exclude the current question."""
    turns = recent(history)
    answer = local_answer(question, turns, execute_tool)
    if answer is not None:
        return answer
    if client is None:
        raise ValueError("This question needs Gemini. Try 'SY A Monday' or set GEMINI_API_KEY.")
    if turns:
        question = json.dumps({"prior_turns": turns, "current_question": question}, ensure_ascii=False)
    interaction = client.interactions.create(
        model=MODEL,
        input=question,
        system_instruction=SYSTEM_INSTRUCTION,
        tools=TOOL_DECLARATIONS,
        generation_config={"temperature": 0.1, "max_output_tokens": 1200},
    )

    for _round in range(MAX_TOOL_ROUNDS + 1):
        calls = _function_calls(interaction)
        if not calls:
            return _get_text(interaction) or "Gemini returned no text response. Please try again."

        if _round == MAX_TOOL_ROUNDS:
            break
        function_results = []
        for call in calls:
            name = str(getattr(call, "name", ""))
            arguments = getattr(call, "arguments", {}) or {}
            if hasattr(arguments, "model_dump"):
                arguments = arguments.model_dump()
            elif not isinstance(arguments, dict):
                try:
                    arguments = dict(arguments)
                except (TypeError, ValueError):
                    arguments = {}

            result = execute_tool(name, arguments)
            # Structured entries already contain the rendered schedule details.
            if "entries" in result:
                result = {k: v for k, v in result.items() if k != "summary"}
            function_results.append({
                "type": "function_result",
                "name": name,
                "call_id": getattr(call, "id", ""),
                "result": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, separators=(",", ":"), default=str)}],
            })

        # Interactions API preserves the prior interaction and pairs each result
        # to its function call ID. Re-send tools/instructions on every continuation.
        interaction = client.interactions.create(
            model=MODEL,
            previous_interaction_id=interaction.id,
            input=function_results,
            system_instruction=SYSTEM_INSTRUCTION,
            tools=TOOL_DECLARATIONS,
            generation_config={"temperature": 0.1, "max_output_tokens": 1200},
        )

    return "I reached the maximum number of tool-call rounds for this query. Please simplify the question and try again."


def _database_has_schedule() -> bool:
    try:
        with SessionLocal() as session:
            count = session.scalar(select(func.count()).select_from(TimetableEntry)) or 0
            return count > 0
    except SQLAlchemyError:
        return False


def main() -> None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not _database_has_schedule():
        print("The timetable database is missing or empty. Run `python setup_db.py` first.")
        raise SystemExit(1)

    client = genai.Client(api_key=api_key) if api_key else None
    history = []
    print("Timetable Agent is ready. Type a question, '/clear' to forget this chat, or 'exit' to quit.")
    print(f"Model: {MODEL}\n")

    while True:
        try:
            question = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            return
        if not question:
            continue
        if question.lower() in {"exit", "quit", "/exit", "/quit"}:
            print("Goodbye.")
            return
        try:
            if question == "/clear":
                history.clear()
                print("Conversation cleared.")
                continue
            answer = ask_agent(client, question, history)
            history = recent(history + [dict(question=question, answer=answer)])
            print(f"\nagent> {answer}\n")
        except Exception as exc:
            # Keep the terminal usable; the exact API error is valuable during MVP debugging.
            print(f"\nRequest failed: {exc}\n")
            print("Check GEMINI_API_KEY, GEMINI_MODEL, network access, and the model's availability for your API key.\n")


if __name__ == "__main__":
    main()
