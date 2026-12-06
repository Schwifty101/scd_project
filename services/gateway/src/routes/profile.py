from fastapi import APIRouter

from ..schemas import ProfileIn
from ..services import users
from .deps import User

router = APIRouter()


@router.get("/profile")
def get_profile(uid: str = User):
    return users.get_profile(uid)


@router.put("/profile")
def put_profile(b: ProfileIn, uid: str = User):
    return users.save_profile(uid, b.model_dump())
