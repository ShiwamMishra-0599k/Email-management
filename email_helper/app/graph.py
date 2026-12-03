"""The email workflow, built with LangGraph.

Picture an assembly line with four stations. Each email travels along it:

    1. Safety check  -> rules look for scams and tricks aimed at the AI
    2. Sort          -> the brain picks a category, an urgency and pulls out lead details
    3. Draft reply   -> the brain writes a reply (skipped for spam and scams)
    4. Human check   -> decides whether a person must look before anything is sent

LangGraph is the conveyor belt: it passes a shared "state" (the box of facts about
the email) from station to station and picks the next station based on what
happened so far. Nothing is ever sent: the result is a draft for a person.
"""

from __future__ import annotations

import operator
import re
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from .brains import Brain
from .safety import FLAG_TEXT, HIGH_RISK_FLAGS, check_email
from .schemas import CATEGORY_LABELS, Classification, EmailIn, EmailResult, LeadDetails, Step

BACKUP_NOTE = "The AI was busy or unreachable, so the backup rules handled this step."


class State(TypedDict, total=False):
    email: EmailIn
    safety_flags: list[str]
    classification: Classification
    draft: str | None
    needs_human: bool
    review_notes: list[str]
    used_backup: bool
    # `operator.add` means each station ADDS its lines to the timeline instead of replacing it.
    steps: Annotated[list[Step], operator.add]


def build_graph(brain: Brain, backup: Brain):
    """Wire the stations together. `backup` is used whenever `brain` fails."""

    def safety_check(state: State) -> dict:
        email = state["email"]
        flags = check_email(email.subject, email.body)
        if flags:
            detail = "; ".join(FLAG_TEXT[f] for f in flags)
            return {"safety_flags": flags, "steps": [Step(name="Safety check", detail=detail, status="warning")]}
        return {"safety_flags": [], "steps": [Step(name="Safety check", detail="No scam or trick patterns found")]}

    def sort_email(state: State) -> dict:
        email = state["email"]
        used_backup = state.get("used_backup", False)
        try:
            c = brain.classify(email)
        except Exception:  # noqa: BLE001 (any AI failure -> fall back, never crash the demo)
            c, used_backup = backup.classify(email), True
        # Scams and tricks always count as spam, whatever the brain said.
        if set(state["safety_flags"]) & HIGH_RISK_FLAGS and c.category != "spam":
            c = c.model_copy(
                update={
                    "category": "spam",
                    "confidence": max(c.confidence, 0.95),
                    "reason": "It tries to trick the assistant or steal secrets.",
                    "lead": LeadDetails(),
                }
            )
        detail = f"{CATEGORY_LABELS[c.category]}, {c.urgency} urgency ({round(c.confidence * 100)}% sure)"
        steps = [Step(name="Sort", detail=detail)]
        if used_backup and not state.get("used_backup"):
            steps.append(Step(name="Backup", detail=BACKUP_NOTE, status="warning"))
        return {"classification": c, "used_backup": used_backup, "steps": steps}

    def route_after_sort(state: State) -> str:
        if state["classification"].category == "spam":
            return "skip_reply"
        return "draft_reply"

    def draft_reply(state: State) -> dict:
        email, c = state["email"], state["classification"]
        used_backup = state.get("used_backup", False)
        steps: list[Step] = []
        try:
            draft = brain.draft_reply(email, c)
        except Exception:  # noqa: BLE001
            draft = backup.draft_reply(email, c)
            if not used_backup:
                steps.append(Step(name="Backup", detail=BACKUP_NOTE, status="warning"))
            used_backup = True
        words = len(draft.split())
        steps.insert(0, Step(name="Draft reply", detail=f"Wrote a {words}-word draft"))
        return {"draft": draft, "used_backup": used_backup, "steps": steps}

    def skip_reply(state: State) -> dict:
        return {
            "draft": None,
            "steps": [Step(name="Draft reply", detail="No reply for spam or scams", status="skipped")],
        }

    def human_check(state: State) -> dict:
        c, draft, flags = state["classification"], state.get("draft"), state["safety_flags"]
        notes: list[str] = []
        if set(flags) & HIGH_RISK_FLAGS:
            notes.append("Possible scam: do not reply, and never share passwords or bank details.")
        if c.urgency == "high":
            notes.append("High urgency: a person should handle this personally, fast.")
        if c.category == "billing":
            notes.append("Money is involved: check the accounts before replying.")
        if c.confidence < 0.6 and c.category != "spam":
            notes.append("The sorter wasn't sure about this one. Please double-check the category.")
        if draft:
            notes += review_draft(state["email"].body, draft)
        needs_human = bool(notes)
        detail = "Needs a person to look" if needs_human else "Safe to send after a quick read"
        status = "warning" if needs_human else "ok"
        return {
            "needs_human": needs_human,
            "review_notes": notes,
            "steps": [Step(name="Human check", detail=detail, status=status)],
        }

    g = StateGraph(State)
    g.add_node("safety_check", safety_check)
    g.add_node("sort_email", sort_email)
    g.add_node("draft_reply", draft_reply)
    g.add_node("skip_reply", skip_reply)
    g.add_node("human_check", human_check)
    g.add_edge(START, "safety_check")
    g.add_edge("safety_check", "sort_email")
    g.add_conditional_edges("sort_email", route_after_sort, ["draft_reply", "skip_reply"])
    g.add_edge("draft_reply", "human_check")
    g.add_edge("skip_reply", "human_check")
    g.add_edge("human_check", END)
    return g.compile()


_MONEY = re.compile(r"\$\s?[\d,]+(?:\.\d+)?")


def review_draft(original: str, draft: str) -> list[str]:
    """Simple checks on the AI's draft, so made-up numbers or risky words get caught."""
    notes = []
    original_amounts = {m.replace(" ", "") for m in _MONEY.findall(original)}
    invented = [m for m in _MONEY.findall(draft) if m.replace(" ", "") not in original_amounts]
    if invented:
        notes.append(f"The draft mentions an amount that isn't in the email ({invented[0]}). Check it.")
    if re.search(r"\b(password|bank account|refund (has been|is) (issued|processed))\b", draft, re.IGNORECASE):
        notes.append("The draft mentions passwords, bank details or a refund. Check it before sending.")
    return notes


def run(graph, email: EmailIn, engine_name: str) -> EmailResult:
    """Send one email down the assembly line and package the answer for the web page."""
    out: State = graph.invoke({"email": email, "steps": []})
    c = out["classification"]
    return EmailResult(
        category=c.category,
        category_label=CATEGORY_LABELS[c.category],
        urgency=c.urgency,
        confidence=c.confidence,
        reason=c.reason,
        summary=c.summary,
        lead=c.lead if c.category == "sales_lead" else None,
        safety_flags=[FLAG_TEXT[f] for f in out["safety_flags"]],
        needs_human=out["needs_human"],
        review_notes=out["review_notes"],
        draft_reply=out.get("draft"),
        steps=out["steps"],
        engine="rules" if out.get("used_backup") or engine_name == "rules" else "ai",
    )
