from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from typing import List
from io import BytesIO
from openpyxl import Workbook
from fastapi.responses import StreamingResponse
from app.database import get_db
from app.models import User, Event, Registration
from app.routers.events import get_event
from app.schemas import RegistrationResponse, RegistrationWithUser, MessageResponse
from app.dependencies import get_current_user, get_current_admin_user
from app.utils.permissions import can_manage_event
from datetime import datetime, timedelta
from app.services.notifications import schedule_notification

router = APIRouter(prefix="/registrations", tags=["Registrations"])


@router.post(
    "/events/{event_id}/register",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED
)
def register_for_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # 1️⃣ Check if event exists
    event = db.query(Event).filter(Event.id == event_id).first()
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )

    # 2️⃣ Check if already registered for this event
    existing_registration = db.query(Registration).filter(
        Registration.user_id == current_user.id,
        Registration.event_id == event_id
    ).first()

    if existing_registration:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You are already registered for this event"
        )

    # 3️⃣ 🔥 CHECK OVERLAPPING EVENTS (THIS IS THE IMPORTANT PART)
    overlapping_events = (
        db.query(Event)
        .join(Registration, Registration.event_id == Event.id)
        .filter(Registration.user_id == current_user.id)
        .filter(
            Event.start_time < event.end_time,
            Event.end_time > event.start_time
        )
        .all()
    )

    if overlapping_events:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You are already registered for another event during this time"
        )

    # 4️⃣ Check capacity
    if event.is_full:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Event is full"
        )

    # 5️⃣ Create registration
    new_registration = Registration(
        user_id=current_user.id,
        event_id=event_id
    )

    db.add(new_registration)
    db.commit()
    db.refresh(new_registration)

    # 6️⃣ Schedule reminders
    event_start = event.start_time
    reminders = [
        event_start - timedelta(days=1),
        event_start - timedelta(hours=3),
    ]

    for remind_at in reminders:
        if remind_at > datetime.utcnow():
            schedule_notification(
                user_id=current_user.id,
                event_id=event.id,
                notify_at=remind_at
            )

    return MessageResponse(
        message="Successfully registered for event",
        detail=f"Registration ID: {new_registration.id}"
    )




@router.delete("/events/{event_id}/register", response_model=MessageResponse)
def unregister_from_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Unregister current user from an event
    """
    # Find registration
    registration = db.query(Registration).filter(
        Registration.user_id == current_user.id,
        Registration.event_id == event_id
    ).first()
    
    if not registration:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registration not found"
        )
    
    db.delete(registration)
    db.commit()
    
    return MessageResponse(
        message="Successfully unregistered from event",
        detail=f"Event ID: {event_id}"
    )


@router.get("/events/{event_id}/registrations", response_model=List[RegistrationWithUser])
def get_event_registrations(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get all registrations for an event (admin or event creator only)
    """
    # Check if event exists
    event = db.query(Event).filter(Event.id == event_id).first()
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )
    
    # Check permission (admin or event creator)
    if not current_user.is_admin and event.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to view registrations for this event"
        )
    
    # Get registrations
    registrations = db.query(Registration).filter(
        Registration.event_id == event_id
    ).all()
    
    return registrations


@router.get("/my-registrations", response_model=List[RegistrationResponse])
@router.get("/my-registrations")
def get_my_registrations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return (
        db.query(Registration)
        .options(joinedload(Registration.event))  # ← THE FIX
        .filter(Registration.user_id == current_user.id)
        .all()
    )

@router.get("/events/{event_id}/export")
def export_event_registrations(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Fetch event
    event = db.query(Event).filter(Event.id == event_id).first()
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )

    # ✅ FIXED PERMISSION: admin OR super admin
    if not (current_user.is_admin or current_user.is_super_admin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to export registrations"
        )

    registrations = (
        db.query(Registration)
        .options(
            joinedload(Registration.user)
            .joinedload(User.student_profile)
        )
        .filter(Registration.event_id == event_id)
        .all()
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "Registrations"

    # Header
    ws.append([
        "S.No",
        "USN",
        "Full Name",
        "Email",
        "Year",
        "Branch",
        "Registered On"
    ])

    ws.freeze_panes = "A2"

    from openpyxl.styles import Font
    for cell in ws[1]:
        cell.font = Font(bold=True)

    ws.column_dimensions["A"].width = 8
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 25
    ws.column_dimensions["D"].width = 30
    ws.column_dimensions["E"].width = 10
    ws.column_dimensions["F"].width = 20
    ws.column_dimensions["G"].width = 22

    for index, reg in enumerate(registrations, start=1):
        user = reg.user
        student = user.student_profile

        ws.append([
            index,
            student.roll_number if student else "",
            f"{user.first_name} {user.last_name}",
            user.email,
            student.year_of_study if student else "",
            student.branch if student else "",
            reg.registered_at.strftime("%Y-%m-%d %H:%M"),
        ])

    file_stream = BytesIO()
    wb.save(file_stream)
    file_stream.seek(0)

    return StreamingResponse(
        file_stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename=event_{event_id}_registrations.xlsx"
        },
    )

