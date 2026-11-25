"""SQLAlchemy ORM 数据不可变与题库冻结保护事件钩子。

严格遵循 docs/SPEC.md 4.1–4.2 节与 AGENTS.md 第 3.4 条：
1. answer_records（只增不改 Append-only）：严禁任何 UPDATE 与 DELETE（含 ORM 单条操作与批量语句）；
2. question_sets（冻结锁定）：OLD.is_frozen=True 后严禁任何 UPDATE（含企图解冻）或 DELETE；
3. 统一在 ORM 事件层实现，保证 SQLite 与 PostgreSQL 双库零改动兼容。
"""

from sqlalchemy import Connection, event, inspect, select
from sqlalchemy.orm import ORMExecuteState, Session

from app.core.errors import AppError, ErrorCode
from app.db.models import AnswerRecord, QuestionSet


def _was_frozen(target: QuestionSet, connection: Connection) -> bool:
    """读取数据库旧状态 OLD.is_frozen（兼容 expire_on_commit=True 导致的属性过期场景）。"""
    history = inspect(target).attrs.is_frozen.history
    if history.deleted:
        return bool(history.deleted[0])
    if history.unchanged:
        return bool(history.unchanged[0])
    # 属性过期后直接赋值时 history.deleted 为空，必须回查数据库当前持久化的 is_frozen
    persisted = connection.execute(
        select(QuestionSet.__table__.c.is_frozen).where(QuestionSet.__table__.c.id == target.id)
    ).scalar_one_or_none()
    return bool(persisted)


def _forbid_answer_record_update(_mapper: object, _connection: object, _target: AnswerRecord) -> None:
    raise AppError(
        code=ErrorCode.IMMUTABLE_RECORD_VIOLATION,
        message="answer_records 为只增不改（Append-only）存证表，严禁执行 UPDATE 操作",
    )


def _forbid_answer_record_delete(_mapper: object, _connection: object, _target: AnswerRecord) -> None:
    raise AppError(
        code=ErrorCode.IMMUTABLE_RECORD_VIOLATION,
        message="answer_records 为只增不改（Append-only）存证表，严禁执行 DELETE 操作",
    )


def _guard_question_set_update(
    _mapper: object, connection: Connection, target: QuestionSet
) -> None:
    if _was_frozen(target, connection):
        raise AppError(
            code=ErrorCode.IMMUTABLE_RECORD_VIOLATION,
            message="question_sets 已冻结（is_frozen=True），严禁修改内容或解除冻结",
        )


def _guard_question_set_delete(
    _mapper: object, connection: Connection, target: QuestionSet
) -> None:
    if _was_frozen(target, connection):
        raise AppError(
            code=ErrorCode.IMMUTABLE_RECORD_VIOLATION,
            message="question_sets 已冻结（is_frozen=True），严禁删除",
        )


def _guard_bulk_mutations(execute_state: ORMExecuteState) -> None:
    """纵深防御：拦截针对不可变表与已冻结题库的批量 UPDATE / DELETE 语句。"""
    if not (execute_state.is_update or execute_state.is_delete):
        return

    mapper = execute_state.bind_mapper
    if mapper is None:
        return

    target_cls = mapper.class_
    if target_cls is AnswerRecord:
        raise AppError(
            code=ErrorCode.IMMUTABLE_RECORD_VIOLATION,
            message="answer_records 为只增不改（Append-only）存证表，严禁批量修改或删除",
        )

    if target_cls is QuestionSet:
        stmt = execute_state.statement
        params = execute_state.parameters
        whereclause = getattr(stmt, "whereclause", None)

        check_stmt = select(QuestionSet.id).where(QuestionSet.is_frozen.is_(True))
        query_params = None

        if isinstance(params, list):
            ids = [row["id"] for row in params if isinstance(row, dict) and "id" in row]
            if ids:
                check_stmt = check_stmt.where(QuestionSet.id.in_(ids))
        elif whereclause is not None:
            check_stmt = check_stmt.where(whereclause)
            query_params = params

        with execute_state.session.no_autoflush:
            frozen_hit = execute_state.session.scalar(
                check_stmt.limit(1),
                params=query_params,
            )
        if frozen_hit is not None:
            raise AppError(
                code=ErrorCode.IMMUTABLE_RECORD_VIOLATION,
                message="question_sets 存在已冻结记录（is_frozen=True），严禁批量修改或删除",
            )


def register_db_events() -> None:
    """幂等注册全库不可变与冻结保护事件监听器。"""
    if not event.contains(AnswerRecord, "before_update", _forbid_answer_record_update):
        event.listen(AnswerRecord, "before_update", _forbid_answer_record_update)
    if not event.contains(AnswerRecord, "before_delete", _forbid_answer_record_delete):
        event.listen(AnswerRecord, "before_delete", _forbid_answer_record_delete)

    if not event.contains(QuestionSet, "before_update", _guard_question_set_update):
        event.listen(QuestionSet, "before_update", _guard_question_set_update)
    if not event.contains(QuestionSet, "before_delete", _guard_question_set_delete):
        event.listen(QuestionSet, "before_delete", _guard_question_set_delete)

    if not event.contains(Session, "do_orm_execute", _guard_bulk_mutations):
        event.listen(Session, "do_orm_execute", _guard_bulk_mutations)
