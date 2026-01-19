from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from app.core.firebase import send_fcm
from app.database import SessionLocal
from app.models import Notification
from datetime import datetime
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import Notification
from app.services.push import send_push_notification  # adjust if needed
scheduler = BackgroundScheduler()
scheduler.start()

def store_web_notification(user_id: int, title: str, body: str):
    db = SessionLocal()
    try:
        notif = Notification(
            user_id=user_id,
            title=title,
            body=body
        )
        db.add(notif)
        db.commit()
    finally:
        db.close()

def schedule_notification(
    notify_at: datetime,
    fcm_token: str,
    title: str,
    body: str
):
    scheduler.add_job(
        send_fcm,
        trigger="date",
        run_date=notify_at,
        args=[fcm_token, title, body],
    )
def send_notification(user, title, body):
    if user.fcm_token:
        send_fcm(
            token=user.fcm_token,
            title=title,
            body=body
        )
    else:
        # web users will receive via polling / API trigger
        store_web_notification(user.id, title, body)

def send_due_notifications():
    db: Session = SessionLocal()
    try:
        now = datetime.utcnow()

        notifications = (
            db.query(Notification)
            .filter(
                Notification.notify_at <= now,
                Notification.delivered == False
            )
            .all()
        )

        for n in notifications:
            if n.user and n.user.fcm_token:
                send_push_notification(
                    fcm_token=n.user.fcm_token,
                    title=n.title,
                    body=n.body,
                )

            n.delivered = True

        db.commit()

    finally:
        db.close()
