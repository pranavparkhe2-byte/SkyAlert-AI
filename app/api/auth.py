from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import User, UserAuthIdentity, NotificationPreference
from app.auth.dependencies import get_current_user
from app.auth.security import (
    hash_password,
    verify_password,
    create_access_token
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=150)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


@router.post("/register", status_code=201)
def register(request: RegisterRequest):
    email = str(request.email).strip().casefold()

    with Session(engine) as session:
        existing_user = session.scalar(
            select(User).where(User.email == email)
        )

        if existing_user:
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists."
            )

        user = User(
            email=email,
            full_name=request.full_name.strip() if request.full_name else None
        )

        try:
            session.add(user)
            session.flush()

            identity = UserAuthIdentity(
                user_id=user.id,
                provider="password",
                provider_subject=email,
                password_hash=hash_password(request.password)
            )

            preferences = NotificationPreference(user_id=user.id)

            session.add_all([identity, preferences])
            session.commit()
            session.refresh(user)

        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists."
            )

        token = create_access_token(user.id)

        return {
            "status": "success",
            "message": "Account created successfully.",
            "user": {
                "id": user.id,
                "email": user.email,
                "full_name": user.full_name
            },
            "access_token": token,
            "token_type": "bearer"
        }


@router.post("/login")
def login(request: LoginRequest):
    email = str(request.email).strip().casefold()

    with Session(engine) as session:
        identity = session.scalar(
            select(UserAuthIdentity)
            .join(User, User.id == UserAuthIdentity.user_id)
            .where(
                UserAuthIdentity.provider == "password",
                UserAuthIdentity.provider_subject == email
            )
        )

        if (
            identity is None
            or identity.password_hash is None
            or not verify_password(request.password, identity.password_hash)
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid email or password."
            )

        user = session.get(User, identity.user_id)

        if user is None or not user.is_active:
            raise HTTPException(
                status_code=403,
                detail="This account is inactive."
            )

        token = create_access_token(user.id)

        return {
            "status": "success",
            "message": "Login successful.",
            "user": {
                "id": user.id,
                "email": user.email,
                "full_name": user.full_name
            },
            "access_token": token,
            "token_type": "bearer"
        }


@router.get("/me")
def read_current_user(current_user: User = Depends(get_current_user)):
    return {
        "status": "success",
        "user": {
            "id": current_user.id,
            "email": current_user.email,
            "full_name": current_user.full_name
        }
    }
