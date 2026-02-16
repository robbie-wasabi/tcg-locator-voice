from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Store:
    name: str
    phone: str
    location: str


@dataclass
class CallResult:
    store: Store
    call_id: str
    status: str = "pending"
    in_stock: Optional[bool] = None
    product_type: Optional[str] = None
    quantity: Optional[str] = None
    price: Optional[str] = None
    notes: Optional[str] = None
    transcript_summary: Optional[str] = None
