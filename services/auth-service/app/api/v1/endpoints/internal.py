import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.auth import AccountIn, AccountOut, UserLookupIn, UserOut
from app.services import auth_service

# Kong has no route to /internal and this service publishes no port, so only other containers reach it.
router = APIRouter(prefix="/internal", tags=["internal"])


@router.post("/accounts", response_model=AccountOut)
def find_or_create_account(body: AccountIn, db: Session = Depends(get_db)):
    return auth_service.find_or_create_account(db, body)


@router.delete("/accounts/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(user_id: uuid.UUID, db: Session = Depends(get_db)):
    auth_service.delete_account(db, user_id)


@router.post("/users/lookup", response_model=list[UserOut])
def lookup_users(body: UserLookupIn, db: Session = Depends(get_db)):
    return auth_service.lookup_users(db, body.ids)
