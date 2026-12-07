from pydantic import BaseModel, EmailStr, Field


class AttendeeRegister(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone: str = Field(min_length=6, max_length=30)
    password: str = Field(min_length=8, max_length=128)


class OrganizerRegister(AttendeeRegister):
    organization_name: str = Field(min_length=2, max_length=150)
    contact_email: EmailStr
    contact_phone: str | None = None
    website: str | None = None
    description: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class VerifyEmailRequest(BaseModel):
    token: str


class UserOut(BaseModel):
    id: int
    name: str
    email: EmailStr
    phone: str | None
    role: str
    email_verified: bool
    is_active: bool
    organizer_status: str | None = None     # pending | approved | rejected (organizers only)
    permissions: list[str] = []


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    dev_verification_url: str | None = None   # only outside production, until email is wired up
