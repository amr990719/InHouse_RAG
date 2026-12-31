"""The single place that decides who may see or change a folder.

Routes call `group()` before touching a folder, its documents or its chats. Repositories do plain
lookups by id and never decide access. A user who cannot see a folder gets NotFound (404), not
Forbidden, so folder ids are not revealed across organizations or between members.

`decide()` is the only rule set. Routes, chat retrieval and the admin's "check access" page all use
it, so what the page explains is what the chat does.
"""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from app.domain.models import FolderGrant, Group, Level, OrgKind, Role, Visibility
from app.ports.repositories import AccessRepo, GroupRepo, OrgRepo


class NotFound(Exception):
    pass


class Forbidden(Exception):
    """The caller can see the folder or organization but lacks the needed level."""


class AdminNoChat(Forbidden):
    """Company admins set the workspace up; they do not chat with its documents."""


@dataclass(frozen=True)
class Reason:
    kind: Literal[
        "not_member", "admin", "company", "department", "person", "private_own", "private_other",
        "no_grant",
    ]  # fmt: skip
    department_id: UUID | None = None


@dataclass(frozen=True)
class Decision:
    level: Level
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class Facts:
    """Everything about one user in one organization that the rules look at."""

    user_id: UUID
    role: Role | None
    departments: frozenset[UUID] = frozenset()
    grants: dict[UUID, list[FolderGrant]] = field(default_factory=dict)  # by folder


def decide(facts: Facts, folder: Group) -> Decision:
    """Order matters: outsiders see nothing, a private folder belongs to its owner alone, admins
    manage everything else, and members read what is open to all or was granted to them. Grants
    only add access; there are no "deny" rules, so the outcome never depends on their order."""
    if facts.role is None:
        return Decision(Level.NONE, (Reason("not_member"),))
    if folder.visibility == Visibility.PRIVATE:
        if folder.private_to == facts.user_id:
            return Decision(Level.WRITE, (Reason("private_own"),))
        return Decision(Level.NONE, (Reason("private_other"),))
    if facts.role == Role.ADMIN:
        return Decision(Level.WRITE, (Reason("admin"),))
    if folder.visibility == Visibility.COMPANY:
        return Decision(Level.READ, (Reason("company"),))
    why = [
        Reason("person") if g.user_id else Reason("department", g.department_id)
        for g in facts.grants.get(folder.id, [])
        if g.user_id == facts.user_id or (g.department_id in facts.departments)
    ]
    return Decision(Level.READ, tuple(why)) if why else Decision(Level.NONE, (Reason("no_grant"),))


class AccessService:
    def __init__(self, orgs: OrgRepo, groups: GroupRepo, rules: AccessRepo) -> None:
        self._orgs, self._groups, self._rules = orgs, groups, rules

    async def workspace_id(self, user_id: UUID) -> UUID:
        """The one workspace a user works in: their operator-provisioned company, else their own."""
        orgs = await self._orgs.list_for_user(user_id)
        return next((o.id for o, _ in orgs if o.kind == OrgKind.COMPANY), user_id)

    async def org_role(self, user_id: UUID, org_id: UUID, *, admin: bool = False) -> Role:
        role = await self._orgs.role(org_id, user_id)
        if role is None:
            raise NotFound
        if admin and role != Role.ADMIN:
            raise Forbidden
        return role

    async def facts(self, user_id: UUID, org_id: UUID, role: Role | None = None) -> Facts:
        role = role or await self._orgs.role(org_id, user_id)
        if role != Role.MEMBER:  # outsiders and admins: no rule looks further
            return Facts(user_id, role)
        grants: dict[UUID, list[FolderGrant]] = {}
        for g in await self._rules.grants(org_id):
            grants.setdefault(g.group_id, []).append(g)
        departments = await self._rules.departments_of(org_id, user_id)
        return Facts(user_id, role, frozenset(departments), grants)

    async def group(self, user_id: UUID, group_id: UUID, need: Level) -> tuple[Group, Level]:
        group = await self._groups.get(group_id)
        if group is None:
            raise NotFound
        have = decide(await self.facts(user_id, group.owner_id), group).level
        if have == Level.NONE:
            raise NotFound
        if have < need:
            raise Forbidden
        return group, have

    async def visible_groups(self, user_id: UUID) -> list[tuple[Group, Level]]:
        memberships = await self._orgs.list_for_user(user_id)
        groups = await self._groups.list_by_orgs([o.id for o, _ in memberships])
        facts = {o.id: await self.facts(user_id, o.id, r) for o, r in memberships}
        found = [(g, decide(facts[g.owner_id], g).level) for g in groups]
        return [(g, level) for g, level in found if level > Level.NONE]

    async def readable(self, user_id: UUID, org_id: UUID) -> list[Group]:
        """The folders of one organization this user may read, computed now (never cached)."""
        facts = await self.facts(user_id, org_id)
        groups = await self._groups.list_by_orgs([org_id])
        return [g for g in groups if decide(facts, g).level >= Level.READ]

    async def explain(self, user_id: UUID, org_id: UUID) -> list[tuple[Group, Decision]]:
        """Every folder of the organization with this user's level and the reasons for it."""
        facts = await self.facts(user_id, org_id)
        return [(g, decide(facts, g)) for g in await self._groups.list_by_orgs([org_id])]

    async def can_chat(self, user_id: UUID, org_id: UUID) -> bool:
        """Everyone but a company's admins. The admin of a personal workspace is its only user."""
        if await self._orgs.role(org_id, user_id) != Role.ADMIN:
            return True
        org = await self._orgs.get(org_id)
        return org is None or org.kind != OrgKind.COMPANY

    async def chat_group(self, user_id: UUID, group_id: UUID) -> Group:
        """The folder, if this user may chat with it."""
        group, _ = await self.group(user_id, group_id, Level.READ)
        if not await self.can_chat(user_id, group.owner_id):
            raise AdminNoChat
        return group

    async def chat_org(self, user_id: UUID, org_id: UUID) -> list[Group]:
        """The folders a chat over the whole workspace may use for this user, right now."""
        await self.org_role(user_id, org_id)
        if not await self.can_chat(user_id, org_id):
            raise AdminNoChat
        return await self.readable(user_id, org_id)
