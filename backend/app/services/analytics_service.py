from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database.models import Grievance
from .admin_auth import Staff, department_scope


def get_dashboard_analytics(db: Session, staff: Staff):
    def counts(column):
        query = db.query(column, func.count(Grievance.id))
        return department_scope(query, staff).group_by(column).all()

    statuses = dict(counts(Grievance.status))
    return {
        "total_grievances": sum(statuses.values()),
        "status_summary": {
            "pending": statuses.get("Pending", 0),
            "in_progress": statuses.get("In Progress", 0),
            "resolved": statuses.get("Resolved", 0),
        },
        "category_distribution": [
            {"category": name, "count": count} for name, count in counts(Grievance.category)
        ],
        "department_distribution": [
            {"department": name, "count": count} for name, count in counts(Grievance.department)
        ],
        "priority_distribution": [
            {"priority": name or "Not set", "count": count} for name, count in counts(Grievance.priority)
        ],
    }
