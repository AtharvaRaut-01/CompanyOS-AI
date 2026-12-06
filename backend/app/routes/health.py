import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db


logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health/database")
def database_health_check(session: Session = Depends(get_db)):
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.error("Database health check failed")
        raise HTTPException(
            status_code=503,
            detail="The database is currently unavailable.",
        ) from error

    return {"status": "healthy", "database": "connected"}
