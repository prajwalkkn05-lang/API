from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.dependencies import get_current_user
from app.models import Notification, User
from app.schemas import TokenRequest

router = APIRouter(prefix="/notifications", tags=["Notifications"])

@router.post("/token")
def save_fcm_token(
    data: TokenRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    print("🔥 RECEIVED TOKEN:", data.token)  # IMPORTANT

    current_user.fcm_token = data.token
    db.commit()

    return {"status": "token saved"}

@router.get("/my")
def get_my_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .all()
    )

