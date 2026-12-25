"""Modelos del motor cognitivo: objetivos y cola de tareas persistente.

Estados de tarea (sección 17): CREATED, PENDING, ACCEPTED, RUNNING,
POSTPONED, COMPLETED, FAILED, CANCELLED, EXPIRED.

La cola es persistente (SQLite): tras un reinicio, las tareas RUNNING se
reencolan (sin duplicar las ya COMPLETED, cuyo resultado queda grabado) y
las caducadas pasan a EXPIRED.
"""

from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

# Estados de objetivo
GOAL_CREATED = "CREATED"
GOAL_PLANNED = "PLANNED"
GOAL_RUNNING = "RUNNING"
GOAL_COMPLETED = "COMPLETED"
GOAL_FAILED = "FAILED"
GOAL_CANCELLED = "CANCELLED"
GOAL_STATES = (
    GOAL_CREATED,
    GOAL_PLANNED,
    GOAL_RUNNING,
    GOAL_COMPLETED,
    GOAL_FAILED,
    GOAL_CANCELLED,
)

# Estados de tarea
TASK_CREATED = "CREATED"
TASK_PENDING = "PENDING"
TASK_ACCEPTED = "ACCEPTED"
TASK_RUNNING = "RUNNING"
TASK_POSTPONED = "POSTPONED"
TASK_COMPLETED = "COMPLETED"
TASK_FAILED = "FAILED"
TASK_CANCELLED = "CANCELLED"
TASK_EXPIRED = "EXPIRED"
TASK_STATES = (
    TASK_CREATED,
    TASK_PENDING,
    TASK_ACCEPTED,
    TASK_RUNNING,
    TASK_POSTPONED,
    TASK_COMPLETED,
    TASK_FAILED,
    TASK_CANCELLED,
    TASK_EXPIRED,
)
TERMINAL_TASK_STATES = (TASK_COMPLETED, TASK_FAILED, TASK_CANCELLED, TASK_EXPIRED)
EXECUTABLE_TASK_STATES = (TASK_CREATED, TASK_PENDING)

# Tipos de tarea
KIND_SOLVE = "solve"
KIND_VALIDATE = "validate"


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    text: Mapped[str] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(16), default=GOAL_CREATED, index=True)
    created_by: Mapped[str] = mapped_column(String(40), default="user")
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(String(1000), default="")


class TaskSpec(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    goal_id: Mapped[str] = mapped_column(String(36), default="", index=True)
    collab_id: Mapped[str] = mapped_column(String(36), default="", index=True)
    kind: Mapped[str] = mapped_column(String(16), default=KIND_SOLVE)
    title: Mapped[str] = mapped_column(String(200), default="")
    instruction: Mapped[str] = mapped_column(String(4000), default="")
    capability_hint: Mapped[str] = mapped_column(String(120), default="")
    expected_contains: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(16), default=TASK_CREATED, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    owner_mur_id: Mapped[str] = mapped_column(String(80), default="")
    assigned_mur_id: Mapped[str] = mapped_column(String(80), default="", index=True)
    participants: Mapped[list] = mapped_column(JSON, default=list)
    budget_units: Mapped[int] = mapped_column(Integer, default=1)
    spent_units: Mapped[int] = mapped_column(Integer, default=0)
    deadline: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error_log: Mapped[list] = mapped_column(JSON, default=list)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2)
    delegation_depth: Mapped[int] = mapped_column(Integer, default=0)
    path: Mapped[list] = mapped_column(JSON, default=list)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)