"""
FastAPI Backend for Simple Digital Bookstore
Implements RESTful API endpoints for product catalog and order management
"""
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Optional
import json
import os
import uuid
from datetime import datetime

app = FastAPI(title="Simple Digital Bookstore API", version="1.0.0")

# Enable CORS for frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data Models
class Product(BaseModel):
    """Product model matching FR-2.1.2 requirements"""
    title: str
    author: str
    imageUrl: str
    description: str
    price: float

class CartItem(BaseModel):
    """Cart item with title and quantity as per FR-2.4.3"""
    title: str
    quantity: int

class CustomerInfo(BaseModel):
    """Customer information for cash-on-delivery as per FR-2.3.2"""
    fullName: str
    shippingAddress: str
    phoneNumber: str

class OrderRequest(BaseModel):
    """Order request payload matching TS-4.2.2 specification"""
    items: List[CartItem]
    customerInfo: CustomerInfo

class OrderResponse(BaseModel):
    """Order response matching TS-4.2.2 response specification"""
    orderId: str
    message: str = "Order placed successfully."

class StoredOrder(BaseModel):
    """Complete order data for storage as per FR-2.4.3"""
    orderId: str
    items: List[CartItem]
    totalPrice: float
    customerInfo: CustomerInfo
    timestamp: str

# Fixed catalog of two books as per FR-2.1.1
PRODUCTS = [
    Product(
        title="The Great Gatsby",
        author="F. Scott Fitzgerald",
        imageUrl="https://images.unsplash.com/photo-1543002588-bfa74002ed7e?w=400",
        description="A classic American novel set in the Jazz Age, exploring themes of wealth, love, and the American Dream.",
        price=12.99
    ),
    Product(
        title="To Kill a Mockingbird",
        author="Harper Lee",
        imageUrl="https://images.unsplash.com/photo-1544947950-fa07a98d237f?w=400",
        description="A powerful story of racial injustice and childhood innocence in the American South during the 1930s.",
        price=14.99
    )
]

# File-based persistence path as per TS-4.2.3
ORDERS_FILE = "orders.json"

def load_orders() -> List[dict]:
    """Load orders from JSON file - implements NFR-3.3.1 data persistence"""
    if not os.path.exists(ORDERS_FILE):
        return []
    try:
        with open(ORDERS_FILE, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading orders: {e}")
        return []

def save_order(order: StoredOrder) -> None:
    """Save order to JSON file - implements FR-2.4.3 order data storage"""
    orders = load_orders()
    orders.append(order.dict())
    with open(ORDERS_FILE, 'w') as f:
        json.dump(orders, f, indent=2)

def generate_order_id() -> str:
    """Generate unique non-sequential order ID as per FR-2.4.2"""
    return f"ORD-{uuid.uuid4().hex[:8].upper()}"

def calculate_total_price(items: List[CartItem]) -> float:
    """Calculate total price for order items"""
    total = 0.0
    product_prices = {p.title: p.price for p in PRODUCTS}
    for item in items:
        if item.title in product_prices:
            total += product_prices[item.title] * item.quantity
    return round(total, 2)

# API Endpoints

@app.get("/")
async def root():
    """Root endpoint for health check"""
    return {"message": "Simple Digital Bookstore API", "status": "running"}

@app.get("/api/products", response_model=List[Product], status_code=status.HTTP_200_OK)
async def get_products():
    """
    GET /api/products - Returns fixed catalog of two books
    Implements: FR-2.1.1, FR-2.1.2, TS-4.2.2
    """
    return PRODUCTS

@app.post("/api/orders", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(order_request: OrderRequest):
    """
    POST /api/orders - Create new order with unique ID
    Implements: FR-2.4.1, FR-2.4.2, FR-2.4.3, TS-4.2.2, NFR-3.2.2
    """
    try:
        # Validate that items exist in catalog
        valid_titles = {p.title for p in PRODUCTS}
        for item in order_request.items:
            if item.title not in valid_titles:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid product: {item.title}"
                )
        
        # Generate unique order ID (FR-2.4.2)
        order_id = generate_order_id()
        
        # Calculate total price (FR-2.4.3)
        total_price = calculate_total_price(order_request.items)
        
        # Create stored order
        stored_order = StoredOrder(
            orderId=order_id,
            items=order_request.items,
            totalPrice=total_price,
            customerInfo=order_request.customerInfo,
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Persist order (FR-2.4.3, NFR-3.3.1)
        save_order(stored_order)
        
        # Return response with 201 Created (TS-4.2.2)
        return OrderResponse(
            orderId=order_id,
            message="Order placed successfully."
        )
    
    except HTTPException:
        raise
    except Exception as e:
        # Graceful error handling (NFR-3.3.2)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Something went wrong. Please try again."
        )

@app.get("/api/orders", response_model=List[StoredOrder])
async def get_orders():
    """Get all orders - for testing and validation purposes"""
    return load_orders()

if __name__ == "__main__":
    import uvicorn
    # Run server on port 8000
    uvicorn.run(app, host="0.0.0.0", port=8000)
