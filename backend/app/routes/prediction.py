from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.orm import Session

from ..database.connection import get_db
from ..database.models import ActivityLog, Grievance, GrievanceHistory
from ..services.admin_auth import Staff, department_scope, require_manager
from ..services.grievance_service import save_grievance, track_status
from ..services.ml_service import predict_grievance
from ..services.rate_limit import submission_limit, tracking_limit

router = APIRouter(prefix="/api/grievances", tags=["Grievance Management"])


class GrievanceRequest(BaseModel):
    complaint: str = Field(min_length=5, max_length=2000)


class TrackingRequest(BaseModel):
    grievance_id: str = Field(min_length=1, max_length=30)
    tracking_secret: SecretStr = Field(min_length=1, max_length=128)


class StatusUpdateRequest(BaseModel):
    status: str


@router.post("/predict", dependencies=[Depends(submission_limit)])
def predict(request: GrievanceRequest, db: Session = Depends(get_db)):
    try:
        prediction = predict_grievance(request.complaint)
    except ValueError:
        raise HTTPException(400, "Please enter a valid complaint.") from None

    grievance, secret = save_grievance(db, request.complaint, prediction)
    return {
        "message": "Grievance submitted successfully",
        "grievance_id": grievance.grievance_id,
        "tracking_secret": secret,
        "predicted_category": grievance.category,
        "suggested_department": grievance.department,
        "priority": grievance.priority,
        "status": grievance.status,
        "manual_review_required": prediction["manual_review_required"],
        "top_predictions": prediction["top_predictions"],
        "created_at": grievance.created_at,
    }


@router.post("/track", dependencies=[Depends(tracking_limit)])
def track_grievance(request: TrackingRequest, db: Session = Depends(get_db)):
    result = track_status(db, request.grievance_id, request.tracking_secret.get_secret_value())
    if not result:
        raise HTTPException(404, "Unable to verify the grievance ID and tracking secret.")
    return result


def case_query(db: Session, staff: Staff, grievance_id: str):
    return department_scope(db.query(Grievance), staff).filter(
        Grievance.grievance_id == grievance_id
    )


def case_details(grievance: Grievance):
    return {
        "grievance_id": grievance.grievance_id,
        "complaint": grievance.complaint_text,
        "category": grievance.category,
        "department": grievance.department,
        "priority": grievance.priority,
        "status": grievance.status,
        "created_at": grievance.created_at,
    }


@router.get("/{grievance_id}")
def get_grievance(grievance_id: str, staff: Staff = Depends(require_manager),
                  db: Session = Depends(get_db)):
    grievance = case_query(db, staff, grievance_id).one_or_none()
    if not grievance:
        raise HTTPException(404, "Grievance not found.")
    return {**case_details(grievance), "updated_at": grievance.updated_at}


@router.get("/")
def get_all_grievances(category: str | None = None, status: str | None = None,
                       staff: Staff = Depends(require_manager), db: Session = Depends(get_db)):
    query = department_scope(db.query(Grievance), staff)
    if category:
        query = query.filter(Grievance.category == category)
    if status:
        query = query.filter(Grievance.status == status)
    grievances = query.order_by(Grievance.id.desc()).all()
    return {"total": len(grievances), "grievances": [case_details(g) for g in grievances]}


@router.patch("/{grievance_id}/status")
def update_grievance_status(grievance_id: str, request: StatusUpdateRequest,
                            staff: Staff = Depends(require_manager), db: Session = Depends(get_db)):
    if request.status not in ("Pending", "In Progress", "Resolved"):
        raise HTTPException(400, "Invalid status. Choose Pending, In Progress, or Resolved.")

    # Lock the scoped row so a concurrent update cannot invalidate the audit entry.
    grievance = case_query(db, staff, grievance_id).with_for_update().one_or_none()
    if not grievance:
        raise HTTPException(404, "Grievance not found.")
    previous = grievance.status
    reference = grievance.grievance_id
    grievance.status = request.status
    db.add(ActivityLog(admin_username=staff.username, action_type="STATUS_UPDATE",
                       grievance_id=reference, previous_status=previous, new_status=request.status))
    db.add(GrievanceHistory(grievance_id=grievance.id, actor_id=staff.user_id,
                            previous_status=previous, new_status=request.status))
    db.commit()
    return {"message": "Grievance status updated successfully", "grievance_id": reference,
            "previous_status": previous, "new_status": request.status}
