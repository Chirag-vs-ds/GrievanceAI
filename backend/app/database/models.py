
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    TIMESTAMP,
    UniqueConstraint,
    text
)
from sqlalchemy.orm import deferred

from .connection import Base


class Grievance(Base):

    __tablename__ = "grievances"
    __table_args__ = (
        Index("ix_grievances_department_status", "department", "status"),
        Index("ix_grievances_status", "status"),
        Index("ix_grievances_created_at", "created_at"),
    )

    # V1 reads and inserts must also work before the V2 rollout.
    tracking_secret_hash = deferred(Column(String(255), server_default=text("NULL")))

    id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    grievance_id = Column(
        String(30),
        unique=True,
        nullable=False
    )

    complaint_text = Column(
        Text,
        nullable=False
    )

    category = Column(
        String(100),
        nullable=False
    )

    department = Column(
        String(150),
        nullable=False
    )

    priority = Column(
        String(20),
        nullable=True,
        server_default=text("'Medium'")
    )

    status = Column(
        String(30),
        nullable=True,
        server_default=text("'Pending'")
    )

    created_at = Column(
        TIMESTAMP,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP")
    )

    updated_at = Column(
        TIMESTAMP,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP"),
        server_onupdate=text("CURRENT_TIMESTAMP")
    )


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    id = Column(String(64), primary_key=True)
    expires_at = Column(BigInteger, nullable=False)


class ActivityLog(Base):

    __tablename__ = "activity_logs"

    id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    admin_username = Column(
        String(100),
        nullable=False
    )

    action_type = Column(
        String(50),
        nullable=False
    )

    grievance_id = Column(
        String(30),
        nullable=True
    )

    previous_status = Column(
        String(30),
        nullable=True
    )

    new_status = Column(
        String(30),
        nullable=True
    )

    created_at = Column(
        TIMESTAMP,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP")
    )


def created_timestamp():
    return Column(TIMESTAMP, nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True)
    name = Column(String(50), nullable=False, unique=True)
    created_at = created_timestamp()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(100), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)
    role_id = Column(ForeignKey("roles.id"), nullable=False)
    department = Column(String(150))
    is_active = Column(Boolean, nullable=False, server_default=text("0"))
    created_at = created_timestamp()


class ModelPrediction(Base):
    __tablename__ = "model_predictions"
    __table_args__ = (
        CheckConstraint("score BETWEEN 0 AND 100", name="ck_prediction_score"),
        CheckConstraint("latency_ms >= 0", name="ck_prediction_latency"),
        Index("ix_predictions_grievance_time", "grievance_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    grievance_id = Column(ForeignKey("grievances.id"), nullable=False)
    suggested_category = Column(String(100), nullable=False)
    score = Column(Numeric(5, 2), nullable=False)  # Percentage from ml_service
    model_version = Column(String(100), nullable=False)
    latency_ms = Column(Integer, nullable=False)
    manual_review_required = Column(Boolean, nullable=False)
    created_at = created_timestamp()


class ModelFeedback(Base):
    __tablename__ = "model_feedback"

    id = Column(Integer, primary_key=True)
    # The prediction identifies the grievance, preventing mismatched pairs.
    prediction_id = Column(ForeignKey("model_predictions.id"), nullable=False)
    reviewer_id = Column(ForeignKey("users.id"), nullable=False)
    corrected_category = Column(String(100), nullable=False)
    reason = Column(Text, nullable=False)
    verified = Column(Boolean, nullable=False, server_default=text("0"))
    created_at = created_timestamp()


class GrievanceHistory(Base):
    __tablename__ = "grievance_history"
    __table_args__ = (Index("ix_history_grievance_time", "grievance_id", "created_at"),)

    id = Column(Integer, primary_key=True)
    grievance_id = Column(ForeignKey("grievances.id"), nullable=False)
    actor_id = Column(ForeignKey("users.id"), nullable=False)
    previous_status = Column(String(30))
    new_status = Column(String(30), nullable=False)
    reason = Column(Text)
    created_at = created_timestamp()


class GrievanceDuplicate(Base):
    __tablename__ = "grievance_duplicates"
    __table_args__ = (
        UniqueConstraint("grievance_id", "related_id", name="uq_duplicate_pair"),
        CheckConstraint("grievance_id < related_id", name="ck_duplicate_order"),
        CheckConstraint("similarity BETWEEN -1 AND 1", name="ck_cosine_similarity"),
        CheckConstraint(
            "decision IN ('pending', 'confirmed', 'rejected')",
            name="ck_duplicate_decision",
        ),
    )

    id = Column(Integer, primary_key=True)
    grievance_id = Column(ForeignKey("grievances.id"), nullable=False)
    related_id = Column(ForeignKey("grievances.id"), nullable=False)
    similarity = Column(Numeric(7, 6), nullable=False)
    model_version = Column(String(100), nullable=False)
    decision = Column(String(20), nullable=False, server_default=text("'pending'"))
    reviewer_id = Column(ForeignKey("users.id"))
    reviewed_at = Column(TIMESTAMP, nullable=True)
    created_at = created_timestamp()
