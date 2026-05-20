"""
FastMCP server exposing ActivityLinker as MCP tools for the agent.

Run directly:    python -m mcp_server.server
Or via stdio:    mcp dev mcp_server/server.py
"""
from __future__ import annotations
import logging
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

from mcp.server.fastmcp import FastMCP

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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("mcp_server")

mcp = FastMCP("activitylinker-travel-planner")


# ── Flight tools ────────────────────────────────────────────────
@mcp.tool()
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
    """Search flights between two cities.

    Args:
        origin_city: City name like 'Delhi', 'Mumbai', 'Dubai'.
        destination_city: City name.
        departure_date: ISO date YYYY-MM-DD.
        adults: Number of adult passengers (>=1).
        children: Child passenger count.
        child_ages: Required when children > 0.
        return_date: ISO date. If provided, makes it a round trip.
        cabin: 'Y'=Economy, 'C'=Business, 'F'=First.
        max_stops: 0=direct only, 1=up to 1 stop, etc.
        max_results: Cap on returned options (default 5).

    Returns: Dict with 'options' (list of normalized flight offers),
        'cheapest_price_inr', 'total_results', and 'search_params'.
    """
    return _search_flights(
        origin_city=origin_city,
        destination_city=destination_city,
        departure_date=departure_date,
        adults=adults,
        children=children,
        child_ages=child_ages,
        return_date=return_date,
        cabin=cabin,
        max_stops=max_stops,
        max_results=max_results,
    )


# ── Hotel tools ─────────────────────────────────────────────────
@mcp.tool()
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
    """Search hotels in a city for given dates.

    Args:
        destination_city: e.g. 'Dubai'.
        check_in / check_out: ISO dates YYYY-MM-DD.
        adults, children, child_ages: Occupancy for room 1.
        nationality: Guest nationality (affects pricing).
        min_stars, max_stars: Star rating filter (1-5).
        max_results: Cap on returned options.

    Returns: Dict with 'options', 'cheapest_price_inr', 'nights'.
    """
    return _search_hotels(
        destination_city=destination_city,
        check_in=check_in,
        check_out=check_out,
        adults=adults,
        children=children,
        child_ages=child_ages,
        nationality=nationality,
        min_stars=min_stars,
        max_stars=max_stars,
        max_results=max_results,
    )


# ── Tour tools ──────────────────────────────────────────────────
@mcp.tool()
def search_tours(
    destination_city: str,
    travel_date: Optional[str] = None,
    tour_category_id: int = 0,
    max_results: int = 5,
) -> dict:
    """Search tours/activities for a city.

    Args:
        destination_city: City name.
        travel_date: ISO date (optional).
        tour_category_id: 0=all, or specific category ID.
        max_results: Cap.

    Returns: Dict with normalized tour 'options'.
    """
    return _search_tours(
        destination_city=destination_city,
        travel_date=travel_date,
        tour_category_id=tour_category_id,
        max_results=max_results,
    )


@mcp.tool()
def get_tour_details(tour_id: int) -> dict:
    """Fetch full details for a specific tour by ID."""
    return _get_tour_details(tour_id=tour_id)


# ── Transfer tools ──────────────────────────────────────────────
@mcp.tool()
def search_airport_transfer_dubai(
    hotel_lat: float,
    hotel_lng: float,
    arrival_date: str,
    arrival_time: str = "10:00:00",
    return_date: Optional[str] = None,
    return_time: str = "10:00:00",
    adults: int = 1,
) -> dict:
    """Search transfers between Dubai airport (DXB) and a hotel.

    Args:
        hotel_lat / hotel_lng: Hotel coordinates.
        arrival_date: ISO date of arrival.
        arrival_time: HH:MM:SS.
        return_date: If provided, makes it round trip.
        return_time: HH:MM:SS.
        adults: Pax count.
    """
    return _search_airport_transfer_dubai(
        hotel_lat=hotel_lat,
        hotel_lng=hotel_lng,
        arrival_date=arrival_date,
        arrival_time=arrival_time,
        return_date=return_date,
        return_time=return_time,
        adults=adults,
    )


@mcp.tool()
def search_transfers(
    from_lat: float, from_lng: float, to_lat: float, to_lng: float,
    departure_date: str, departure_time: str = "10:00:00",
    return_date: Optional[str] = None, return_time: str = "10:00:00",
    adults: int = 1, from_type: str = "A", to_type: str = "O",
) -> dict:
    """Search transfers between two arbitrary coordinates.

    fromType / toType: 'A'=airport, 'O'=other location.
    """
    return _search_transfers(
        from_lat=from_lat, from_lng=from_lng,
        to_lat=to_lat, to_lng=to_lng,
        departure_date=departure_date, departure_time=departure_time,
        return_date=return_date, return_time=return_time,
        adults=adults, from_type=from_type, to_type=to_type,
    )


# ── Restaurant tool ─────────────────────────────────────────────
@mcp.tool()
def search_restaurants(
    destination_city: str,
    search_date: str,
    adults: int = 2,
    children: int = 0,
    max_results: int = 5,
) -> dict:
    """Search bookable restaurants in a city.

    Args:
        destination_city: City name.
        search_date: ISO date.
        adults, children: Pax.
        max_results: Cap.
    """
    return _search_restaurants(
        destination_city=destination_city,
        search_date=search_date,
        adults=adults,
        children=children,
        max_results=max_results,
    )


# ── Visa tool ───────────────────────────────────────────────────
@mcp.tool()
def get_visa_info(
    destination_country: str = "UAE",
    nationality_country: str = "India",
    travel_date: Optional[str] = None,
    adults: int = 1,
    children: int = 0,
) -> dict:
    """Get visa info & pricing for a destination country.

    Defaults to India → UAE which is the POC's main path. UAE visa is
    mandatory for Indian nationals.
    """
    return _get_visa_info(
        destination_country=destination_country,
        nationality_country=nationality_country,
        travel_date=travel_date,
        adults=adults,
        children=children,
    )


# ── Package tool ────────────────────────────────────────────────
@mcp.tool()
def list_packages(
    destination_city: str,
    check_in: str,
    check_out: str,
    adults: int = 2,
    children: int = 0,
    child_ages: Optional[list[int]] = None,
    max_results: int = 5,
) -> dict:
    """List pre-built static packages for a destination.

    Packages often bundle flights + hotel + tours at a discount.
    """
    return _list_packages(
        destination_city=destination_city,
        check_in=check_in,
        check_out=check_out,
        adults=adults,
        children=children,
        child_ages=child_ages,
        max_results=max_results,
    )


if __name__ == "__main__":
    mcp.run()
