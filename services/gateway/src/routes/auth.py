from fastapi import APIRouter

from ..schemas import Creds
from ..services import users

router = APIRouter()


@router.post("/auth/register", status_code=201)
def register(b: Creds):
    return users.register(b.email, b.password)


@router.post("/auth/login")
def login(b: Creds):
    return users.login(b.email, b.password)
