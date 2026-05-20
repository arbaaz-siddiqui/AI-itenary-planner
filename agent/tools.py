"""LangChain tool wrappers around our MCP tool functions.

These let LangGraph call our Python functions as LLM tools. The same
functions are also exposed via the MCP server (mcp_server/server.py),
so external MCP clients can use them too.
"""
from __future__ import annotations
from typing import Optional
from langchain_core.tools import tool

from mcp_server.tools import (
    search_flights as _search_flights,
    search_hotels as _search_hotels,
    search_tours as _search_tours,
    get_tour_details as _get_tour_details,
    search_transfers as _search_transfers,
    search_airport_transfer_dubai as _search_airport_transfer_dubai,
    search_restaurants as _search_restaurants,
    get_visa_info as _get_visa_info,
    list_packages as _list_packages,
)


@tool
def search_flights(
    origin_city: str,
    destination_city: str,
    departure_date: str,
    adults: int = 1,
    children: int = 0,
    child_ages: Optional[list[int]] = None,
    return_date: Optional[str] = None,
    cabin: str = "Y",
    max_stops: int = 2,
    max_results: int = 5,
) -> dict:
    """Search flights. Returns 'options' sorted by price (cheapest first), 'cheapest_price_inr'.

    Args:
        origin_city: City name like 'Delhi', 'Mumbai', 'Dubai'.
        destination_city: City name.
        departure_date: ISO date YYYY-MM-DD.
        adults: Adult count >=1.
        children: Child count.
        child_ages: Required if children>0.
        return_date: ISO date for round trip; omit for one-way.
        cabin: 'Y'=Economy, 'C'=Business, 'F'=First.
        max_stops: 0=direct, 1=1-stop, 2=any.
        max_results: Cap (default 5).
    """
    return _search_flights(
        origin_city=origin_city, destination_city=destination_city,
        departure_date=departure_date, adults=adults, children=children,
        child_ages=child_ages, return_date=return_date,
        cabin=cabin, max_stops=max_stops, max_results=max_results,
    )


@tool
def search_hotels(
    destination_city: str,
    check_in: str,
    check_out: str,
    adults: int = 2,
    children: int = 0,
    child_ages: Optional[list[int]] = None,
    nationality: str = "India",
    min_stars: int = 1,
    max_stars: int = 5,
    max_results: int = 5,
) -> dict:
    """Search hotels. Returns 'options' sorted by price, 'cheapest_price_inr', 'nights'.

    Args:
        destination_city: e.g. 'Dubai'.
        check_in / check_out: ISO dates YYYY-MM-DD.
        adults, children, child_ages: Occupancy.
        nationality: Guest nationality (affects pricing).
        min_stars, max_stars: Star filter.
        max_results: Cap.
    """
    return _search_hotels(
        destination_city=destination_city,
        check_in=check_in, check_out=check_out,
        adults=adults, children=children, child_ages=child_ages,
        nationality=nationality,
        min_stars=min_stars, max_stars=max_stars,
        max_results=max_results,
    )


@tool
def search_tours(
    destination_city: str,
    travel_date: Optional[str] = None,
    tour_category_id: int = 0,
    max_results: int = 5,
) -> dict:
    """Search tours/activities. tour_category_id=0 means all categories."""
    return _search_tours(
        destination_city=destination_city,
        travel_date=travel_date,
        tour_category_id=tour_category_id,
        max_results=max_results,
    )


@tool
def get_tour_details(tour_id: int) -> dict:
    """Fetch full details for a specific tour."""
    return _get_tour_details(tour_id=tour_id)


@tool
def search_airport_transfer_dubai(
    hotel_lat: float,
    hotel_lng: float,
    arrival_date: str,
    arrival_time: str = "10:00:00",
    return_date: Optional[str] = None,
    return_time: str = "10:00:00",
    adults: int = 1,
) -> dict:
    """Search transfers between Dubai International Airport (DXB) and a hotel.

    Pass return_date to make it round-trip (recommended).
    """
    return _search_airport_transfer_dubai(
        hotel_lat=hotel_lat, hotel_lng=hotel_lng,
        arrival_date=arrival_date, arrival_time=arrival_time,
        return_date=return_date, return_time=return_time,
        adults=adults,
    )


@tool
def search_restaurants(
    destination_city: str,
    search_date: str,
    adults: int = 2,
    children: int = 0,
    max_results: int = 5,
) -> dict:
    """Search bookable restaurants in a city for a date."""
    return _search_restaurants(
        destination_city=destination_city, search_date=search_date,
        adults=adults, children=children, max_results=max_results,
    )


@tool
def get_visa_info(
    destination_country: str = "UAE",
    nationality_country: str = "India",
    travel_date: Optional[str] = None,
    adults: int = 1,
    children: int = 0,
) -> dict:
    """Get visa pricing/info. India→UAE visa is mandatory. Call this early."""
    return _get_visa_info(
        destination_country=destination_country,
        nationality_country=nationality_country,
        travel_date=travel_date,
        adults=adults, children=children,
    )


@tool
def list_packages(
    destination_city: str,
    check_in: str,
    check_out: str,
    adults: int = 2,
    children: int = 0,
    child_ages: Optional[list[int]] = None,
    max_results: int = 5,
) -> dict:
    """List pre-built static packages. Packages bundle flight+hotel+tours at a discount."""
    return _list_packages(
        destination_city=destination_city,
        check_in=check_in, check_out=check_out,
        adults=adults, children=children, child_ages=child_ages,
        max_results=max_results,
    )


ALL_TOOLS = [
    search_flights,
    search_hotels,
    search_tours,
    get_tour_details,
    search_airport_transfer_dubai,
    search_restaurants,
    get_visa_info,
    list_packages,
]
