"""The team messenger (SOW S12, piece 1: text). No model, no cost, nothing sent outside the app. Plan: plans/messenger-design.md.

  * every role may use it; a conversation is open to its members only, and to anybody else it does not exist (404, never 403);
  * open channels may be joined by anybody except the ICX admin (the vendor): it reads a channel only when management adds it
    (SOW section 9, "platform admins don't read business data"; Ilham, 2026-12-17);
  * message text never goes into the audit log, which keeps ids: conversations made, archived, members changed, messages deleted, pins;
  * the ICX admin may switch it off for everybody: every call then answers 503 `messenger_off` and nothing is deleted;
  * screens poll GET .../messages?since=<rev>: see Conversation.rev in app/models.py."""

import datetime as dt
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import messenger_logic
from app.config import get_settings
from app.db import get_session
from app.deps import audit, require
from app.models import Conversation, ConversationMember, Message, User, as_utc, utcnow
from app.permissions import ROLE_CAPABILITIES, Capability, Role, capabilities_for, is_management

router = APIRouter(prefix="/messenger", tags=["messenger"])
USE, SWITCH = require(Capability.USE_MESSENGER), require(Capability.SWITCH_MESSENGER)
PAGE = 50
MAX_CHANGES = 200  # more than this since the last poll: the screen reads the newest page again
MAX_REPLIES = 500
MAX_MEMBERS = 200
PER_MINUTE = 20  # messages one person may send in a minute


async def _on(user: User = Depends(USE), session: AsyncSession = Depends(get_session)) -> User:
    if not (await messenger_logic.switch_state(session))["enabled"]:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "messenger_off"})
    return user


ON = Depends(_on)
DB = Depends(get_session)
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Topic = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class ContactOut(PersonOut):
    role: str


class ConversationOut(BaseModel):
    id: int
    kind: Literal["channel", "group", "direct"]
    name: str | None
    topic: str | None
    other: PersonOut | None  # the other person of a direct chat
    archived: bool
    muted: bool
    unread: int
    mentioned: bool  # an unread message names me
    last_message_at: dt.datetime | None


class JoinableOut(BaseModel):
    id: int
    name: str
    topic: str | None


class ListOut(BaseModel):
    conversations: list[ConversationOut]
    joinable: list[JoinableOut]
    may_create_channel: bool
    retention_days: int


class MessageOut(BaseModel):
    id: int
    author: PersonOut
    parent_id: int | None
    body: str
    mentions: list[PersonOut]
    pinned: bool
    edited: bool
    deleted: bool
    created_at: dt.datetime
    replies: int
    last_reply_id: int | None
    rev: int  # of two copies of a message, the higher one is the newer


class PageOut(BaseModel):
    rev: int  # send it back as ?since= to get only what changed
    last_id: int  # the newest message of the conversation, thread replies included: what "read" means
    messages: list[MessageOut]
    more: bool = False  # older messages exist (newest page and ?before=)
    reset: bool = False  # too much changed: read the newest page again


class MemberOut(PersonOut):
    role: Literal["owner", "member"]
    active: bool


class DetailOut(BaseModel):
    conversation: ConversationOut
    members: list[MemberOut]
    pinned: list[MessageOut]
    last_read_id: int
    may_manage: bool


class ThreadOut(BaseModel):
    parent: MessageOut
    replies: list[MessageOut]


class ConversationIn(BaseModel):
    kind: Literal["channel", "group"]
    name: Name
    topic: Topic | None = None
    member_ids: list[uuid.UUID] = Field(default=[], max_length=MAX_MEMBERS)


class ConversationEdit(BaseModel):
    """Send only what changes; null empties the topic."""

    name: Name | None = None
    topic: Topic | None = None
    archived: bool | None = None


class DirectIn(BaseModel):
    user_id: uuid.UUID


class MessageIn(BaseModel):
    body: Body
    parent_id: int | None = None
    mentions: list[uuid.UUID] = Field(default=[], max_length=50)


class MessageEdit(BaseModel):
    body: Body
    mentions: list[uuid.UUID] = Field(default=[], max_length=50)


class ReadIn(BaseModel):
    message_id: int


class MuteIn(BaseModel):
    muted: bool


class MembersIn(BaseModel):
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_MEMBERS)


class UnreadOut(BaseModel):
    enabled: bool
    unread: int


class SwitchIn(BaseModel):
    enabled: bool


class SwitchOut(BaseModel):
    enabled: bool
    by: str | None
    at: dt.datetime | None


