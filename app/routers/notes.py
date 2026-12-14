from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user_id, get_owned_note
from app.database import get_db
from app.schemas import NoteDetail, NoteCreate, NotePage, NoteUpdate, NoteTagsUpdate
from app.models import Note, Tag
from app.services import get_or_create_tags
from sqlalchemy import func, or_, select
from sqlalchemy.orm import load_only

from datetime import datetime

router = APIRouter(
    prefix="/notes",
    tags=["notes"],
)


@router.post("", response_model=NoteDetail, status_code=201)
async def create_note(
        payload: NoteCreate,
        user_id: int = Depends(get_current_user_id),
        db: AsyncSession = Depends(get_db),
):
    tags = await get_or_create_tags(db, user_id, payload.tags)
    note = Note(
        user_id=user_id,
        title=payload.title,
        content=payload.content,
        created_at=payload.created_at,
    )
    note.tags = tags
    db.add(note)
    await db.commit()
    return note


@router.get("/{note_id}", response_model=NoteDetail)
async def get_note(note: Note = Depends(get_owned_note)):
    return note


@router.get("", response_model=NotePage)
async def get_notes(
        user_id: int = Depends(get_current_user_id),
        keyword: str | None = None,
        tag: str | None = None,
        page: int = Query(1, ge=1),
        size: int = Query(20, ge=1, le=100),
        db: AsyncSession = Depends(get_db),
):
    conditions = [Note.user_id == user_id, Note.is_archived.is_(False)]
    if keyword:
        conditions.append(
            or_(
                Note.title.contains(keyword, autoescape=True),
                Note.content.contains(keyword, autoescape=True),
            )
        )
    if tag:
        conditions.append(Note.tags.any(Tag.name == tag))
    total = await db.scalar(select(func.count()).select_from(Note).where(*conditions))
    items = await db.scalars(
        select(Note)
        # 列表只返回摘要（NoteListItem 不含 content），content 是 mediumtext，
        # MySQL 对它做行外存储，读出来要额外的随机 IO。用 load_only 把这一列
        # 从 SELECT 里摘掉，省下的是数据库读取，不只是传输量。
        # 注意两点：
        #   1. Note.tags 是 relationship，不受 load_only 影响，仍按 lazy="selectin" 加载
        #   2. load_only 排除的列会变成「延迟加载」，异步下访问它会抛 MissingGreenlet，
        #      所以序列化必须只碰 NoteListItem 声明过的字段
        .options(load_only(
            Note.id,
            Note.title,
            Note.created_at,
            Note.updated_at,
            Note.is_pinned,
            Note.is_archived,
        ))
        .where(*conditions)
        # id.desc() 是兜底：updated_at 精度只到秒，同一秒内多条记录的顺序由数据库决定，
        # 而 OFFSET 分页要求排序完全确定，否则翻页会重复或漏掉记录
        .order_by(Note.is_pinned.desc(), Note.updated_at.desc(), Note.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return NotePage(total=total, items=items.all())


@router.patch("/{note_id}", response_model=NoteDetail)
async def update_note(
        payload: NoteUpdate,
        note: Note = Depends(get_owned_note),
        user_id: int = Depends(get_current_user_id),
        db: AsyncSession = Depends(get_db),
):
    update_data = payload.model_dump(exclude_unset=True, exclude_none=True)
    tag_names = update_data.pop("tags", None)
    for k, v in update_data.items():
        setattr(note, k, v)
    if tag_names is not None:
        note.tags = await get_or_create_tags(db, user_id, tag_names)
        note.updated_at = datetime.now()
    await db.commit()
    return note


@router.put("/{note_id}/tags", response_model=NoteDetail)
async def update_tags(
        payload: NoteTagsUpdate,
        note: Note = Depends(get_owned_note),
        user_id: int = Depends(get_current_user_id),
        db: AsyncSession = Depends(get_db),
):
    note.tags = await get_or_create_tags(db, user_id, payload.tags)
    note.updated_at = datetime.now()
    await db.commit()
    return note


@router.delete("/{note_id}", status_code=204)
async def delete_note(
        note: Note = Depends(get_owned_note),
        db: AsyncSession = Depends(get_db),
):
    await db.delete(note)
    await db.commit()
    return None
