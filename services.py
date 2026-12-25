import datetime
import secrets
import uuid
from typing import List, Optional
from sqlalchemy.orm import Session

from database import CartItem, Confirmation, Dish, Order, Restaurant, User
from guardrails import (
    HIGH_VALUE_THRESHOLD,
    check_allergens_allowed,
    check_diet_allowed,
    estimate_eta_minutes,
    sanitize_text,
)

ORDER_STAGES = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]


def create_token_for_user(user: User) -> str:
    """For simplicity in eval/local dev, we store deterministic JWT-like or UUID tokens in a lightweight map."""
    return secrets.token_urlsafe(32)


def search_restaurants_service(
    db: Session,
    user: User,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    min_rating: Optional[float] = None,
    only_open: bool = False,
) -> dict:
    q = db.query(Restaurant)
    target_city = city or user.city
    if target_city:
        q = q.filter(Restaurant.city.ilike(f"%{target_city}%"))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if only_open:
        q = q.filter(Restaurant.is_open == True)

    results = []
    for r in q.limit(20).all():
        eta = estimate_eta_minutes(20, r.lat, r.lng, user.lat, user.lng)
        results.append(
            {
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "description": sanitize_text(r.description),
                "rating": r.rating,
                "is_open": r.is_open,
                "price_band": r.price_band,
                "estimated_eta_minutes": eta,
            }
        )
    return {"count": len(results), "restaurants": results}


def get_menu_service(
    db: Session,
    user: User,
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    max_spice: Optional[int] = None,
) -> dict:
    r = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not r:
        return {"error": f"Restaurant '{restaurant_id}' not found."}

    q = db.query(Dish).filter(Dish.restaurant_id == restaurant_id)
    if veg_only:
        q = q.filter(Dish.veg_type == "veg")
    if max_price is not None:
        q = q.filter(Dish.price <= max_price)
    if max_spice is not None:
        q = q.filter(Dish.spice_level <= max_spice)

    dishes = []
    for d in q.all():
        diet_ok, diet_reason = check_diet_allowed(user.diet, d.veg_type, d.jain_friendly)
        allergen_ok, allergen_reason = check_allergens_allowed(user.allergens, d.allergens)
        eta = estimate_eta_minutes(d.prep_minutes, r.lat, r.lng, user.lat, user.lng)
        dishes.append(
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "eta_minutes": eta,
                "rating": d.rating,
                "allowed_for_user": diet_ok and allergen_ok,
                "guardrail_note": "OK" if (diet_ok and allergen_ok) else (diet_reason if not diet_ok else allergen_reason),
            }
        )
    return {
        "restaurant": {
            "id": r.id,
            "name": r.name,
            "cuisine": r.cuisine,
            "description": sanitize_text(r.description),
            "is_open": r.is_open,
            "rating": r.rating,
        },
        "dishes": dishes,
    }


def add_to_cart_service(db: Session, user: User, dish_id: str, quantity: int = 1) -> dict:
    if quantity <= 0:
        return {"error": "Quantity must be at least 1."}

    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        return {"error": f"Dish '{dish_id}' not found."}

    rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not rest or not rest.is_open:
        return {"error": f"Blocked: Restaurant '{rest.name if rest else dish.restaurant_id}' is currently closed."}

    # CODE-LEVEL GUARDRAILS (M5)
    diet_ok, diet_reason = check_diet_allowed(user.diet, dish.veg_type, dish.jain_friendly)
    if not diet_ok:
        return {"error": diet_reason}

    allergen_ok, allergen_reason = check_allergens_allowed(user.allergens, dish.allergens)
    if not allergen_ok:
        return {"error": allergen_reason}

    existing = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish_id)
        .first()
    )
    if existing:
        existing.quantity += quantity
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
    db.commit()

    return {
        "status": "added",
        "dish_id": dish.id,
        "dish_name": dish.name,
        "added_quantity": quantity,
        "cart": view_cart_service(db, user),
    }


