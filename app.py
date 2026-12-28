from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, StringConstraints, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import get_session
from models import Task
from task_estimator import estimate_task_minutes

app = FastAPI()


TaskTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class TaskCreate(BaseModel):
    title: TaskTitle
    scheduled_for: date


class TaskUpdate(BaseModel):
    title: TaskTitle | None = None
    scheduled_for: date | None = None

    @model_validator(mode="after")
    def check_changes(self) -> "TaskUpdate":
        changes = self.model_dump(exclude_unset=True)
        if not changes:
            raise ValueError("Provide a title or scheduled date")
        if any(value is None for value in changes.values()):
            raise ValueError("Task fields cannot be null")
        return self


class TaskResponse(BaseModel):
    id: int
    title: str
    scheduled_for: date
    created_at: datetime
    done: bool

    @classmethod
    def from_task(cls, task: Task) -> "TaskResponse":
        return cls(
            id=task.id,
            title=task.title,
            scheduled_for=task.scheduled_for,
            created_at=task.created_at,
            done=task.completed_at is not None,
        )


class TaskListItem(TaskResponse):
    estimated_minutes: tuple[int, int] | None


class WorkloadWarning(BaseModel):
    kind: Literal["estimated_workload_increased", "unknown_duration_added"]
    scheduled_for: date
    before_minutes: tuple[int, int]
    after_minutes: tuple[int, int]
    unknown_tasks_before: int
    unknown_tasks_after: int


class TaskWriteResponse(TaskResponse):
    workload_warning: WorkloadWarning | None = None


def build_workload_warning(
    session: Session, scheduled_for: date, title: str, previous_task: Task | None = None
) -> WorkloadWarning | None:
    statement = select(Task.title).where(Task.scheduled_for == scheduled_for)
    if previous_task is not None:
        statement = statement.where(Task.id != previous_task.id)

    minimum = maximum = unknown = 0
    for existing_title in session.scalars(statement):
        estimate = estimate_task_minutes(existing_title)
        if estimate is None:
            unknown += 1
        else:
            minimum += estimate[0]
            maximum += estimate[1]

    previous_minimum = previous_maximum = previous_unknown = 0
    if previous_task is not None and previous_task.scheduled_for == scheduled_for:
        previous_estimate = estimate_task_minutes(previous_task.title)
        if previous_estimate is None:
            previous_unknown = 1
        else:
            previous_minimum, previous_maximum = previous_estimate

    new_estimate = estimate_task_minutes(title)
    new_minimum, new_maximum = new_estimate or (0, 0)
    unknown_before = unknown + previous_unknown
    unknown_after = unknown + int(new_estimate is None)

    if new_maximum > previous_maximum:
        kind = "estimated_workload_increased"
    elif unknown_after > unknown_before:
        kind = "unknown_duration_added"
    else:
        return None

    return WorkloadWarning(
        kind=kind,
        scheduled_for=scheduled_for,
        before_minutes=(minimum + previous_minimum, maximum + previous_maximum),
        after_minutes=(minimum + new_minimum, maximum + new_maximum),
        unknown_tasks_before=unknown_before,
        unknown_tasks_after=unknown_after,
    )


@app.get("/planner", response_class=FileResponse, include_in_schema=False)
def planner_page() -> FileResponse:
    return FileResponse(Path(__file__).with_name("planner.html"), media_type="text/html")


@app.get("/")
async def main():
    return {"message": "Hello World"}


@app.post("/tasks", response_model=TaskWriteResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate, session: Annotated[Session, Depends(get_session)]
) -> TaskWriteResponse:
    warning = build_workload_warning(session, payload.scheduled_for, payload.title)
    task = Task(title=payload.title, scheduled_for=payload.scheduled_for)
    session.add(task)
    session.flush()
    response = TaskWriteResponse.from_task(task)
    response.workload_warning = warning
    session.commit()
    return response


@app.get("/tasks", response_model=list[TaskListItem])
def list_tasks(
    session: Annotated[Session, Depends(get_session)],
    scheduled_for: date | None = None,
) -> list[TaskListItem]:
    statement = select(Task).order_by(Task.scheduled_for, Task.id)

    if scheduled_for is not None:
        statement = statement.where(Task.scheduled_for == scheduled_for)

    tasks = session.scalars(statement).all()

    return [
        TaskListItem(
            **TaskResponse.from_task(task).model_dump(),
            estimated_minutes=estimate_task_minutes(task.title),
        )
        for task in tasks
    ]


@app.patch("/tasks/{task_id}/complete", response_model=TaskResponse)
def complete_task(
    task_id: int, session: Annotated[Session, Depends(get_session)]
) -> TaskResponse:
    task = session.get(Task, task_id, with_for_update=True)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.completed_at is None:
        task.completed_at = datetime.now(timezone.utc)

    response = TaskResponse.from_task(task)
    session.commit()
    return response


@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int, session: Annotated[Session, Depends(get_session)]
) -> Response:
    statement = delete(Task).where(Task.id == task_id).returning(Task.id)
    deleted_id = session.execute(statement).scalar_one_or_none()

    if deleted_id is None:
        raise HTTPException(status_code=404, detail="Task not found")

    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.patch("/tasks/{task_id}", response_model=TaskWriteResponse)
def update_task(
    task_id: int, payload: TaskUpdate, session: Annotated[Session, Depends(get_session)]
) -> TaskWriteResponse:
    task = session.get(Task, task_id, with_for_update=True)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    warning = build_workload_warning(
        session,
        payload.scheduled_for if payload.scheduled_for is not None else task.scheduled_for,
        payload.title if payload.title is not None else task.title,
        previous_task=task,
    )

    if payload.title is not None:
        task.title = payload.title
    if payload.scheduled_for is not None:
        task.scheduled_for = payload.scheduled_for

    response = TaskWriteResponse.from_task(task)
    response.workload_warning = warning
    session.commit()
    return response
