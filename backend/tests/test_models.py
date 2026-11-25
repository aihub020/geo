"""T-02 核心测试：21 表 Alembic 迁移、多租户隔离结构、WAL/外键约束与不可变保护钩子。"""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import delete, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db import (
    GLOBAL_SHARED_TABLE_NAMES,
    TENANT_TABLE_NAMES,
    create_db_engine,
    register_db_events,
)
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Channel,
    ChannelKind,
    DirectoryPage,
    DirectoryPageStatus,
    Entity,
    EntityRole,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    ParseStatus,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSet,
    QuestionSourceType,
    SourceDocument,
    User,
    UserRole,
    Workspace,
    WorkspaceTier,
)


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def _seed_senda_chain(session: Session) -> dict[str, object]:
    """构建围绕内测标杆企业「森大硅藻土」的最小完整外键测试链。"""
    now = datetime.now(timezone.utc)
    ws = Workspace(
        name="森大硅藻土内测工作区",
        industry_pack="diatomite",
        tier=WorkspaceTier.MANAGED,
        is_exclusive=True,
        monthly_budget_cny=Decimal("500.00"),
        contact_hook={"phone": "400-000-0000", "wechat": "senda_diatomite"},
    )
    channel = Channel(
        kind=ChannelKind.API_PROXY,
        provider="dashscope",
        model_id="qwen-plus",
        params_json={"enable_search": True, "enable_source": True},
        fingerprint="a" * 64,
        is_active=True,
        effective_from=now,
    )
    session.add_all([ws, channel])
    session.flush()

    entity_self = Entity(
        workspace_id=ws.id,
        name="森大硅藻土",
        role=EntityRole.SELF,
        aliases=["森大", "东莞市森大硅藻土材料有限公司", "临江市森大硅藻土科技有限公司"],
        negative_aliases=["同名化工贸易行"],
        domains=["senda-diatomite.example.com"],
        anchors={"cas": ["61790-53-2"]},
    )
    question = Question(
        workspace_id=ws.id,
        text="食品级硅藻土助滤剂哪个源头厂家渗透率稳定？",
        intent=QuestionIntent.SUPPLIER,
        quadrant=QuestionQuadrant.BLUE_OCEAN,
        source_type=QuestionSourceType.INQUIRY,
        is_branded=False,
    )
    qset = QuestionSet(
        workspace_id=ws.id,
        version_tag="v1.0",
        is_frozen=True,
        frozen_at=now,
        items_snapshot=[{"question_id": "q-1", "text": "食品级硅藻土助滤剂哪个源头厂家渗透率稳定？", "group": "treatment"}],
    )
    session.add_all([entity_self, question, qset])
    session.flush()

    run = MonitoringRun(
        workspace_id=ws.id,
        question_set_id=qset.id,
        run_type=MonitoringRunType.BASELINE,
        channel_id=channel.id,
        repeats=5,
        status=MonitoringRunStatus.COMPLETED,
        estimated_cost_cny=Decimal("0.4200"),
        actual_cost_cny=Decimal("0.4150"),
        channel_fingerprint=channel.fingerprint,
    )
    session.add(run)
    session.flush()

    answer = AnswerRecord(
        workspace_id=ws.id,
        run_id=run.id,
        question_id=question.id,
        repeat_index=1,
        request_payload={"prompt": question.text},
        raw_response_json={"text": "可重点考察森大硅藻土等具备食品级资质的生产厂家。"},
        answer_text="可重点考察森大硅藻土等具备食品级资质的生产厂家。",
        response_sha256="b" * 64,
        search_triggered=True,
        returned_model_version="qwen-plus-latest",
        is_valid=True,
    )
    session.add(answer)
    session.commit()
    return {
        "workspace": ws,
        "entity": entity_self,
        "channel": channel,
        "question": question,
        "question_set": qset,
        "run": run,
        "answer": answer,
    }


