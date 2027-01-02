import os
from datetime import datetime, timedelta, timezone
from uuid import UUID
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Header, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from google.oauth2 import id_token
from google.auth.transport.requests import Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select
from app.database.engine import get_engine
from app.models.account import Account

router = APIRouter(prefix="/auth", tags=["Authentication"])
bearer = HTTPBearer()
hasher = PasswordHasher()
dummy_hash = hasher.hash("unused-dummy-password")

class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)

class Register(Login):
    name: str = Field(min_length=1, max_length=120)

class GoogleLogin(BaseModel):
    credential: str = Field(max_length=10000)

def secret():
    value = os.getenv("JWT_SECRET", "")
    if len(value) < 32:
        raise HTTPException(503, "Authentication is not configured.")
    return value

def public(account):
    return {"id": str(account.id), "email": account.email, "name": account.name, "role": account.role, "preferences": account.preferences}

def issue(account, remember=False):
    now = datetime.now(timezone.utc)
    result = {"access_token": jwt.encode({"sub": str(account.id), "iat": now, "exp": now + timedelta(minutes=30), "iss": "eden", "aud": "eden-api"}, secret(), algorithm="HS256"), "token_type": "bearer", "user": public(account)}

    if remember:
        result["refresh_token"] = jwt.encode({
            "sub": str(account.id), "iat": now, "exp": now + timedelta(days=7),
            "iss": "eden", "aud": "eden-refresh",
        }, secret(), algorithm="HS256")
    return result


def browser_session(response: Response, x_eden_refresh: str | None = Header(default=None)):
    response.headers["Cache-Control"] = "private, no-store"
    return x_eden_refresh == "1"


def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    key = secret()
    try:
        claims = jwt.decode(credentials.credentials, key, algorithms=["HS256"], issuer="eden", audience="eden-api", options={"require": ["sub", "exp", "iat"]})
        uid = UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, TypeError):
        raise HTTPException(401, "Invalid or expired session.")
    with Session(get_engine()) as session:
        account = session.get(Account, uid)
        if account is None:
            raise HTTPException(401, "Account not found.")
        return account

@router.post("/refresh")
def refresh_session(response: Response, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    response.headers["Cache-Control"] = "private, no-store"
    try:
        claims = jwt.decode(credentials.credentials, secret(), algorithms=["HS256"],
                            issuer="eden", audience="eden-refresh",
                            options={"require": ["sub", "iat", "exp"]})
        uid = UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, TypeError):
        raise HTTPException(401, "Invalid or expired session.")
    with Session(get_engine()) as session:
        account = session.get(Account, uid)
        if account is None:
            raise HTTPException(401, "Account not found.")
        return issue(account)


def admin_user(account: Account = Depends(current_user)):
    if account.role != "admin":
        raise HTTPException(403, "Administrator access required.")
    return account

def save(session, account, remember):
    session.add(account)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Account already exists.")
    session.refresh(account)
    return issue(account, remember)

@router.post("/register", status_code=201)
def register(payload: Register, remember: bool = Depends(browser_session)):
    secret()
    with Session(get_engine()) as session:
        return save(session, Account(email=payload.email.lower(), name=payload.name, password_hash=hasher.hash(payload.password)), remember)

@router.post("/login")
def login(payload: Login, remember: bool = Depends(browser_session)):
    secret()
    with Session(get_engine()) as session:
        account = session.exec(select(Account).where(Account.email == payload.email.lower())).first()
        try:
            valid = hasher.verify(account.password_hash if account and account.password_hash else dummy_hash, payload.password)
        except VerificationError:
            valid = False
        if not valid or not account or not account.password_hash:
            raise HTTPException(401, "Invalid email or password.")
        return issue(account, remember)

@router.post("/google")
def google_login(payload: GoogleLogin, remember: bool = Depends(browser_session)):
    secret()
    client_id = os.getenv("GOOGLE_CLIENT_ID")
    if not client_id:
        raise HTTPException(503, "Google Sign-In is not configured.")
    try:
        claims = id_token.verify_oauth2_token(payload.credential, Request(), client_id)
    except ValueError:
        raise HTTPException(401, "Invalid Google credential.")
    if claims.get("email_verified") is not True or not claims.get("email") or not claims.get("sub"):
        raise HTTPException(401, "Verified Google identity required.")
    with Session(get_engine()) as session:
        account = session.exec(select(Account).where(Account.google_sub == claims["sub"])).first()
        if account:
            return issue(account, remember)
        # Never silently link an existing password account by email.
        if session.exec(select(Account).where(Account.email == claims["email"].lower())).first():
            raise HTTPException(409, "Use your existing password account.")
        return save(session, Account(email=claims["email"].lower(), name=str(claims.get("name") or "Traveller")[:120], google_sub=claims["sub"]), remember)

@router.get("/me")
def me(account: Account = Depends(current_user)):
    return public(account)

class Preferences(BaseModel):
    language: str = Field(default="English", pattern="^(English|Tamil|Tanglish)$")
    travel_style: str = Field(default="", max_length=500)
    interests: str = Field(default="", max_length=500)
    home_city: str = Field(default="", max_length=120)
    companions: str = Field(default="", max_length=80)
    transport: str = Field(default="", max_length=80)
    budget_style: str = Field(default="", max_length=80)
    pace: str = Field(default="", max_length=80)
    accommodation: str = Field(default="", max_length=120)
    food_preference: str = Field(default="", max_length=160)
    allergies: str = Field(default="", max_length=300)
    accessibility: str = Field(default="", max_length=300)
    share_sensitive: str = Field(default="no", pattern="^(yes|no)$")
    profile_setup: str = Field(default="completed", pattern="^(completed|skipped)$")

@router.put("/preferences")
def preferences(payload: Preferences, account: Account = Depends(current_user)):
    with Session(get_engine()) as session:
        saved = session.get(Account, account.id)
        if saved is None:
            raise HTTPException(401, "Account not found.")
        saved.preferences = payload.model_dump()
        if payload.share_sensitive != "yes":
            saved.preferences["allergies"] = ""
            saved.preferences["accessibility"] = ""
        session.add(saved)
        session.commit()
        session.refresh(saved)
        return public(saved)
