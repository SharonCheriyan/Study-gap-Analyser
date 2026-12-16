from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedPrincipal, get_current_principal, get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.document import Document
from app.models.user import RevokedToken, StudentProfile, User
from app.schemas.auth import MessageResponse
from app.schemas.profile import (
    DeleteDataRequest,
    StudentProfileResponse,
    StudentProfileUpdateRequest,
)
from app.services.documents.storage import DocumentStorage

router = APIRouter(prefix="/profile", tags=["Student Profile"])


@router.get("", response_model=StudentProfileResponse)
def get_student_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudentProfileResponse:
    """Fetch the authenticated student's isolated profile."""
    profile = db.scalar(
        select(StudentProfile).where(StudentProfile.user_id == current_user.id)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student profile not found",
        )
    return StudentProfileResponse(
        id=profile.id,
        user_id=profile.user_id,
        email=current_user.email,
        full_name=profile.full_name,
        university=profile.university,
        degree_program=profile.degree_program,
        semester_or_year=profile.semester_or_year,
        study_preferences=profile.study_preferences,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.patch("", response_model=StudentProfileResponse)
def update_student_profile(
    payload: StudentProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudentProfileResponse:
    """Update only the authenticated student's own profile fields."""
    profile = db.scalar(
        select(StudentProfile).where(StudentProfile.user_id == current_user.id)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student profile not found",
        )

    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        setattr(profile, field_name, value)

    db.commit()
    db.refresh(profile)

    return StudentProfileResponse(
        id=profile.id,
        user_id=profile.user_id,
        email=current_user.email,
        full_name=profile.full_name,
        university=profile.university,
        degree_program=profile.degree_program,
        semester_or_year=profile.semester_or_year,
        study_preferences=profile.study_preferences,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.delete("/data", response_model=MessageResponse)
def delete_student_data(
    payload: DeleteDataRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete student study data and optionally delete the entire student account."""
    user = principal.user
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id))
    storage = DocumentStorage.from_settings(get_settings())
    doc_keys = list(
        db.scalars(select(Document.storage_key).where(Document.user_id == user.id))
    )

    if payload.delete_account:
        # Revoke current token immediately and cascade-delete user + all child records
        exp = datetime.fromtimestamp(principal.token_exp, tz=timezone.utc)
        if db.scalar(select(RevokedToken.id).where(RevokedToken.jti == principal.token_jti)) is None:
            db.add(RevokedToken(jti=principal.token_jti, expires_at=exp))
        db.delete(user)
        db.commit()
        for key in doc_keys:
            storage.delete_file(key)
        return MessageResponse(message="Account and all associated student data deleted")

    db.execute(delete(Document).where(Document.user_id == user.id))
    if profile is not None:
        profile.university = None
        profile.degree_program = None
        profile.semester_or_year = None
        profile.study_preferences = {}
    db.commit()
    for key in doc_keys:
        storage.delete_file(key)
    return MessageResponse(message="Student study data cleared successfully")
