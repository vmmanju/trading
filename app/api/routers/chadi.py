from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import update

from app.api.dependencies import get_current_user, get_db
from app.models import User

router = APIRouter(prefix="/chadi", tags=["chadi"])

class RegisterPhoneRequest(BaseModel):
    phone_number: str

class RegisterPhoneResponse(BaseModel):
    status: str
    message: str

@router.post("/register_phone", response_model=RegisterPhoneResponse)
def register_phone(
    req: RegisterPhoneRequest, 
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Register a phone number for Chadi WhatsApp notifications."""
    user_id = current_user.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="User not authenticated")
    
    # Simple validation (ensure it has digits)
    phone = req.phone_number.strip()
    if not any(char.isdigit() for char in phone):
        raise HTTPException(status_code=400, detail="Invalid phone number format")
    
    try:
        stmt = update(User).where(User.id == user_id).values(phone_number=phone)
        db.execute(stmt)
        db.commit()
        return RegisterPhoneResponse(status="success", message="Phone number registered for notifications.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to register phone: {str(e)}")
