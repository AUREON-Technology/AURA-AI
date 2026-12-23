"""Agent tasks: submit, queue, run, poll (ADR-043). Engine layer: domain, ports and peer engines."""

from .models import (
    AgentTask,
    IdempotencyInProgressError,
    IdempotencyKeyReusedError,
    TaskOutcome,
    TaskPriority,
    TaskStatus,
)
from .queue import AgentTaskQueue, TaskQueueFullError, TaskStateMovedError, is_stale
from .runner import (
    CustomAgentGone, KernelTaskRunner, custom_agent_id_of, spec_to_turn, team_workspaces_of,
    turn_to_spec, with_custom_agent,
)
from .store import AgentTaskStore

__all__ = [
    "AgentTask", "AgentTaskQueue", "AgentTaskStore", "IdempotencyInProgressError",
    "IdempotencyKeyReusedError", "KernelTaskRunner", "TaskOutcome", "TaskPriority",
    "TaskQueueFullError", "TaskStateMovedError", "TaskStatus", "is_stale", "spec_to_turn", "turn_to_spec",
    "CustomAgentGone", "custom_agent_id_of", "with_custom_agent", "team_workspaces_of",
]
