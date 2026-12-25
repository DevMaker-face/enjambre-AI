"""mur_cognition — motor cognitivo modular de cada MUR.

Componentes: intérprete de objetivos, planificador, gestor de
herramientas autorizadas, gestor de memoria (integrado), evaluador,
enrutador de modelos (en mur_providers) y cola de tareas persistente con
recuperación tras reinicios. El coordinador de colaboración vive en
mur_cooperation para mantener el motor desacoplado de la red.

El motor no está acoplado a ninguna interfaz gráfica.
"""

from mur_cognition.engine import (
    TOPIC_PENDING_DELEGATION,
    TOPIC_TASK_COMPLETED,
    TOPIC_TASK_FAILED,
    TOPIC_TASK_STATE,
    TaskEngine,
)
from mur_cognition.evaluator import Evaluator
from mur_cognition.goals import (
    TOPIC_GOAL_COMPLETED,
    TOPIC_GOAL_FAILED,
    GoalService,
)
from mur_cognition.interpreter import GoalDraft, GoalInterpreter, Planner, SubTaskPlan
from mur_cognition.models import (
    GOAL_STATES,
    TASK_STATES,
    TERMINAL_TASK_STATES,
    Goal,
    TaskSpec,
)
from mur_cognition.tools import ToolManager, ToolResult

__all__ = [
    "TaskEngine",
    "Evaluator",
    "GoalService",
    "GoalInterpreter",
    "Planner",
    "GoalDraft",
    "SubTaskPlan",
    "ToolManager",
    "ToolResult",
    "Goal",
    "TaskSpec",
    "GOAL_STATES",
    "TASK_STATES",
    "TERMINAL_TASK_STATES",
    "TOPIC_TASK_STATE",
    "TOPIC_TASK_COMPLETED",
    "TOPIC_TASK_FAILED",
    "TOPIC_PENDING_DELEGATION",
    "TOPIC_GOAL_COMPLETED",
    "TOPIC_GOAL_FAILED",
]