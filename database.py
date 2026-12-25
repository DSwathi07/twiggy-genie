import datetime
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

DATABASE_URL = "sqlite:///./twiggy.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=True)
    password_hash = Column(String, nullable=True)
    name = Column(String, default="Guest")
    address = Column(String, default="HITEC City, Hyderabad")
    lat = Column(Float, default=17.4435)
    lng = Column(Float, default=78.3772)
    city = Column(String, default="Hyderabad")
    diet = Column(String, default="nonveg")  # veg | jain | eggetarian | nonveg
    allergens = Column(JSON, default=list)   # e.g. ["peanuts", "dairy"]
    budget = Column(Integer, default=500)


class Restaurant(Base):
    __tablename__ = "restaurants"
    id = Column(String, primary_key=True, index=True)  # R001 to R120
    name = Column(String, index=True)
    city = Column(String, index=True)
    cuisine = Column(String, index=True)
    description = Column(Text, default="")
    lat = Column(Float)
    lng = Column(Float)
    rating = Column(Float)
    open_hours = Column(String)
    is_open = Column(Boolean, default=True)
    price_band = Column(Integer)
    dishes = relationship("Dish", back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"
    id = Column(String, primary_key=True, index=True)  # D0001 to D3000
    restaurant_id = Column(String, ForeignKey("restaurants.id"), index=True)
    name = Column(String, index=True)
    veg_type = Column(String)  # veg | egg | nonveg
    jain_friendly = Column(Boolean, default=False)
    spice_level = Column(Integer, default=1)
    allergens = Column(JSON, default=list)
    price = Column(Integer)
    prep_minutes = Column(Integer)
    rating = Column(Float)
    restaurant = relationship("Restaurant", back_populates="dishes")


class CartItem(Base):
    __tablename__ = "cart_items"
    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    dish_id = Column(String, ForeignKey("dishes.id"))
    quantity = Column(Integer, default=1)
    dish = relationship("Dish")


class Confirmation(Base):
    __tablename__ = "confirmations"
    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    total_amount = Column(Integer)
    items_snapshot = Column(JSON)
    high_value_confirmed = Column(Boolean, default=False)
    expires_at = Column(DateTime)
    used = Column(Boolean, default=False)


class Order(Base):
    __tablename__ = "orders"
    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    restaurant_id = Column(String, ForeignKey("restaurants.id"))
    items = Column(JSON)
    total_amount = Column(Integer)
    status = Column(String, default="PLACED")  # PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED | CANCELLED
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()