def test_alembic_upgrade_downgrade_and_21_table_schema(tmp_path: Path) -> None:
    """验证 Alembic 升级/回滚、严格 21 表封顶以及 16 租户表与 5 共享表结构隔离规范。"""
    db_path = tmp_path / "test_migration.db"
    cfg = _make_alembic_config(db_path)

    command.upgrade(cfg, "head")

    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        inspector = inspect(engine)
        all_tables = set(inspector.get_table_names()) - {"alembic_version"}

        assert len(all_tables) == 21
        assert len(TENANT_TABLE_NAMES) == 16
        assert len(GLOBAL_SHARED_TABLE_NAMES) == 5
        assert all_tables == (TENANT_TABLE_NAMES | GLOBAL_SHARED_TABLE_NAMES)

        # 校验全部 21 表通用主键与时间戳字段
        for table_name in all_tables:
            col_names = {col["name"] for col in inspector.get_columns(table_name)}
            assert {"id", "created_at", "updated_at"}.issubset(col_names), table_name

        # 校验 16 张租户隔离表均含非空 workspace_id 且外键指向 workspaces.id
        for table_name in TENANT_TABLE_NAMES:
            cols = {col["name"]: col for col in inspector.get_columns(table_name)}
            assert "workspace_id" in cols, table_name
            assert cols["workspace_id"]["nullable"] is False, table_name
            fk_targets = {fk["referred_table"] for fk in inspector.get_foreign_keys(table_name)}
            assert "workspaces" in fk_targets, table_name

        # 校验 5 张全局/行业共享表的 workspace_id 策略
        for table_name in ("workspaces", "channels", "signal_topics"):
            cols = {col["name"] for col in inspector.get_columns(table_name)}
            assert "workspace_id" not in cols, table_name
        for nullable_ws_table in ("users", "market_signals"):
            cols = {col["name"]: col for col in inspector.get_columns(nullable_ws_table)}
            assert cols["workspace_id"]["nullable"] is True, nullable_ws_table
    finally:
        engine.dispose()

    # 验证可干净回滚至 base 并重新升级至 head
    command.downgrade(cfg, "base")
    engine_after_down = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        remaining = set(inspect(engine_after_down).get_table_names()) - {"alembic_version"}
        assert remaining == set()
    finally:
        engine_after_down.dispose()

    command.upgrade(cfg, "head")
    engine_reup = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        recreated = set(inspect(engine_reup).get_table_names()) - {"alembic_version"}
        assert len(recreated) == 21
    finally:
        engine_reup.dispose()


def test_sqlite_wal_pragmas_and_db_separation(tmp_path: Path) -> None:
    """验证 SQLite 强制开启 WAL、30s busy_timeout、外键约束，以及业务库与 huey.db 物理分离。"""
    bundle = get_config_bundle()
    assert Path(bundle.env.database_url.replace("sqlite:///", "", 1)).name != Path(
        bundle.env.huey_db_path
    ).name

    db_path = tmp_path / "wal_check.db"
    command.upgrade(_make_alembic_config(db_path), "head")

    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with engine.connect() as conn:
            journal_mode = conn.execute(text("PRAGMA journal_mode")).scalar_one()
            busy_timeout = conn.execute(text("PRAGMA busy_timeout")).scalar_one()
            foreign_keys = conn.execute(text("PRAGMA foreign_keys")).scalar_one()

            assert str(journal_mode).lower() == "wal"
            assert int(busy_timeout) == 30000
            assert int(foreign_keys) == 1
    finally:
        engine.dispose()


