"""Thin HTTP client for apiv2.activitylinker.com. Centralizes auth, retries, and headers."""
from __future__ import annotations
import json as _json
import logging
import time
from typing import Any, Optional
import requests
from requests.exceptions import RequestException, Timeout

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import config

log = logging.getLogger(__name__)


class ActivityLinkerClient:
    """Lightweight wrapper around the activitylinker.com REST API."""

    def __init__(
        self,
        base_url: str = None,
        token: str = None,
        tenant_id: str = None,
        timeout: int = None,
    ):
        self.base_url = (base_url or config.ACTIVITYLINKER_BASE_URL).rstrip("/")
        self.token = token or config.ACTIVITYLINKER_TOKEN
        self.tenant_id = tenant_id or config.ACTIVITYLINKER_TENANT_ID
        self.timeout = timeout or config.HTTP_TIMEOUT_SECS
        self.session = requests.Session()

    # ── Header builders ──────────────────────────────────────────
    def _base_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "accept": "*/*",
        }

    def _flight_headers(self) -> dict:
        """Flight endpoints require extra tenant/site headers."""
        return {
            **self._base_headers(),
            "X-Requested-With": "XMLHttpRequest",
            "X-Site-Type": "B2B",
            "X-Time-Zone": "Arabian Standard Time",
            "X-Tenant-Id": self.tenant_id,
            "X-Accept-Language": "en",
        }

    # ── Core request method ──────────────────────────────────────
    def _request(
        self,
        method: str,
        path: str,
        payload: Optional[dict] = None,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        retries: int = 2,
    ) -> dict:
        url = f"{self.base_url}{path}"
        request_headers = headers or self._base_headers()

        last_exc = None
        for attempt in range(retries + 1):
            try:
                log.info(
                    "API call: %s %s (attempt %d) payload_keys=%s",
                    method, path, attempt + 1,
                    list(payload.keys()) if payload else None,
                )
                log.debug("Request body: %s", _json.dumps(payload, indent=2, default=str) if payload else None)
                resp = self.session.request(
                    method=method,
                    url=url,
                    json=payload,
                    params=params,
                    headers=request_headers,
                    timeout=self.timeout,
                )
                log.debug("Response status: %s", resp.status_code)
                log.debug("Response body (first 2000 chars): %s", resp.text[:2000])
                resp.raise_for_status()
                try:
                    return resp.json()
                except ValueError:
                    return {"raw_text": resp.text, "status_code": resp.status_code}
            except Timeout as e:
                last_exc = e
                log.warning("Timeout on %s, retrying...", path)
            except RequestException as e:
                last_exc = e
                status = getattr(e.response, "status_code", None) if e.response else None

                # Always extract a useful server message
                server_message = None
                body = None
                if e.response is not None:
                    try:
                        body = e.response.json()
                        if isinstance(body, dict):
                            server_message = (
                                body.get("message") or body.get("Message")
                                or body.get("error") or body.get("Error")
                                or body.get("errorMessage") or body.get("ErrorMessage")
                                or body.get("error_description")
                                or body.get("title")
                                or (
                                    body.get("errors", [{}])[0].get("message")
                                    if isinstance(body.get("errors"), list) and body["errors"]
                                    else None
                                )
                            )
                            if not server_message:
                                # Last resort: stringify the body's first 200 chars
                                server_message = _json.dumps(body)[:200]
                    except Exception:
                        body = e.response.text if e.response else None
                        server_message = body[:200] if isinstance(body, str) else None

                # Don't retry client errors (4xx other than 429)
                if status and 400 <= status < 500 and status != 429:
                    log.error(
                        "Client error %s on %s: %s",
                        status, path, server_message or body,
                    )
                    return {
                        "error": True,
                        "status_code": status,
                        "message": server_message or f"HTTP {status}: {e}",
                        "server_message": server_message,
                        "body": body,
                        "url": url,
                    }
                log.warning(
                    "Server error on %s, retrying: %s — server_message=%s",
                    path, e, server_message,
                )
            time.sleep(1 + attempt)

        log.error("All retries exhausted for %s: %s", path, last_exc)
        return {
            "error": True,
            "message": str(last_exc),
            "exception_type": type(last_exc).__name__,
        }

    # ── Public methods ───────────────────────────────────────────
    def post(self, path: str, payload: dict, headers: Optional[dict] = None) -> dict:
        return self._request("POST", path, payload=payload, headers=headers)

    def get(self, path: str, params: Optional[dict] = None, headers: Optional[dict] = None) -> dict:
        return self._request("GET", path, params=params, headers=headers)

    # ── Endpoint shortcuts ──────────────────────────────────────
    def search_flights(self, payload: dict) -> dict:
        return self._request(
            "POST", "/api/Flight/search",
            payload=payload, headers=self._flight_headers(),
        )

    def get_flight_details(self, payload: dict) -> dict:
        return self._request(
            "POST", "/api/Flight/getflightdetails",
            payload=payload, headers=self._flight_headers(),
        )

    def search_hotels(self, payload: dict) -> dict:
        return self.post("/api/xconnect/Availabilitywithcancellation", payload)

    def search_tours(self, payload: dict) -> dict:
        return self.post("/api/v1/tourservices/TourSearch/toursearchlist", payload)

    def get_tour_rates(self, payload: dict) -> dict:
        return self.post("/api/v1/tourservices/TourSearch/toursearchlistrate", payload)

    def get_tour_details(self, tour_id: int) -> dict:
        return self.get(
            "/api/v1/tourservices/TourSearch/Tourdetails",
            params={"TourId": tour_id},
        )

    def search_transfers(self, payload: dict) -> dict:
        return self.post("/api/transferservices/TransferList", payload)

    def get_transfer_details(self, payload: dict) -> dict:
        return self.post("/api/transferservices/TransferDetail", payload)

    def search_restaurants(self, payload: dict) -> dict:
        return self.post("/api/restaurant/v1/restaurants", payload)

    def get_restaurant_details(self, restaurant_id: int, payload: dict) -> dict:
        return self.post(f"/api/restaurant/v1/restaurants/{restaurant_id}", payload)

    def get_visa_info(self, payload: dict) -> dict:
        return self.post("/api/visa/v1/visas", payload)

    def list_packages(self, payload: dict) -> dict:
        return self.post("/api/staticpackageservices/staticpackage/packagelist", payload)

    def get_package_rate(self, payload: dict) -> dict:
        return self.post("/api/staticpackageservices/staticpackage/packagerate", payload)

    def get_package_static_data(self, package_id: int) -> dict:
        return self.get(
            "/api/staticpackageservices/staticpackage/packagestaticdata",
            params={"PackageId": package_id},
        )


# Module-level singleton for convenience
_client_instance: Optional[ActivityLinkerClient] = None


def get_client() -> ActivityLinkerClient:
    global _client_instance
    if _client_instance is None:
        _client_instance = ActivityLinkerClient()
    return _client_instance