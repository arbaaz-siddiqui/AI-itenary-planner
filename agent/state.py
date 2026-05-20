"""LangGraph state for the AI Itinerary Planner."""
from __future__ import annotations
from typing import TypedDict, Literal, Optional, Annotated
from operator import add
from langgraph.graph.message import add_messages


class GuestInfo(TypedDict, total=False):
    adults: int
    children: int
    child_ages: list[int]


class DateRange(TypedDict, total=False):
    check_in: str
    check_out: str
    nights: int


class BudgetState(TypedDict, total=False):
    total: float
    currency: str
    spent: float
    allocated: dict
    floor: Optional[float]


class Selection(TypedDict, total=False):
    component: str
    item_id: str
    title: str
    price: float
    raw: dict


class TripState(TypedDict, total=False):
    # Trip basics
    origin_city: Optional[str]
    destination_city: Optional[str]
    dates: Optional[DateRange]
    guests: Optional[GuestInfo]
    nationality: str

    # Budget
    budget: BudgetState

    # Preferences
    interests: list
    excluded_components: list
    preferences: dict

    # Conversation
    messages: Annotated[list, add_messages]
    phase: str  # intake | floor_check | negotiating | searching | presenting | finalized
    pending_question: Optional[str]

    # Results & selections
    last_search: Optional[dict]
    selections: list

    # Bookkeeping
    api_call_log: Annotated[list, add]
    errors: Annotated[list, add]


def initial_state() -> TripState:
    """Return a fresh state to start a conversation."""
    return {
        "origin_city": None,
        "destination_city": None,
        "dates": None,
        "guests": None,
        "nationality": "India",
        "budget": {
            "total": 0.0,
            "currency": "INR",
            "spent": 0.0,
            "allocated": {},
            "floor": None,
        },
        "interests": [],
        "excluded_components": [],
        "preferences": {},
        "messages": [],
        "phase": "intake",
        "pending_question": None,
        "last_search": None,
        "selections": [],
        "api_call_log": [],
        "errors": [],
    }
