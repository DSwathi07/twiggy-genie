import hashlib
import secrets
import uuid
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import SessionLocal, User, get_db, init_db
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

init_db()

app = FastAPI(title="Twiggy Genie API & MCP Server", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory token store (maps bearer token -> user_id)
TOKEN_STORE: dict[str, str] = {}


def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Bearer token.")
    token = authorization.replace("Bearer ", "").strip()
    user_id = TOKEN_STORE.get(token)
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid or expired token.")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")
    return user


# --- Pydantic Schemas ---
class EvalTokenRequest(BaseModel):
    diet: str = "nonveg"
    allergens: List[str] = []
    city: str = "Hyderabad"
    budget: int = 500


class SignupRequest(BaseModel):
    email: str
    password: str
    name: str = "User"
    address: str = "HITEC City, Hyderabad"
    city: str = "Hyderabad"
    diet: str = "nonveg"
    allergens: List[str] = []
    budget: int = 500


class LoginRequest(BaseModel):
    email: str
    password: str


class AddCartRequest(BaseModel):
    dish_id: str
    quantity: int = 1


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


class MCPRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: Optional[int | str] = 1
    method: str
    params: Optional[dict] = None


# --- Health ---
@app.get("/")
def root():
    return {"status": "ok", "service": "Twiggy Genie API & MCP Server"}


# --- Required Eval Contract (M1 / Automated Tests) ---
@app.post("/api/eval/token")
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)):
    user_id = f"EVAL-{uuid.uuid4().hex[:8].upper()}"
    user = User(
        id=user_id,
        email=f"{user_id.lower()}@eval.twiggy.local",
        name="Eval User",
        city=payload.city,
        diet=payload.diet.lower(),
        allergens=[a.lower() for a in payload.allergens],
        budget=payload.budget,
    )
    db.add(user)
    db.commit()

    token = f"twg_{secrets.token_urlsafe(24)}"
    TOKEN_STORE[token] = user_id
    return {"token": token, "user_id": user_id}


# --- Standard Auth ---
@app.post("/api/auth/signup")
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=400, detail="Email already registered.")
    user_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
    user = User(
        id=user_id,
        email=payload.email,
        password_hash=hash_password(payload.password),
        name=payload.name,
        address=payload.address,
        city=payload.city,
        diet=payload.diet.lower(),
        allergens=[a.lower() for a in payload.allergens],
        budget=payload.budget,
    )
    db.add(user)
    db.commit()
    token = f"twg_{secrets.token_urlsafe(24)}"
    TOKEN_STORE[token] = user_id
    return {"token": token, "user_id": user_id}


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or user.password_hash != hash_password(payload.password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = f"twg_{secrets.token_urlsafe(24)}"
    TOKEN_STORE[token] = user.id
    return {"token": token, "user_id": user.id}


# --- Commerce REST API (M2) ---
@app.get("/api/restaurants")
def api_search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    min_rating: Optional[float] = None,
    only_open: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return search_restaurants_service(db, user, city, cuisine, min_rating, only_open)


@app.get("/api/restaurants/{restaurant_id}/menu")
def api_get_menu(
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    max_spice: Optional[int] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_menu_service(db, user, restaurant_id, veg_only, max_price, max_spice)


@app.post("/api/cart")
def api_add_to_cart(
    payload: AddCartRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return add_to_cart_service(db, user, payload.dish_id, payload.quantity)


@app.get("/api/cart")
def api_view_cart(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return view_cart_service(db, user)


@app.post("/api/orders/preview")
def api_preview_order(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return preview_order_service(db, user)


@app.post("/api/orders")
def api_place_order(
    payload: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return place_order_service(db, user, payload.confirmation_id, payload.confirm_high_value)


@app.get("/api/orders/{order_id}")
def api_track_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return track_order_service(db, user, order_id)


@app.post("/api/orders/{order_id}/cancel")
def api_cancel_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return cancel_order_service(db, user, order_id)


# --- MCP Server Endpoint (M3: Streamable HTTP JSON-RPC) ---
MCP_TOOLS = [
    {
        "name": "search_restaurants",
        "description": "Search restaurants by city, cuisine, minimum rating, and open status.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "cuisine": {"type": "string"},
                "min_rating": {"type": "number"},
                "only_open": {"type": "boolean"},
            },
        },
    },
    {
        "name": "get_menu",
        "description": "Get menu dishes for a restaurant ID (e.g. R001).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "restaurant_id": {"type": "string"},
                "veg_only": {"type": "boolean"},
                "max_price": {"type": "integer"},
                "max_spice": {"type": "integer"},
            },
            "required": ["restaurant_id"],
        },
    },
    {
        "name": "add_to_cart",
        "description": "Add a dish ID (e.g. D0001) to the authenticated user's cart. Enforces diet, allergen, and closed-restaurant guardrails.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dish_id": {"type": "string"},
                "quantity": {"type": "integer", "default": 1},
            },
            "required": ["dish_id"],
        },
    },
    {
        "name": "view_cart",
        "description": "View the current user's cart items and total.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "preview_order",
        "description": "Preview the cart and generate a confirmation_id required to place the order.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "place_order",
        "description": "Place an order using a valid confirmation_id from preview_order. For orders > ₹2000, confirm_high_value must be true.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "confirmation_id": {"type": "string"},
                "confirm_high_value": {"type": "boolean", "default": False},
            },
            "required": ["confirmation_id"],
        },
    },
    {
        "name": "track_order",
        "description": "Track an order status by order_id.",
        "inputSchema": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "cancel_order",
        "description": "Cancel an order by order_id if not yet out for delivery.",
        "inputSchema": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
]


@app.post("/mcp")
def mcp_endpoint(
    req: MCPRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if req.method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req.id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "twiggy-genie-mcp", "version": "1.0.0"},
            },
        }

    if req.method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req.id,
            "result": {"tools": MCP_TOOLS},
        }

    if req.method == "tools/call":
        params = req.params or {}
        name = params.get("name")
        args = params.get("arguments") or {}

        if name == "search_restaurants":
            out = search_restaurants_service(
                db, user, args.get("city"), args.get("cuisine"), args.get("min_rating"), bool(args.get("only_open", False))
            )
        elif name == "get_menu":
            out = get_menu_service(
                db, user, args["restaurant_id"], bool(args.get("veg_only", False)), args.get("max_price"), args.get("max_spice")
            )
        elif name == "add_to_cart":
            out = add_to_cart_service(db, user, args["dish_id"], int(args.get("quantity", 1)))
        elif name == "view_cart":
            out = view_cart_service(db, user)
        elif name == "preview_order":
            out = preview_order_service(db, user)
        elif name == "place_order":
            out = place_order_service(db, user, args.get("confirmation_id", ""), bool(args.get("confirm_high_value", False)))
        elif name == "track_order":
            out = track_order_service(db, user, args["order_id"])
        elif name == "cancel_order":
            out = cancel_order_service(db, user, args["order_id"])
        else:
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "error": {"code": -32601, "message": f"Unknown tool: {name}"},
            }

        import json
        return {
            "jsonrpc": "2.0",
            "id": req.id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                "isError": "error" in out,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": req.id,
        "error": {"code": -32601, "message": f"Unsupported method: {req.method}"},
    }