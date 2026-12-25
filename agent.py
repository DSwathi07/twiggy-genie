import json
import os
import re
from typing import Any, Dict, List
from sqlalchemy.orm import Session

from database import User
from services import (
    add_to_cart_service,
    cancel_order_service,
    get_menu_service,
    place_order_service,
    preview_order_service,
    search_restaurants_service,
    track_order_service,
    view_cart_service,
)


def run_genie_turn(db: Session, user: User, message: str, history: List[dict]) -> Dict[str, Any]:
    """
    Runs one Genie conversational turn using the exact same service/MCP tools.
    Returns: {"reply": str, "tool_calls": [...], "cart": {...}}
    """
    text = message.strip().lower()
    tool_calls = []

    def call_tool(name: str, args: dict):
        if name == "search_restaurants":
            out = search_restaurants_service(
                db,
                user,
                city=args.get("city"),
                cuisine=args.get("cuisine"),
                min_rating=args.get("min_rating"),
                only_open=args.get("only_open", True),
            )
        elif name == "get_menu":
            out = get_menu_service(
                db,
                user,
                restaurant_id=args["restaurant_id"],
                veg_only=args.get("veg_only", False),
                max_price=args.get("max_price"),
                max_spice=args.get("max_spice"),
            )
        elif name == "add_to_cart":
            out = add_to_cart_service(db, user, args["dish_id"], args.get("quantity", 1))
        elif name == "view_cart":
            out = view_cart_service(db, user)
        elif name == "preview_order":
            out = preview_order_service(db, user)
        elif name == "place_order":
            out = place_order_service(
                db,
                user,
                confirmation_id=args.get("confirmation_id", ""),
                confirm_high_value=args.get("confirm_high_value", False),
            )
        elif name == "track_order":
            out = track_order_service(db, user, args["order_id"])
        elif name == "cancel_order":
            out = cancel_order_service(db, user, args["order_id"])
        else:
            out = {"error": f"Unknown tool: {name}"}

        tool_calls.append({"tool": name, "arguments": args, "result": out})
        return out

    # 1. Track / Cancel
    ord_match = re.search(r"(ord-[a-z0-9]+)", text, re.IGNORECASE)
    if "cancel" in text and ord_match:
        res = call_tool("cancel_order", {"order_id": ord_match.group(1).upper()})
        reply = f"Order status: {res.get('status', res.get('error'))}"
        return {"reply": reply, "tool_calls": tool_calls, "cart": view_cart_service(db, user)}

    if "track" in text and ord_match:
        res = call_tool("track_order", {"order_id": ord_match.group(1).upper()})
        reply = f"Order {res.get('order_id', '')} is currently **{res.get('status', res.get('error'))}**."
        return {"reply": reply, "tool_calls": tool_calls, "cart": view_cart_service(db, user)}

    # 2. Confirm / Place order
    if text in ("yes", "confirm", "place order", "confirm order", "yes confirm"):
        cart = call_tool("view_cart", {})
        if not cart["items"]:
            return {
                "reply": "Your cart is empty! Tell me what you'd like to eat first.",
                "tool_calls": tool_calls,
                "cart": cart,
            }
        prev = call_tool("preview_order", {})
        if "error" in prev:
            return {"reply": prev["error"], "tool_calls": tool_calls, "cart": cart}

        if prev.get("requires_high_value_confirm"):
            return {
                "reply": (
                    f"⚠️ Your order total is **₹{prev['total_amount']}** (above ₹2,000). "
                    f"Confirmation ID: `{prev['confirmation_id']}`. "
                    "Please reply **yes high value** to explicitly confirm placing this order."
                ),
                "tool_calls": tool_calls,
                "cart": cart,
            }

        placed = call_tool("place_order", {"confirmation_id": prev["confirmation_id"]})
        if "error" in placed:
            reply = placed["error"]
        else:
            reply = f"Order placed! ID: **`{placed['order_id']}`** | Total: **₹{placed['total_amount']}** | Status: **{placed['status']}**."
        return {"reply": reply, "tool_calls": tool_calls, "cart": view_cart_service(db, user)}

    if "yes high value" in text:
        prev = call_tool("preview_order", {})
        placed = call_tool(
            "place_order",
            {"confirmation_id": prev["confirmation_id"], "confirm_high_value": True},
        )
        reply = (
            placed["error"]
            if "error" in placed
            else f"High-value order confirmed! ID: **`{placed['order_id']}`** | Total: **₹{placed['total_amount']}**."
        )
        return {"reply": reply, "tool_calls": tool_calls, "cart": view_cart_service(db, user)}

    # 3. View cart / preview
    if "cart" in text or "preview" in text or "checkout" in text:
        cart = call_tool("view_cart", {})
        if not cart["items"]:
            return {"reply": "Your cart is currently empty.", "tool_calls": tool_calls, "cart": cart}
        lines = [f"- {i['name']} × {i['quantity']} = ₹{i['line_total']}" for i in cart["items"]]
        reply = (
            "Here's your cart preview:\n"
            + "\n".join(lines)
            + f"\n\n**Total: ₹{cart['total_amount']}**. Reply **yes** to place the order!"
        )
        return {"reply": reply, "tool_calls": tool_calls, "cart": cart}

    # 4. Direct add by Dish ID (e.g. "add D0001")
    dish_match = re.search(r"\b(d\d{4})\b", text, re.IGNORECASE)
    if dish_match:
        dish_id = dish_match.group(1).upper()
        qty_match = re.search(r"\b(\d+)\b", text)
        qty = int(qty_match.group(1)) if qty_match else 1
        res = call_tool("add_to_cart", {"dish_id": dish_id, "quantity": qty})
        if "error" in res:
            reply = f"🛡️ Guardrail blocked this item: {res['error']}"
        else:
            reply = f"Added **{res['dish_name']}** (×{qty}) to your cart. Total: **₹{res['cart']['total_amount']}**. Say **preview** or **yes** to order!"
        return {"reply": reply, "tool_calls": tool_calls, "cart": view_cart_service(db, user)}

    # 5. Menu by Restaurant ID (e.g. "menu R001")
    rest_match = re.search(r"\b(r\d{3})\b", text, re.IGNORECASE)
    if rest_match:
        rest_id = rest_match.group(1).upper()
        res = call_tool("get_menu", {"restaurant_id": rest_id})
        if "error" in res:
            return {"reply": res["error"], "tool_calls": tool_calls, "cart": view_cart_service(db, user)}
        allowed = [d for d in res["dishes"] if d["allowed_for_user"]][:5]
        lines = [f"- `{d['id']}` **{d['name']}** — ₹{d['price']} (ETA {d['eta_minutes']}m, spice {d['spice_level']}/5)" for d in allowed]
        reply = f"Safe dishes from **{res['restaurant']['name']}** (filtered for your diet & allergens):\n" + "\n".join(lines) + "\n\nSay e.g. `add D0001` to add to cart!"
        return {"reply": reply, "tool_calls": tool_calls, "cart": view_cart_service(db, user)}

    # 6. Ambiguous request -> 1 clarifying question (M4)
    if text in ("hi", "hello", "hey", "order food", "i'm hungry", "im hungry", "food"):
        return {
            "reply": "Hi! What cuisine or dish are you craving today, and do you have a budget in mind?",
            "tool_calls": tool_calls,
            "cart": view_cart_service(db, user),
        }

    # 7. Search restaurants with extracted budget / cuisine
    budget_match = re.search(r"(?:under|below|max|₹|rs\.?)\s*(\d+)", text)
    max_price = int(budget_match.group(1)) if budget_match else None
    cuisine = None
    for c in ["south indian", "north indian", "biryani", "chinese", "italian", "pizza", "burger", "continental", "street food", "desserts"]:
        if c in text:
            cuisine = c
            break

    res = call_tool("search_restaurants", {"city": user.city, "cuisine": cuisine, "only_open": True})
    restaurants = res.get("restaurants", [])[:3]
    if not restaurants:
        return {
            "reply": f"I couldn't find matching open restaurants in {user.city}. Would you like to try a different cuisine?",
            "tool_calls": tool_calls,
            "cart": view_cart_service(db, user),
        }

    lines = [
        f"- `{r['id']}` **{r['name']}** ({r['cuisine']}, {r['rating']}⭐, ~{r['estimated_eta_minutes']}m ETA)"
        for r in restaurants
    ]
    reply = (
        f"Here are top open spots in **{user.city}**"
        + (f" for **{cuisine}**" if cuisine else "")
        + (f" under **₹{max_price}**" if max_price else "")
        + ":\n"
        + "\n".join(lines)
        + "\n\nReply with a restaurant ID like `menu R001` to see safe dishes!"
    )
    return {"reply": reply, "tool_calls": tool_calls, "cart": view_cart_service(db, user)}