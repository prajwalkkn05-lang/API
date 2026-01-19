from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List,Optional

from app.database import get_db
from app.models import User, Event
from app.schemas import EventCreate, EventResponse, MessageResponse, EventUpdate
from app.dependencies import get_current_user, get_current_admin_user
from app.utils.permissions import can_manage_event
from fastapi.responses import StreamingResponse
import io
import pandas as pd
router = APIRouter(prefix="/events", tags=["Events"])

def normalize_club(club: str | None):
    if not club:
        return None
    return club.strip().title()
def normalize_url(u):
    return u.strip() if u else None
def normalize_text(s: str | None):
    return s.strip().title() if s else None

def can_manage_event(user: User, event: Event) -> bool:
    print(
        "CHECK:",
        "user:", user.id,
        "admin:", user.is_admin,
        "super:", user.is_super_admin,
        "event.created_by:", event.created_by,
    )
    return (
        user.is_super_admin or
        (user.is_admin and event.created_by == user.id)
    )


@router.post("", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
def create_event(
    event_data: EventCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user)
):
    """
    Create a new event (admin only)
    """
    # Validate end_time if provided
    if event_data.end_time and event_data.end_time <= event_data.start_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="End time must be after start time"
        )
    
    # Create event
    new_event = Event(
        title=event_data.title,
        description=event_data.description,
        category=event_data.category,   # ✅ REQUIRED
        club=normalize_club(event_data.club),        venue=event_data.venue,
        start_time=event_data.start_time,
        end_time=event_data.end_time,
        capacity=event_data.capacity,
        created_by=current_user.id,
        image_url=event_data.image_url,
        
    )
    
    db.add(new_event)
    db.commit()
    db.refresh(new_event)
    
    return MessageResponse(
        message="Event created successfully",
        detail=f"Event ID: {new_event.id}"
    )


@router.get("", response_model=list[EventResponse])
def list_events(
    category: Optional[str] = Query(None),
    club: Optional[str] = Query(None),
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
):
    query = db.query(Event)

    if category:
        query = query.filter(Event.category == category)

    if club:
        query = query.filter(Event.club == club)

    events = (
        query
        .order_by(Event.start_time)
        .offset(skip)
        .limit(limit)
        .all()
    )

    return events


@router.get("/{event_id}", response_model=EventResponse)
def get_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get a specific event by ID
    """
    event = db.query(Event).filter(Event.id == event_id).first()
    
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )
    
    return event


@router.delete("/{event_id}", response_model=MessageResponse)
def delete_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)

):
    """
    Delete an event (admin only)
    """
    event = db.query(Event).filter(Event.id == event_id).first()
    
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )
    if not can_manage_event(current_user, event):
      raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not allowed to delete this event"
      )

    db.delete(event)
    db.commit()
    
    return MessageResponse(
        message="Event deleted successfully",
        detail=f"Event ID: {event_id}"
    )


@router.put("/{event_id}", response_model=MessageResponse)
def update_event(
    event_id: int,
    event_data: EventUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Update an existing event (admin only)
    """
    event = db.query(Event).filter(Event.id == event_id).first()
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )
    if not can_manage_event(current_user, event):
     raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not allowed to edit this event"
    )
    # Determine effective start/end times for validation
    new_start = event_data.start_time if event_data.start_time is not None else event.start_time
    new_end = event_data.end_time if event_data.end_time is not None else event.end_time
    if new_end is not None and new_start is not None and new_end <= new_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="End time must be after start time"
        )

    # Update fields when provided
    if event_data.title is not None:
        event.title = event_data.title
    if event_data.description is not None:
        event.description = event_data.description
    if event_data.venue is not None:
        event.venue = event_data.venue
    if event_data.start_time is not None:
        event.start_time = event_data.start_time
    if event_data.end_time is not None:
        event.end_time = event_data.end_time
    if event_data.capacity is not None:
        event.capacity = event_data.capacity

    db.commit()
    db.refresh(event)

    return MessageResponse(
        message="Event updated successfully",
        detail=f"Event ID: {event.id}"
    )
