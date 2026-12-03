"""The shapes of the data that moves through the app.

Think of these as labelled boxes: every email goes in one box, and every answer
comes back in another, always with the same labels.
"""

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["sales_lead", "support", "billing", "meeting", "spam", "other"]
Urgency = Literal["high", "normal", "low"]

CATEGORY_LABELS: dict[str, str] = {
    "sales_lead": "Sales lead",
    "support": "Support request",
    "billing": "Billing",
    "meeting": "Meeting / scheduling",
    "spam": "Spam or scam",
    "other": "Other / FYI",
}


class EmailIn(BaseModel):
    """One incoming email."""

    sender: str = Field(default="Unknown sender", max_length=200)
    subject: str = Field(default="(no subject)", max_length=200)
    body: str = Field(min_length=1, max_length=6000)


class LeadDetails(BaseModel):
    """Details pulled out of a sales email. Empty string means 'not mentioned'."""

    contact_name: str = ""
    company: str = ""
    service_wanted: str = ""
    budget: str = ""
    timeline: str = ""


class Classification(BaseModel):
    """What the sorting step decides about an email."""

    category: Category
    urgency: Urgency
    confidence: float = Field(ge=0, le=1, description="0 to 1. How sure the sorter is.")
    reason: str = Field(description="One short sentence explaining the decision.")
    summary: str = Field(description="What the email is about, in under 20 words.")
    lead: LeadDetails = Field(default_factory=LeadDetails)


class Step(BaseModel):
    """One line of the 'what the AI did' timeline shown in the web page."""

    name: str
    detail: str
    status: Literal["ok", "warning", "skipped"] = "ok"


class EmailResult(BaseModel):
    """Everything the web page needs to show for one processed email."""

    category: Category
    category_label: str
    urgency: Urgency
    confidence: float
    reason: str
    summary: str
    lead: LeadDetails | None
    safety_flags: list[str]
    needs_human: bool
    review_notes: list[str]
    draft_reply: str | None
    steps: list[Step]
    engine: Literal["ai", "rules"]