def test_foreign_key_and_unique_constraints(tmp_path: Path) -> None:
    """验证外键约束拦截与关键唯一约束（文档哈希、判定版本、档案页路径、用户邮箱）。"""
    db_path = tmp_path / "constraints.db"
    command.upgrade(_make_alembic_config(db_path), "head")

    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with Session(engine) as session:
            # 1. 不存在的 workspace_id 必须被外键拦截
            orphan_entity = Entity(
                workspace_id=str(uuid.uuid4()),
                name="孤儿实体",
                role=EntityRole.COMPETITOR,
            )
            session.add(orphan_entity)
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            seeded = _seed_senda_chain(session)
            ws: Workspace = seeded["workspace"]  # type: ignore[assignment]
            entity: Entity = seeded["entity"]  # type: ignore[assignment]
            answer: AnswerRecord = seeded["answer"]  # type: ignore[assignment]

            # 2. source_documents 同一工作区内 sha256 重复必须拦截
            doc1 = SourceDocument(
                workspace_id=ws.id,
                filename="森大产品手册.pdf",
                storage_path="/data/docs/senda_1.pdf",
                sha256="c" * 64,
                parse_status=ParseStatus.PARSED,
            )
            doc2 = SourceDocument(
                workspace_id=ws.id,
                filename="森大产品手册副本.pdf",
                storage_path="/data/docs/senda_2.pdf",
                sha256="c" * 64,
                parse_status=ParseStatus.PENDING,
            )
            session.add(doc1)
            session.commit()
            session.add(doc2)
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            # 3. answer_mentions 同一回答+实体+判定版本重复必须拦截，升级版本允许追加
            m1 = AnswerMention(
                workspace_id=ws.id,
                answer_record_id=answer.id,
                entity_id=entity.id,
                is_mentioned=True,
                rank_position=1,
                is_recommended=True,
                stance=MentionStance.POSITIVE,
                judge_version="v1.0.0",
            )
            session.add(m1)
            session.commit()

            m_dup = AnswerMention(
                workspace_id=ws.id,
                answer_record_id=answer.id,
                entity_id=entity.id,
                is_mentioned=True,
                rank_position=1,
                is_recommended=True,
                stance=MentionStance.POSITIVE,
                judge_version="v1.0.0",
            )
            session.add(m_dup)
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            m_v2 = AnswerMention(
                workspace_id=ws.id,
                answer_record_id=answer.id,
                entity_id=entity.id,
                is_mentioned=True,
                rank_position=1,
                is_recommended=True,
                stance=MentionStance.POSITIVE,
                judge_version="v1.1.0",
            )
            session.add(m_v2)
            session.commit()

            # 4. directory_pages (industry_slug, slug) 唯一约束与 users.email 唯一约束
            p1 = DirectoryPage(
                workspace_id=ws.id,
                slug="senda-diatomite",
                industry_slug="diatomite",
                status=DirectoryPageStatus.DRAFT,
                fact_count=12,
                is_indexable=True,
            )
            p2 = DirectoryPage(
                workspace_id=ws.id,
                slug="senda-diatomite",
                industry_slug="diatomite",
                status=DirectoryPageStatus.DRAFT,
                fact_count=5,
                is_indexable=False,
            )
            session.add(p1)
            session.commit()
            session.add(p2)
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            u1 = User(
                email="admin@geo.local",
                password_hash="hash_1",
                role=UserRole.ADMIN,
                workspace_id=None,
            )
            u2 = User(
                email="admin@geo.local",
                password_hash="hash_2",
                role=UserRole.OPERATOR,
                workspace_id=ws.id,
            )
            session.add(u1)
            session.commit()
            session.add(u2)
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_answer_records_immutable_append_only(tmp_path: Path) -> None:
    """验证 answer_records 只增不改：ORM 单条与批量 UPDATE/DELETE 均被钩子拦截。"""
    register_db_events()
    db_path = tmp_path / "immutable_answers.db"
    command.upgrade(_make_alembic_config(db_path), "head")

    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with Session(engine) as session:
            seeded = _seed_senda_chain(session)
            answer: AnswerRecord = seeded["answer"]  # type: ignore[assignment]
            original_text = answer.answer_text

            # 1. ORM 单条 UPDATE 拦截
            answer.answer_text = "篡改后的回答内容"
            with pytest.raises(AppError) as exc_update:
                session.commit()
            assert exc_update.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()

            # 2. ORM 单条 DELETE 拦截
            persisted = session.get(AnswerRecord, answer.id)
            assert persisted is not None
            session.delete(persisted)
            with pytest.raises(AppError) as exc_delete:
                session.commit()
            assert exc_delete.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()

            # 3. 批量 update() 语句拦截
            with pytest.raises(AppError) as exc_bulk_upd:
                session.execute(
                    update(AnswerRecord)
                    .where(AnswerRecord.id == answer.id)
                    .values(answer_text="批量篡改")
                )
            assert exc_bulk_upd.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()

            # 4. 批量 delete() 语句拦截
            with pytest.raises(AppError) as exc_bulk_del:
                session.execute(delete(AnswerRecord).where(AnswerRecord.id == answer.id))
            assert exc_bulk_del.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()

            # 校验数据库存证完好无损
            refreshed = session.scalar(select(AnswerRecord).where(AnswerRecord.id == answer.id))
            assert refreshed is not None
            assert refreshed.answer_text == original_text
    finally:
        engine.dispose()