# ---- helpers ----------------------------------------------------------------------------------


def _gone() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")


def _refuse(code: str, http: int = status.HTTP_409_CONFLICT) -> HTTPException:
    return HTTPException(http, {"code": code})


def _is_boss(user: User) -> bool:
    return is_management(user.role)


def _may_join(user: User) -> bool:
    """Joining an open channel by oneself. Not the ICX admin: see the top of this file."""
    return Role(user.role) != Role.ICX_ADMIN


async def _member(session: AsyncSession, user: User, conversation_id: int, *, lock: bool = False) -> tuple[Conversation, ConversationMember]:
    """The conversation, for a member. A locked one is held until the commit, so changes to it happen one after the other."""
    c = await session.get(Conversation, conversation_id, with_for_update=lock or None)
    m = await session.get(ConversationMember, (conversation_id, user.id)) if c is not None else None
    if c is None or m is None:
        raise _gone()
    return c, m


def _may_manage(c: Conversation, m: ConversationMember | None, user: User) -> bool:
    """The owner of a group or a channel; management for every channel."""
    return c.kind != "direct" and ((m is not None and m.role == "owner") or (c.kind == "channel" and _is_boss(user)))


async def _managed(session: AsyncSession, user: User, conversation_id: int) -> Conversation:
    c = await session.get(Conversation, conversation_id, with_for_update=True)
    m = await session.get(ConversationMember, (conversation_id, user.id)) if c is not None else None
    if c is None or (m is None and not (c.kind == "channel" and _is_boss(user))):
        raise _gone()
    if not _may_manage(c, m, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner may change this conversation")
    return c


async def _own_message(session: AsyncSession, user: User, message_id: int) -> tuple[Conversation, Message]:
    """My own message, with its conversation locked. Somebody else's is refused; one in a conversation I am not in does not exist."""
    c, m = await _message(session, user, message_id)
    if m.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your message")
    return c, m


async def _message(session: AsyncSession, user: User, message_id: int) -> tuple[Conversation, Message]:
    where = (await session.execute(select(Message.conversation_id).where(Message.id == message_id))).scalar_one_or_none()
    if where is None:
        raise _gone()
    c, _ = await _member(session, user, where, lock=True)
    m = await session.get(Message, message_id, populate_existing=True)
    if m is None:
        raise _gone()
    return c, m


def _touch(c: Conversation, *messages: Message) -> None:
    c.rev += 1
    for m in messages:
        m.rev = c.rev


async def _names(session: AsyncSession, ids: set) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {i: n for i, n in (await session.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all()}


async def _out(session: AsyncSession, rows: list[Message]) -> list[MessageOut]:
    if not rows:
        return []
    tops = [m.id for m in rows if m.parent_id is None]
    counts = {p: (n, last) for p, n, last in (await session.execute(
        select(Message.parent_id, func.count(Message.id), func.max(Message.id)).where(Message.parent_id.in_(tops), Message.deleted_at.is_(None))
        .group_by(Message.parent_id))).all()} if tops else {}
    named = {m.id: [uuid.UUID(x) for x in m.mentions or []] for m in rows}
    names = await _names(session, {m.author_id for m in rows} | {x for xs in named.values() for x in xs})
    return [MessageOut(
        id=m.id, author=PersonOut(id=m.author_id, name=names.get(m.author_id, "")), parent_id=m.parent_id, body=m.body,
        mentions=[PersonOut(id=x, name=names[x]) for x in named[m.id] if x in names], pinned=m.pinned_at is not None, edited=m.edited_at is not None,
        deleted=m.deleted_at is not None, created_at=as_utc(m.created_at), replies=counts.get(m.id, (0, None))[0],
        last_reply_id=counts.get(m.id, (0, None))[1], rev=m.rev) for m in rows]


def _unread_of(user: User):
    """Messages after my mark, from other people, not deleted."""
    return and_(Message.conversation_id == ConversationMember.conversation_id, ConversationMember.user_id == user.id,
                Message.id > ConversationMember.last_read_id, Message.author_id != user.id, Message.deleted_at.is_(None))


async def _conversations(session: AsyncSession, user: User, only: int | None = None) -> list[ConversationOut]:
    q = select(Conversation, ConversationMember).join(ConversationMember, and_(
        ConversationMember.conversation_id == Conversation.id, ConversationMember.user_id == user.id))
    if only is not None:
        q = q.where(Conversation.id == only)
    rows = (await session.execute(q)).all()
    if only is None:  # a direct chat nobody has written in yet shows only to the person who opened it
        rows = [(c, m) for c, m in rows if c.kind != "direct" or c.last_message_at is not None or c.created_by == user.id]
    unread = dict((await session.execute(select(Message.conversation_id, func.count(Message.id)).join(ConversationMember, _unread_of(user))
                                         .group_by(Message.conversation_id))).all())
    naming = (await session.execute(select(Message.conversation_id, Message.mentions).join(ConversationMember, _unread_of(user))
                                    .where(Message.mentions.is_not(None)))).all()
    mentioned = {cid for cid, who in naming if str(user.id) in (who or [])}
    directs = [c.id for c, _ in rows if c.kind == "direct"]
    others = {cid: PersonOut(id=i, name=n) for cid, i, n in (await session.execute(
        select(ConversationMember.conversation_id, User.id, User.full_name).join(User, User.id == ConversationMember.user_id)
        .where(ConversationMember.conversation_id.in_(directs), ConversationMember.user_id != user.id))).all()} if directs else {}
    out = [ConversationOut(id=c.id, kind=c.kind, name=c.name, topic=c.topic, other=others.get(c.id), archived=c.archived_at is not None, muted=m.muted,
                           unread=unread.get(c.id, 0), mentioned=c.id in mentioned, last_message_at=as_utc(c.last_message_at)) for c, m in rows]
    return sorted(out, key=lambda x: x.id)


async def _last_id(session: AsyncSession, conversation_id: int) -> int:
    return (await session.execute(select(func.max(Message.id)).where(Message.conversation_id == conversation_id))).scalar_one() or 0


def _users_who_may():
    roles = [r.value for r in Role if Capability.USE_MESSENGER in ROLE_CAPABILITIES[r]]
    return User.is_active.is_(True), User.role.in_(roles)


async def _check_people(session: AsyncSession, ids: set[uuid.UUID]) -> None:
    found = set((await session.execute(select(User.id).where(User.id.in_(ids), *_users_who_may()))).scalars())
    if found != ids:
        raise _refuse("person_unavailable", status.HTTP_422_UNPROCESSABLE_ENTITY)


async def _members_only(session: AsyncSession, conversation_id: int, ids: list[uuid.UUID]) -> list[str] | None:
    """The mentions that are members, in a fixed order; none when no one is left."""
    if not ids:
        return None
    found = (await session.execute(select(ConversationMember.user_id).where(
        ConversationMember.conversation_id == conversation_id, ConversationMember.user_id.in_(ids)))).scalars()
    return sorted(str(i) for i in found) or None


# ---- the switch and the badge -------------------------------------------------------------------


@router.get("/switch", response_model=SwitchOut)
async def read_switch(_: User = Depends(SWITCH), session: AsyncSession = DB) -> dict:
    return await messenger_logic.switch_state(session)


@router.post("/switch", response_model=SwitchOut)
async def set_switch(body: SwitchIn, request: Request, user: User = Depends(SWITCH), session: AsyncSession = DB) -> dict:
    was = await messenger_logic.switch_state(session)
    if was["enabled"] == body.enabled:
        return was
    value = await messenger_logic.set_enabled(session, user, body.enabled, utcnow())
    audit(session, "messenger_on" if body.enabled else "messenger_off", user=user, request=request)
    await session.commit()
    return value


@router.get("/unread", response_model=UnreadOut)
async def unread(user: User = Depends(USE), session: AsyncSession = DB) -> UnreadOut:
    """The menu's badge. Also tells the menu whether the messenger is switched on, so this call answers when it is off."""
    if not (await messenger_logic.switch_state(session))["enabled"]:
        return UnreadOut(enabled=False, unread=0)
    n = (await session.execute(select(func.count(Message.id)).join(ConversationMember, _unread_of(user)).join(
        Conversation, Conversation.id == Message.conversation_id)
        .where(ConversationMember.muted.is_(False), Conversation.archived_at.is_(None)))).scalar_one()
    return UnreadOut(enabled=True, unread=n)


@router.get("/people", response_model=list[ContactOut])
async def people(_: User = ON, session: AsyncSession = DB) -> list[ContactOut]:
    """Who can be written to. Names and roles, no email addresses."""
    rows = (await session.execute(select(User.id, User.full_name, User.role).where(*_users_who_may()).order_by(User.full_name))).all()
    return [ContactOut(id=i, name=n, role=r) for i, n, r in rows]


# ---- conversations ------------------------------------------------------------------------------


@router.get("/conversations", response_model=ListOut)
async def conversations(user: User = ON, session: AsyncSession = DB) -> ListOut:
    mine = await _conversations(session, user)
    rows = [] if not _may_join(user) else (await session.execute(select(Conversation).where(
        Conversation.kind == "channel", Conversation.archived_at.is_(None), Conversation.id.not_in([c.id for c in mine])).order_by(Conversation.name))).scalars()
    return ListOut(conversations=mine, joinable=[JoinableOut(id=c.id, name=c.name or "", topic=c.topic) for c in rows], may_create_channel=_is_boss(user),
                   retention_days=get_settings().messenger_retention_days)


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create(body: ConversationIn, request: Request, user: User = ON, session: AsyncSession = DB) -> ConversationOut:
    if body.kind == "channel" and not _is_boss(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only management creates channels")
    people = set(body.member_ids) - {user.id}
    await _check_people(session, people)
    c = Conversation(kind=body.kind, name=body.name, topic=body.topic or None, created_by=user.id)
    session.add(c)
    await session.flush()
    session.add(ConversationMember(conversation_id=c.id, user_id=user.id, role="owner"))
    session.add_all([ConversationMember(conversation_id=c.id, user_id=i) for i in people])
    audit(session, "conversation_created", user=user, request=request, detail={"conversation": c.id, "kind": c.kind, "members": len(people) + 1})
    await session.commit()
    return (await _conversations(session, user, c.id))[0]


@router.post("/direct", response_model=ConversationOut)
async def direct(body: DirectIn, user: User = ON, session: AsyncSession = DB) -> ConversationOut:
    """Open the direct chat with one person, or make it. Two people have one, whoever opened it first."""
    me, other = user.id, body.user_id
    if other == me:
        raise _refuse("yourself", status.HTTP_422_UNPROCESSABLE_ENTITY)
    key = ":".join(sorted((str(me), str(other))))
    find = select(Conversation.id).where(Conversation.direct_key == key)
    cid = (await session.execute(find)).scalar_one_or_none()
    if cid is None:
        await _check_people(session, {other})
        c = Conversation(kind="direct", direct_key=key, created_by=me)
        session.add(c)
        try:
            await session.flush()
            session.add_all([ConversationMember(conversation_id=c.id, user_id=i) for i in (me, other)])
            await session.commit()
            cid = c.id
        except IntegrityError:  # the other person opened it in the same moment
            await session.rollback()
            await session.refresh(user)
            cid = (await session.execute(find)).scalar_one()
    return (await _conversations(session, user, cid))[0]


@router.get("/conversations/{conversation_id}", response_model=DetailOut)
async def detail(conversation_id: int, user: User = ON, session: AsyncSession = DB) -> DetailOut:
    c, me = await _member(session, user, conversation_id)
    rows = (await session.execute(select(ConversationMember.role, User.id, User.full_name, User.is_active).join(
        User, User.id == ConversationMember.user_id).where(ConversationMember.conversation_id == c.id).order_by(User.full_name))).all()
    pins = (await session.execute(select(Message).where(Message.conversation_id == c.id, Message.pinned_at.is_not(None))
                                  .order_by(Message.pinned_at.desc()))).scalars().all()
    return DetailOut(conversation=(await _conversations(session, user, c.id))[0],
                     members=[MemberOut(id=i, name=n, role=r, active=a) for r, i, n, a in rows], pinned=await _out(session, list(pins)),
                     last_read_id=me.last_read_id, may_manage=_may_manage(c, me, user))


@router.patch("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def edit_conversation(conversation_id: int, body: ConversationEdit, request: Request, user: User = ON, session: AsyncSession = DB) -> None:
    c = await _managed(session, user, conversation_id)
    if body.name is not None:
        c.name = body.name
    if "topic" in body.model_fields_set:
        c.topic = body.topic or None
    if body.archived is not None and body.archived != (c.archived_at is not None):
        c.archived_at = utcnow() if body.archived else None
        audit(session, "conversation_archived" if body.archived else "conversation_reopened", user=user, request=request, detail={"conversation": c.id})
    await session.commit()


@router.post("/conversations/{conversation_id}/join", status_code=status.HTTP_204_NO_CONTENT)
async def join(conversation_id: int, request: Request, user: User = ON, session: AsyncSession = DB) -> None:
    c = await session.get(Conversation, conversation_id, with_for_update=True)
    if c is None:
        raise _gone()
    if await session.get(ConversationMember, (c.id, user.id)) is not None:
        return
    if c.kind != "channel" or c.archived_at is not None or not _may_join(user):
        raise _gone()
    session.add(ConversationMember(conversation_id=c.id, user_id=user.id, last_read_id=await _last_id(session, c.id)))
    audit(session, "conversation_joined", user=user, request=request, detail={"conversation": c.id})
    await session.commit()


@router.post("/conversations/{conversation_id}/members", status_code=status.HTTP_204_NO_CONTENT)
async def add_members(conversation_id: int, body: MembersIn, request: Request, user: User = ON, session: AsyncSession = DB) -> None:
    """They can read what was written before; it counts as read."""
    c = await _managed(session, user, conversation_id)
    there = set((await session.execute(select(ConversationMember.user_id).where(ConversationMember.conversation_id == c.id))).scalars())
    new = set(body.user_ids) - there
    if len(there) + len(new) > MAX_MEMBERS:
        raise _refuse("too_many_members")
    await _check_people(session, new)
    last = await _last_id(session, c.id)
    for i in new:
        session.add(ConversationMember(conversation_id=c.id, user_id=i, last_read_id=last))
        audit(session, "conversation_member_added", user=user, request=request, detail={"conversation": c.id, "target": str(i)})
    await session.commit()


@router.delete("/conversations/{conversation_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(conversation_id: int, user_id: uuid.UUID, request: Request, user: User = ON, session: AsyncSession = DB) -> None:
    """Leave (myself), or take somebody out (owner; management for channels). When the last owner goes, the longest-standing member owns it."""
    if user_id == user.id:
        c, _ = await _member(session, user, conversation_id, lock=True)
    else:
        c = await _managed(session, user, conversation_id)
    if c.kind == "direct":
        raise _refuse("direct_has_two")
    gone = await session.get(ConversationMember, (c.id, user_id))
    if gone is None:
        return
    await session.delete(gone)
    await session.flush()
    rest = (await session.execute(select(ConversationMember).where(ConversationMember.conversation_id == c.id)
                                  .order_by(ConversationMember.joined_at, ConversationMember.user_id))).scalars().all()
    if not rest and c.kind == "group":
        c.archived_at = c.archived_at or utcnow()  # nobody can open it any more; the retention removes its messages
    elif rest and not any(m.role == "owner" for m in rest):
        rest[0].role = "owner"
    audit(session, "conversation_left" if user_id == user.id else "conversation_member_removed", user=user, request=request,
          detail={"conversation": c.id, "target": str(user_id)})
    await session.commit()


@router.post("/conversations/{conversation_id}/mute", status_code=status.HTTP_204_NO_CONTENT)
async def mute(conversation_id: int, body: MuteIn, user: User = ON, session: AsyncSession = DB) -> None:
    _, m = await _member(session, user, conversation_id)
    m.muted = body.muted
    await session.commit()


@router.post("/conversations/{conversation_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(conversation_id: int, body: ReadIn, user: User = ON, session: AsyncSession = DB) -> None:
    """Read up to this message. The mark only moves forward, and never past the newest message."""
    c, m = await _member(session, user, conversation_id)
    to = min(body.message_id, await _last_id(session, c.id))
    if to > m.last_read_id:
        m.last_read_id = to
        await session.commit()


# ---- messages -----------------------------------------------------------------------------------


@router.get("/conversations/{conversation_id}/messages", response_model=PageOut)
async def messages(conversation_id: int, before: Annotated[int | None, Query(ge=1)] = None, since: Annotated[int | None, Query(ge=0)] = None,
                   user: User = ON, session: AsyncSession = DB) -> PageOut:
    """The newest page, or the page before a message (both oldest first, without thread replies). With ?since= everything that changed after
    that rev, replies included."""
    c, _ = await _member(session, user, conversation_id)
    rev, last = c.rev, await _last_id(session, c.id)  # read before the messages: a change in between is sent again next time, never lost
    q = select(Message).where(Message.conversation_id == c.id)
    if since is not None:
        rows = (await session.execute(q.where(Message.rev > since).order_by(Message.id).limit(MAX_CHANGES + 1))).scalars().all()
        if len(rows) > MAX_CHANGES:
            return PageOut(rev=rev, last_id=last, messages=[], reset=True)
        return PageOut(rev=rev, last_id=last, messages=await _out(session, list(rows)))
    q = q.where(Message.parent_id.is_(None))
    if before is not None:
        q = q.where(Message.id < before)
    rows = list((await session.execute(q.order_by(Message.id.desc()).limit(PAGE + 1))).scalars())
    return PageOut(rev=rev, last_id=last, messages=await _out(session, rows[:PAGE][::-1]), more=len(rows) > PAGE)


@router.post("/conversations/{conversation_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def send(conversation_id: int, body: MessageIn, user: User = ON, session: AsyncSession = DB) -> MessageOut:
    c, _ = await _member(session, user, conversation_id, lock=True)
    if c.archived_at is not None:
        raise _refuse("archived")
    now = utcnow()
    sent = (await session.execute(select(func.count(Message.id)).where(
        Message.author_id == user.id, Message.created_at > now - dt.timedelta(minutes=1)))).scalar_one()
    if sent >= PER_MINUTE:
        raise _refuse("too_fast", status.HTTP_429_TOO_MANY_REQUESTS)
    parent = None
    if body.parent_id is not None:
        parent = await session.get(Message, body.parent_id)
        if parent is None or parent.conversation_id != c.id or parent.parent_id is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A reply belongs to a message of this conversation")
    m = Message(conversation_id=c.id, author_id=user.id, parent_id=body.parent_id, body=body.body, created_at=now,
                mentions=await _members_only(session, c.id, body.mentions))
    _touch(c, m, *([parent] if parent else []))  # the parent's reply count changed
    c.last_message_at = now
    session.add(m)
    await session.commit()
    return (await _out(session, [m]))[0]


@router.patch("/messages/{message_id}", response_model=MessageOut)
async def edit(message_id: int, body: MessageEdit, user: User = ON, session: AsyncSession = DB) -> MessageOut:
    """The new text replaces the old one, which is not kept."""
    c, m = await _own_message(session, user, message_id)
    if m.deleted_at is not None:
        raise _refuse("deleted")
    if c.archived_at is not None:
        raise _refuse("archived")
    if m.body != body.body:
        m.body, m.edited_at = body.body, utcnow()
        m.mentions = await _members_only(session, c.id, body.mentions)
        _touch(c, m)
        await session.commit()
    return (await _out(session, [m]))[0]


@router.delete("/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(message_id: int, request: Request, user: User = ON, session: AsyncSession = DB) -> None:
    c, m = await _own_message(session, user, message_id)
    if m.deleted_at is not None:
        return
    m.body, m.mentions, m.pinned_at, m.pinned_by, m.deleted_at = "", None, None, None, utcnow()
    parent = await session.get(Message, m.parent_id) if m.parent_id else None
    _touch(c, m, *([parent] if parent else []))
    audit(session, "message_deleted", user=user, request=request, detail={"conversation": c.id, "message": m.id})
    await session.commit()


@router.get("/messages/{message_id}/thread", response_model=ThreadOut)
async def thread(message_id: int, user: User = ON, session: AsyncSession = DB) -> ThreadOut:
    m = await session.get(Message, message_id)
    if m is None:
        raise _gone()
    await _member(session, user, m.conversation_id)
    if m.parent_id is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A reply has no thread of its own")
    rows = list((await session.execute(select(Message).where(Message.parent_id == m.id).order_by(Message.id.desc()).limit(MAX_REPLIES))).scalars())
    out = await _out(session, [m, *rows[::-1]])
    return ThreadOut(parent=out[0], replies=out[1:])


async def _pin(session: AsyncSession, user: User, request: Request, message_id: int, on: bool) -> None:
    c, m = await _message(session, user, message_id)
    if m.deleted_at is not None:
        raise _refuse("deleted")
    if (m.pinned_at is not None) == on:
        return
    m.pinned_at, m.pinned_by = (utcnow(), user.id) if on else (None, None)
    _touch(c, m)
    audit(session, "message_pinned" if on else "message_unpinned", user=user, request=request, detail={"conversation": c.id, "message": m.id})
    await session.commit()


@router.post("/messages/{message_id}/pin", status_code=status.HTTP_204_NO_CONTENT)
async def pin(message_id: int, request: Request, user: User = ON, session: AsyncSession = DB) -> None:
    await _pin(session, user, request, message_id, True)


@router.delete("/messages/{message_id}/pin", status_code=status.HTTP_204_NO_CONTENT)
async def unpin(message_id: int, request: Request, user: User = ON, session: AsyncSession = DB) -> None:
    await _pin(session, user, request, message_id, False)
