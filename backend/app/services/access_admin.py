"""What a company admin does on the Access page: departments, who is in them, which folders they
may read, and "check access" for one person. Reads and writes facts only; the rules that turn them
into access are in AccessService.decide(). Every change is audited.
"""

from dataclasses import dataclass
from uuid import UUID, uuid4

from app.domain.models import (
    Department,
    DocumentStatus,
    DuplicateDepartment,
    FolderGrant,
    Group,
    Role,
    Visibility,
)
from app.ports.repositories import AccessRepo, DocumentRepo, GroupRepo, OrgRepo
from app.ports.tenancy import AuditRepo
from app.services.access import AccessService, Decision, NotFound

_GONE = (DocumentStatus.DELETING, DocumentStatus.DELETED)


class AccessAdminError(Exception):
    """Message is safe to show to the user."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


@dataclass(frozen=True)
class FolderRules:
    group: Group
    department_ids: list[UUID]
    user_ids: list[UUID]
    documents: int


@dataclass(frozen=True)
class PrivateTotals:
    """All an admin learns about members' private folders."""

    folders: int
    documents: int
    size_bytes: int


class AccessAdminService:
    def __init__(
        self,
        access: AccessService,
        rules: AccessRepo,
        orgs: OrgRepo,
        groups: GroupRepo,
        documents: DocumentRepo,
        audit: AuditRepo,
    ) -> None:
        self._access, self._rules, self._orgs = access, rules, orgs
        self._groups, self._documents, self._audit = groups, documents, audit

    async def departments(self, actor: UUID, org_id: UUID) -> list[Department]:
        await self._access.org_role(actor, org_id, admin=True)
        return await self._rules.departments(org_id)

    async def create_department(self, actor: UUID, org_id: UUID, name: str) -> Department:
        await self._access.org_role(actor, org_id, admin=True)
        try:
            d = await self._rules.create_department(org_id, name)
        except DuplicateDepartment:
            raise AccessAdminError(409, "A department with this name exists already.") from None
        await self._audit.add(actor, "department.create", org_id, {"name": name})
        return d

    async def update_department(
        self,
        actor: UUID,
        org_id: UUID,
        department_id: UUID,
        *,
        name: str | None,
        member_ids: list[UUID] | None,
    ) -> Department:
        """member_ids replaces the whole list. People are removed before others are added, so a
        failure in between leaves too little access, never too much."""
        await self._access.org_role(actor, org_id, admin=True)
        before = await self._department(org_id, department_id)
        if name is not None and name != before.name:
            try:
                await self._rules.rename_department(org_id, department_id, name)
            except DuplicateDepartment:
                raise AccessAdminError(409, "A department with this name exists already.") from None
        if member_ids is not None:
            known = {m.user_id for m in await self._orgs.members(org_id)}
            if unknown := set(member_ids) - known:
                raise AccessAdminError(422, f"{len(unknown)} of these people are not members.")
            old, new = set(before.member_ids), set(member_ids)
            for u in old - new:
                await self._rules.set_department_member(org_id, department_id, u, False)
            for u in new - old:
                await self._rules.set_department_member(org_id, department_id, u, True)
        await self._audit.add(
            actor,
            "department.update",
            org_id,
            {
                "department": str(department_id),
                "name": name or before.name,
                "members": None if member_ids is None else [str(u) for u in member_ids],
            },
        )
        return await self._department(org_id, department_id)

    async def _department(self, org_id: UUID, department_id: UUID) -> Department:
        found = [d for d in await self._rules.departments(org_id) if d.id == department_id]
        if not found:
            raise NotFound
        return found[0]

    async def delete_department(self, actor: UUID, org_id: UUID, department_id: UUID) -> None:
        await self._access.org_role(actor, org_id, admin=True)
        name = (await self._department(org_id, department_id)).name
        await self._rules.delete_department(org_id, department_id)
        await self._audit.add(actor, "department.delete", org_id, {"name": name})

    async def folders(self, actor: UUID, org_id: UUID) -> tuple[list[FolderRules], PrivateTotals]:
        await self._access.org_role(actor, org_id, admin=True)
        groups = await self._groups.list_by_orgs([org_id])
        docs = [
            d
            for d in await self._documents.list_by_groups([g.id for g in groups])
            if d.status not in _GONE
        ]
        grants = await self._rules.grants(org_id)
        out: list[FolderRules] = []
        for g in groups:
            if g.visibility == Visibility.PRIVATE:
                continue
            mine = [x for x in grants if x.group_id == g.id]
            out.append(
                FolderRules(
                    g,
                    [x.department_id for x in mine if x.department_id],
                    [x.user_id for x in mine if x.user_id],
                    sum(d.group_id == g.id for d in docs),
                )
            )
        private = {g.id for g in groups if g.visibility == Visibility.PRIVATE}
        theirs = [d for d in docs if d.group_id in private]
        return out, PrivateTotals(len(private), len(theirs), sum(d.size_bytes for d in theirs))

    async def set_folder(
        self,
        actor: UUID,
        org_id: UUID,
        group_id: UUID,
        visibility: Visibility,
        department_ids: list[UUID],
        user_ids: list[UUID],
    ) -> FolderRules:
        """Replaces who may read a folder. Access is taken away before it is given: a failure in
        between leaves too little access, never too much."""
        await self._access.org_role(actor, org_id, admin=True)
        group = await self._groups.get(group_id)
        if group is None or group.owner_id != org_id or group.visibility == Visibility.PRIVATE:
            raise NotFound
        if visibility == Visibility.PRIVATE:
            raise AccessAdminError(422, "Only members have private folders.")
        members = {m.user_id for m in await self._orgs.members(org_id)}
        departments = {d.id for d in await self._rules.departments(org_id)}
        if set(user_ids) - members or set(department_ids) - departments:
            raise AccessAdminError(422, "Unknown department or person.")
        if visibility == Visibility.RESTRICTED:
            await self._groups.set_visibility(group_id, visibility)
        current = [g for g in await self._rules.grants(org_id) if g.group_id == group_id]
        for g in current:
            if g.department_id not in department_ids and g.user_id not in user_ids:
                await self._rules.remove_grant(org_id, g.id)
        have = {g.department_id or g.user_id for g in current}
        for d in dict.fromkeys(department_ids):
            if d not in have:
                await self._rules.add_grant(_grant(org_id, group_id, actor, department_id=d))
        for u in dict.fromkeys(user_ids):
            if u not in have:
                await self._rules.add_grant(_grant(org_id, group_id, actor, user_id=u))
        if visibility == Visibility.COMPANY:
            await self._groups.set_visibility(group_id, visibility)
        await self._audit.add(
            actor,
            "folder.access",
            org_id,
            {
                "folder": str(group_id),
                "visibility": visibility.value,
                "departments": [str(d) for d in department_ids],
                "people": [str(u) for u in user_ids],
            },
        )
        return next(f for f in (await self.folders(actor, org_id))[0] if f.group.id == group_id)

    async def check(
        self, actor: UUID, org_id: UUID, user_id: UUID
    ) -> tuple[Role, list[tuple[Group, Decision]]]:
        """What this person may read and why, from the same rules the chat uses. Private folders
        are left out, whoever they belong to."""
        await self._access.org_role(actor, org_id, admin=True)
        role = await self._orgs.role(org_id, user_id)
        if role is None:
            raise NotFound
        found = await self._access.explain(user_id, org_id)
        return role, [(g, d) for g, d in found if g.visibility != Visibility.PRIVATE]


def _grant(
    org_id: UUID,
    group_id: UUID,
    actor: UUID,
    *,
    department_id: UUID | None = None,
    user_id: UUID | None = None,
) -> FolderGrant:
    return FolderGrant(
        id=uuid4(),
        org_id=org_id,
        group_id=group_id,
        department_id=department_id,
        user_id=user_id,
        granted_by=actor,
    )
