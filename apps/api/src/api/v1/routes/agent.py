from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.middleware.auth import get_current_user
from src.core.agent.executor import AgentExecutor
from src.db.session import get_db
from src.models.entities import AgentRun, AgentStep, User, Workspace, WorkspaceMember
from src.schemas.dto import AgentRunRequest, AgentRunResponse
from fastapi import HTTPException, status

router = APIRouter(prefix="/workspaces/{workspace_id}/agent", tags=["agent"])


@router.post("/run", response_model=AgentRunResponse)
async def start_agent(
    workspace_id: UUID,
    req: AgentRunRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    executor = AgentExecutor(db, Path(workspace.root_path))
    run = await executor.run(workspace_id, user.id, req.goal, req.max_iterations)
    return run


@router.get("/runs/{run_id}")
async def get_agent_run(
    workspace_id: UUID,
    run_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_workspace(workspace_id, user.id, db)
    result = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found")

    steps_result = await db.execute(
        select(AgentStep).where(AgentStep.run_id == run_id).order_by(AgentStep.step_number)
    )
    steps = steps_result.scalars().all()

    return {
        "id": str(run.id),
        "goal": run.goal,
        "status": run.status,
        "current_step": run.current_step,
        "steps": [
            {
                "step_number": s.step_number,
                "type": s.step_type,
                "status": s.status,
                "input": s.input_,
                "output": s.output,
            }
            for s in steps
        ],
    }


async def _get_workspace(workspace_id: UUID, user_id: UUID, db: AsyncSession) -> Workspace:
    result = await db.execute(
        select(Workspace)
        .join(WorkspaceMember)
        .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user_id)
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return workspace