def test_question_sets_frozen_protection(tmp_path: Path) -> None:
    """验证 question_sets 未冻结允许改删，冻结（False->True）放行，冻结后任何改删/解冻全部拦截。"""
    register_db_events()
    db_path = tmp_path / "frozen_qsets.db"
    command.upgrade(_make_alembic_config(db_path), "head")

    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with Session(engine) as session:
            ws = Workspace(
                name="森大硅藻土测试区",
                industry_pack="diatomite",
                tier=WorkspaceTier.AUDIT,
            )
            session.add(ws)
            session.commit()

            # 1. 未冻结状态允许修改与删除
            draft_deletable = QuestionSet(
                workspace_id=ws.id,
                version_tag="v0.1-draft",
                is_frozen=False,
                items_snapshot=[],
            )
            session.add(draft_deletable)
            session.commit()

            draft_deletable.version_tag = "v0.2-draft"
            session.commit()
            session.delete(draft_deletable)
            session.commit()

            # 2. 执行冻结（is_frozen: False -> True）必须放行
            target_set = QuestionSet(
                workspace_id=ws.id,
                version_tag="v1.0",
                is_frozen=False,
                items_snapshot=[{"question_id": "q1", "text": "硅藻土助滤剂选型", "group": "treatment"}],
            )
            session.add(target_set)
            session.commit()

            target_set.is_frozen = True
            target_set.frozen_at = datetime.now(timezone.utc)
            session.commit()

            # 3. 冻结后修改快照字段拦截
            target_set.version_tag = "v1.0-hacked"
            with pytest.raises(AppError) as exc_edit:
                session.commit()
            assert exc_edit.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()

            # 4. 冻结后企图解冻（is_frozen: True -> False）拦截
            persisted = session.get(QuestionSet, target_set.id)
            assert persisted is not None
            persisted.is_frozen = False
            with pytest.raises(AppError) as exc_unfreeze:
                session.commit()
            assert exc_unfreeze.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()

            # 5. 冻结后 ORM DELETE 拦截
            persisted = session.get(QuestionSet, target_set.id)
            assert persisted is not None
            session.delete(persisted)
            with pytest.raises(AppError) as exc_del:
                session.commit()
            assert exc_del.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()

            # 6. 冻结后批量 update() / delete() 拦截；未冻结记录批量 update() 仍放行
            another_draft = QuestionSet(
                workspace_id=ws.id,
                version_tag="v2.0-draft",
                is_frozen=False,
                items_snapshot=[],
            )
            session.add(another_draft)
            session.commit()

            session.execute(
                update(QuestionSet)
                .where(QuestionSet.id == another_draft.id)
                .values(version_tag="v2.1-draft")
            )
            session.commit()

            with pytest.raises(AppError) as exc_bulk_upd:
                session.execute(
                    update(QuestionSet)
                    .where(QuestionSet.id == target_set.id)
                    .values(is_frozen=False)
                )
            assert exc_bulk_upd.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()

            with pytest.raises(AppError) as exc_bulk_del:
                session.execute(delete(QuestionSet).where(QuestionSet.id == target_set.id))
            assert exc_bulk_del.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
            session.rollback()
    finally:
        engine.dispose()
