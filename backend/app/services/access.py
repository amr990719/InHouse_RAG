"""The single place that decides who may see or change a folder.

Routes call `group()` before touching a folder, its documents or its chats. Repositories do plain
lookups by id and never decide access. A user who cannot see a folder gets NotFound (404), not
Forbidden, so folder ids are not revealed across organizations or between members.
"""

from uuid import UUID

from app.domain.models import Group, Level, OrgKind, Role
from app.ports.repositories import GroupRepo, OrgRepo


class NotFound(Exception):
    pass


class Forbidden(Exception):
    """The caller can see the folder or organization but lacks the needed level."""


class AccessService:
    def __init__(self, orgs: OrgRepo, groups: GroupRepo) -> None:
        self._orgs, self._groups = orgs, groups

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

    @staticmethod
    def _level(role: Role | None) -> Level:
        """Every member reads every folder of the workspace; only admins write."""
        return Level.NONE if role is None else Level.WRITE if role == Role.ADMIN else Level.READ

    async def group(self, user_id: UUID, group_id: UUID, need: Level) -> tuple[Group, Level]:
        group = await self._groups.get(group_id)
        if group is None:
            raise NotFound
        have = self._level(await self._orgs.role(group.owner_id, user_id))
        if have == Level.NONE:
            raise NotFound
        if have < need:
            raise Forbidden
        return group, have

    async def visible_groups(self, user_id: UUID) -> list[tuple[Group, Level]]:
        memberships = await self._orgs.list_for_user(user_id)
        groups = await self._groups.list_by_orgs([o.id for o, _ in memberships])
        roles = {o.id: r for o, r in memberships}
        return [(g, self._level(roles.get(g.owner_id))) for g in groups]
