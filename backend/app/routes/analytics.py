from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database.connection import get_db
from ..services.admin_auth import Staff, require_staff
from ..services.analytics_service import get_dashboard_analytics

router = APIRouter(prefix="/api/admin/analytics", tags=["Admin Analytics"])


@router.get("/summary")
def dashboard_summary(staff: Staff = Depends(require_staff), db: Session = Depends(get_db)):
    return get_dashboard_analytics(db, staff)