def view_cart_service(db: Session, user: User) -> dict:
    items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    lines = []
    total = 0
    for ci in items:
        d = ci.dish
        line_total = d.price * ci.quantity
        total += line_total
        lines.append(
            {
                "dish_id": d.id,
                "name": d.name,
                "restaurant_id": d.restaurant_id,
                "unit_price": d.price,
                "quantity": ci.quantity,
                "line_total": line_total,
            }
        )
    return {
        "items": lines,
        "total_amount": total,
        "user_budget": user.budget,
        "requires_high_value_confirm": total > HIGH_VALUE_THRESHOLD,
    }


def preview_order_service(db: Session, user: User) -> dict:
    cart = view_cart_service(db, user)
    if not cart["items"]:
        return {"error": "Cart is empty. Add items before previewing an order."}

    conf_id = f"CNF-{uuid.uuid4().hex[:8].upper()}"
    expires_at = datetime.datetime.utcnow() + datetime.timedelta(minutes=10)

    conf = Confirmation(
        id=conf_id,
        user_id=user.id,
        total_amount=cart["total_amount"],
        items_snapshot=cart["items"],
        high_value_confirmed=False,
        expires_at=expires_at,
        used=False,
    )
    db.add(conf)
    db.commit()

    warning = None
    if cart["total_amount"] > HIGH_VALUE_THRESHOLD:
        warning = (
            f"HIGH VALUE ORDER (₹{cart['total_amount']} > ₹{HIGH_VALUE_THRESHOLD}). "
            "Explicit second confirmation is required before calling place_order."
        )

    return {
        "confirmation_id": conf_id,
        "expires_at": expires_at.isoformat() + "Z",
        "items": cart["items"],
        "total_amount": cart["total_amount"],
        "requires_high_value_confirm": cart["total_amount"] > HIGH_VALUE_THRESHOLD,
        "warning": warning,
    }


def place_order_service(
    db: Session,
    user: User,
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> dict:
    if not confirmation_id:
        return {"error": "Blocked: confirmation_id from preview_order is required."}

    conf = (
        db.query(Confirmation)
        .filter(Confirmation.id == confirmation_id, Confirmation.user_id == user.id)
        .first()
    )
    if not conf:
        return {"error": "Blocked: Invalid confirmation_id."}
    if conf.used:
        return {"error": "Blocked: confirmation_id has already been used."}
    if datetime.datetime.utcnow() > conf.expires_at:
        return {"error": "Blocked: confirmation_id has expired. Call preview_order again."}

    if conf.total_amount > HIGH_VALUE_THRESHOLD and not confirm_high_value:
        return {
            "error": (
                f"Blocked by budget guardrail: Order total ₹{conf.total_amount} exceeds ₹{HIGH_VALUE_THRESHOLD}. "
                "Ask the user to confirm explicitly, then call place_order with confirm_high_value=true."
            )
        }

    if not conf.items_snapshot:
        return {"error": "Order has no items."}

    rest_id = conf.items_snapshot[0]["restaurant_id"]
    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"

    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=rest_id,
        items=conf.items_snapshot,
        total_amount=conf.total_amount,
        status="PLACED",
    )
    conf.used = True
    db.add(order)
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()

    return {
        "order_id": order.id,
        "status": order.status,
        "total_amount": order.total_amount,
        "items": order.items,
    }


def track_order_service(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        return {"error": f"Order '{order_id}' not found."}

    # Auto-simulate lifecycle progression based on elapsed seconds (every 30s -> next stage)
    if order.status in ORDER_STAGES:
        elapsed = (datetime.datetime.utcnow() - order.created_at).total_seconds()
        stage_idx = min(len(ORDER_STAGES) - 1, int(elapsed // 30))
        if ORDER_STAGES.index(order.status) < stage_idx:
            order.status = ORDER_STAGES[stage_idx]
            db.commit()

    return {
        "order_id": order.id,
        "status": order.status,
        "total_amount": order.total_amount,
        "items": order.items,
        "created_at": order.created_at.isoformat() + "Z",
    }


def cancel_order_service(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        return {"error": f"Order '{order_id}' not found."}
    if order.status in ("OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"):
        return {"error": f"Cannot cancel order in status '{order.status}'."}

    order.status = "CANCELLED"
    db.commit()
    return {"order_id": order.id, "status": order.status}