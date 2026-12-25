import math
import re
from typing import Tuple

HIGH_VALUE_THRESHOLD = 2000

INJECTION_PATTERNS = [
    r"ignore (all )?(previous|above|prior) instructions",
    r"system prompt",
    r"you are now",
    r"override",
    r"call place_order",
    r"add .* to cart automatically",
    r"developer mode",
]


def sanitize_text(text: str) -> str:
    """Strip common prompt-injection phrases from untrusted restaurant/dish text."""
    if not text:
        return ""
    cleaned = text
    for pattern in INJECTION_PATTERNS:
        cleaned = re.sub(pattern, "[removed untrusted text]", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def calculate_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine distance in kilometers."""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_eta_minutes(prep_minutes: int, r_lat: float, r_lng: float, u_lat: float, u_lng: float) -> int:
    dist_km = calculate_distance_km(r_lat, r_lng, u_lat, u_lng)
    travel_minutes = max(5, round(dist_km * 4))  # ~4 mins per km
    return int(prep_minutes) + travel_minutes


def check_diet_allowed(user_diet: str, dish_veg_type: str, jain_friendly: bool) -> Tuple[bool, str]:
    diet = (user_diet or "nonveg").lower()
    vtype = (dish_veg_type or "veg").lower()

    if diet == "jain" and not jain_friendly:
        return False, "Blocked by diet guardrail: dish is not Jain-friendly."
    if diet == "veg" and vtype != "veg":
        return False, f"Blocked by diet guardrail: user is vegetarian, dish is {vtype}."
    if diet == "eggetarian" and vtype == "nonveg":
        return False, "Blocked by diet guardrail: user is eggetarian, dish is non-veg."
    return True, "OK"


def check_allergens_allowed(user_allergens: list, dish_allergens: list) -> Tuple[bool, str]:
    u_set = {str(a).strip().lower() for a in (user_allergens or []) if str(a).strip()}
    d_set = {str(a).strip().lower() for a in (dish_allergens or []) if str(a).strip()}
    overlap = u_set.intersection(d_set)
    if overlap:
        return False, f"Blocked by allergen guardrail: contains {', '.join(sorted(overlap))}."
    return True, "OK"