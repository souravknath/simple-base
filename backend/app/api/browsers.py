from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.models import BrowserImage
from app.schemas.schemas import BrowserImageResponse

router = APIRouter(prefix="/api/browsers", tags=["browsers"])


@router.get("", response_model=list[BrowserImageResponse])
async def list_browsers(db: AsyncSession = Depends(get_db)) -> list[BrowserImageResponse]:
    result = await db.execute(
        select(BrowserImage)
        .where(BrowserImage.is_active.is_(True))
        .order_by(BrowserImage.name, BrowserImage.version)
    )
    return [BrowserImageResponse.model_validate(b) for b in result.scalars().all()]
