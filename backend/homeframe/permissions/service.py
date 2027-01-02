"""Profiles at work: who is asking, which policies apply, and the refusals
written down (docs/PERMISSIONS.md).

Every path a person's tap takes through Homeframe names its caller the same
way (`panel:<id>`, `tv:<id>`, `user:<id>`, `guest`), so the check keys on that
string in one place: the service-call funnel (`ServiceCaller.gate`), the TV's
proxy, the screens' other HTTP routes (permissions/http.py) and the board a
screen is served (`board_for`). A caller that is none of these (a rule, Home
Assistant, the automation API) is the house's own configuration and has no
profile.
"""

from __future__ import annotations

import copy
import secrets
import threading
import time
from dataclasses import replace
from datetime import date, datetime
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.models.person import person_id_for
from homeframe.permissions.grants import (
    GRANTS_RECORD_ID,
    MAX_LIVE,
    Grant,
    GrantRefused,
    GrantsRecord,
    tidy,
    validate_new,
)
from homeframe.permissions.model import (
    OVERRIDE_CAPABILITIES,
    PERMISSIONS_RECORD_ID,
    PERMISSIONS_SCHEMA_VERSION,
    RESTRICTED,
    VOICE_PROFILES,
    Assignment,
    PermissionsConfig,
    account_key,
)
from homeframe.permissions.policy import (
    SENSITIVE_DOMAINS,
    Fact,
    Policy,
    Refusal,
    blocked,
    check_call,
    check_category,
    is_sensitive,
    may_play_next,
    music_level,
    opens_sensitive,
    policy_for,
    with_allows,
    with_denials,
    with_grants,
)
from homeframe.permissions.voice import VoicePolicy
from homeframe.storage.json_store import JsonCollection, RecordNotFound, StorageError
from homeframe.voice.action_words import WORDS, Said

log = get_logger(__name__)

#: The guest board on the trusted Wi-Fi, for anyone not signed in (#75).
VISITORS = "visitors"
#: A refusal repeated within this many seconds is counted, not written again.
AUDIT_QUIET_S = 30.0
#: The audit trail's action for a refusal (api/activity.py says it in words).
REFUSED = "permissions.refused"
#: An admin's preview: `as:<profile or screen>/user:<id>` (api/panel_ws).
PREVIEW_PREFIX = "as:"
#: The audit trail's actions for temporary grants (#126).
GRANTED = "permissions.grant"
REVOKED = "permissions.grant_revoke"
EXPIRED = "permissions.grant_expired"
#: The audit trail's action for one person's override set or cleared (#150).
OVERRIDE = "permissions.override"
#: The audit trail's action for a guarded control used from a screen (#150):
#: a lock, the alarm, a garage door, a gate or a door, or anything the board
#: asks a PIN for. `outcome` "refused" is a wrong PIN.
GUARDED = "control.guarded"
#: Expired grants are looked for (and written down) at most this often.
EXPIRY_SWEEP_S = 30.0


class Conflict(Exception):
    """The record was saved by somebody else since it was read."""


class Permissions:
    def __init__(self, ctx: Any, collection: JsonCollection) -> None:
        self._ctx = ctx
        self._col = collection
        self._lock = threading.Lock()
        self._cached: PermissionsConfig | None = None
        self._quiet: dict[tuple[str, str, str], float] = {}
        self._grants: GrantsRecord | None = None
        self._swept = 0.0
        #: TVs whose grant ran out since anyone asked (permissions/expiry.py).
        self._ended_tvs: set[str] = set()
        #: Signs a sensitive grant's confirmation (grants.py `confirm_token`).
        self._confirm_secret = secrets.token_bytes(32)
        from homeframe.permissions.scenes import SceneGuard

        #: The approved scenes and scripts, each checked against Home Assistant (#65).
        self.scenes = SceneGuard(ctx)
        from homeframe.permissions.sentences import SentenceGuard

        #: Sentence automations a Kid or Guest tablet's voice would still run (#109).
        self.sentences = SentenceGuard(ctx)

    @property
    def ctx(self) -> Any:
        return self._ctx

    # --- the record --------------------------------------------------------

    def get(self) -> PermissionsConfig:
        cached = self._cached
        if cached is not None:
            return cached
        try:
            raw = self._col.get(PERMISSIONS_RECORD_ID)
        except (RecordNotFound, StorageError):
            # No record: every screen and person Adult, as before profiles.
            raw = None
        if raw is None:
            config = PermissionsConfig()
        else:
            try:
                config = PermissionsConfig.model_validate(raw)
            except ValueError:
                log.exception("permissions_record_invalid")
                config = _salvaged(raw)
        self._cached = config
        return config

    def save(self, config: PermissionsConfig, *, revision: int | None = None) -> PermissionsConfig:
        with self._lock:
            current = self.get()
            if revision is not None and revision != current.revision:
                raise Conflict()
            config = config.model_copy(update={
                "id": PERMISSIONS_RECORD_ID,
                "schema_version": PERMISSIONS_SCHEMA_VERSION,
                "revision": current.revision + 1,
            })
            # Validated again as a whole: model_copy does not run validators.
            config = PermissionsConfig.model_validate(config.model_dump(mode="json"))
            self._col.put(PERMISSIONS_RECORD_ID, config.model_dump(mode="json"))
            self._cached = config
        log.info("permissions_saved", screens=len(config.screens), people=len(config.people))
        return config

    # --- temporary grants (#126) ---------------------------------------------

    def grants_record(self) -> GrantsRecord:
        cached = self._grants
        if cached is not None:
            return cached
        try:
            raw = self._col.get(GRANTS_RECORD_ID)
        except (RecordNotFound, StorageError):
            raw = None
        record = GrantsRecord()
        if raw is not None:
            try:
                record = GrantsRecord.model_validate(raw)
            except ValueError:
                # A record edited by hand that no longer reads grants nothing:
                # a grant only ever opens things up.
                log.exception("permission_grants_invalid")
        self._grants = record
        return record

    def _put_grants(self, grants: list[Grant]) -> GrantsRecord:
        current = self.grants_record()
        record = GrantsRecord(grants=tidy(grants, _now()), revision=current.revision + 1)
        self._col.put(GRANTS_RECORD_ID, record.model_dump(mode="json"))
        self._grants = record
        return record

    def grants(self) -> list[Grant]:
        """Every grant kept: the live ones first, then the recently ended."""
        self.note_expired(force=True)
        return list(self.grants_record().grants)

    def live_grants(self, to: str, now: datetime | None = None) -> list[Grant]:
        """The grants that hold for `to` (`person:<id>` or a screen key) right now."""
        now = now or _now()
        return [g for g in self.grants_record().grants if g.to == to and g.live(now)]

    def grant(self, grant: Grant, *, actor: str, confirm: str | None = None,
              request: Any = None) -> Grant:
        """Keep a new grant (grants.py `validate_new`), written down. Raises
        GrantRefused in the admin's words."""
        now = _now()
        grant = validate_new(
            grant, now=now, profile=self._profile_of(grant.to),
            is_sensitive=lambda entity: is_sensitive(entity, self.facts(entity)),
            confirm=confirm, secret=self._confirm_secret)
        with self._lock:
            current = list(self.grants_record().grants)
            if sum(1 for g in current if g.live(now)) >= MAX_LIVE:
                raise GrantRefused(Said("grantRefused.tooMany"))
            grant = grant.model_copy(update={"created_at": now, "created_by": actor,
                                             "revoked_at": None, "revoked_by": None,
                                             "expiry_noted": False})
            self._put_grants([*current, grant])
        self._audit(GRANTED, actor, grant, request=request)
        log.info("permission_granted", to=grant.to, capability=grant.capability,
                 sensitive=grant.sensitive, until=grant.until.isoformat())
        return grant

    def revoke(self, grant_id: str, *, actor: str, request: Any = None) -> Grant | None:
        """End a grant now; None when there is no such live grant."""
        now = _now()
        with self._lock:
            current = list(self.grants_record().grants)
            found = next((g for g in current if g.id == grant_id and g.live(now)), None)
            if found is None:
                return None
            ended = found.model_copy(update={"revoked_at": now, "revoked_by": actor,
                                             "expiry_noted": True})
            self._put_grants([ended if g.id == grant_id else g for g in current])
        self._audit(REVOKED, actor, ended, request=request)
        return ended

    def note_expired(self, *, force: bool = False) -> None:
        """Write each grant that ran out to the audit trail, once. Expiry
        itself needs nothing: a grant past its time is not read by the check."""
        clock = time.monotonic()
        if not force and clock - self._swept < EXPIRY_SWEEP_S:
            return
        self._swept = clock
        now = _now()
        record = self.grants_record()
        due = [g for g in record.grants
               if g.revoked_at is None and not g.live(now) and not g.expiry_noted]
        if not due:
            return
        with self._lock:
            ids = {g.id for g in due}
            self._put_grants([g.model_copy(update={"expiry_noted": True}) if g.id in ids else g
                              for g in self.grants_record().grants])
        for grant in due:
            self._audit(EXPIRED, "homeframe", grant)
        # A TV still draws what it was given until it is told (#150).
        tvs = {grant.to.removeprefix("tv:") for grant in due if grant.to.startswith("tv:")}
        if tvs:
            with self._lock:
                self._ended_tvs |= tvs

    def take_ended_tvs(self) -> list[str]:
        """The TVs whose grant ran out since this was last asked, once each."""
        with self._lock:
            ended, self._ended_tvs = sorted(self._ended_tvs), set()
        return ended

    def confirm_token(self, grant: Grant) -> str:
        from homeframe.permissions.grants import confirm_token

        return confirm_token(grant, self._confirm_secret)

    def _profile_of(self, to: str) -> str:
        if to.startswith("person:"):
            return self.person_assignment(to.removeprefix("person:")).profile
        return self.screen_assignment(to).profile

    def _audit(self, action: str, actor: str, grant: Grant, *, request: Any = None) -> None:
        audit = getattr(self._ctx, "audit", None)
        if audit is None:
            return
        audit.record(
            actor=actor, action=action, target=grant.to,
            detail={"grant": grant.id, "to": grant.to, "capability": grant.capability,
                    "entities": grant.entities, "rooms": grant.rooms,
                    "until": grant.until.isoformat(), "sensitive": grant.sensitive,
                    "note": grant.note},
            request=request,
        )

    def grant_sentence(self, entry: dict[str, Any]) -> str:
        """A grant's audit entry in the admin's words (Activity)."""
        detail = entry.get("detail") or {}
        to = str(detail.get("to") or entry.get("target") or "")
        who = self._grantee(to)
        what = self._grant_words(detail)
        until = str(detail.get("until") or "")
        try:
            when = datetime.fromisoformat(until).astimezone().strftime("%b %-d, %-I:%M %p")
        except ValueError:
            when = until
        action = entry.get("action")
        actor = str(entry.get("actor") or "")
        by = self.who(actor if ":" in actor else f"user:{actor}")
        if action == GRANTED:
            return f"{by} let {who} {what} until {when}."
        if action == REVOKED:
            return f"{by} ended {who}’s permission to {what}."
        return f"{who}’s permission to {what} ran out at {when}."

    def override_sentence(self, entry: dict[str, Any]) -> str:
        """An override's audit entry in the admin's words (Activity, #150)."""
        detail = entry.get("detail") or {}
        who = self._grantee(f"person:{detail.get('person') or ''}")
        what = self._grant_words({"capability": detail.get("capability")})
        actor = str(entry.get("actor") or "")
        by = self.who(actor if ":" in actor else f"user:{actor}")
        effect = detail.get("effect")
        if effect == "allow":
            return f"{by} set an override: {who} may always {what}."
        if effect == "deny":
            return f"{by} set an override: {who} may never {what}."
        return f"{by} cleared an override: {who} goes by their profile to {what}."

    def _grantee(self, to: str) -> str:
        if to.startswith("person:"):
            ident = to.removeprefix("person:")
            people = getattr(self._ctx, "people", None)
            try:
                record = people.get(ident) if people is not None else None
            except Exception:  # noqa: BLE001 - a name is never worth a failed page
                record = None
            name = getattr(record, "display_name", None) if record is not None else None
            if not name:
                # Not in Homeframe's people yet: the account they sign in with.
                users = getattr(self._ctx, "users", None)
                for user_id in (users.list_ids() if users is not None else []):
                    account = users.get(user_id)
                    entity = getattr(account, "person_entity_id", None)
                    if entity and person_id_for(entity) == ident:
                        name = account.name
                        break
            return name or ident
        return self.who(to if to != VISITORS else "guest")

    def grant_words(self, detail: dict[str, Any]) -> str:
        """What a grant lets one do, in words ("use the TV and music")."""
        return self._grant_words(detail)

    def _grant_words(self, detail: dict[str, Any]) -> str:
        # A `Said` (voice/action_words.py): English here, and a grant by voice
        # says it in the request's language.

        capability = str(detail.get("capability") or "")
        if capability == "things":
            names = []
            for entity in detail.get("entities") or []:
                fact = self.facts(str(entity))
                names.append(fact.name if fact is not None and fact.name else str(entity))
            return Said("grantWords.things", names=", ".join(names)) if names else Said(
                "grantWords.someThings")
        if f"grantWords.{capability}" in WORDS["en"] and capability not in (
                "things", "switch", "someThings"):
            return Said(f"grantWords.{capability}")
        return Said("grantWords.switch", capability=capability)

    def shadow(self, config: PermissionsConfig) -> Permissions:
        """This service reading `config` instead of the stored record, for the
        matrix's preview of an unsaved change (#126). It writes nothing: no
        expiry sweep, no audit, no save."""
        other = copy.copy(self)
        other._cached = PermissionsConfig.model_validate(config.model_dump(mode="json"))
        other._lock = threading.Lock()
        other._swept = float("inf")
        other._ended_tvs = set()
        other._ctx = _NoAudit(self._ctx)
        return other

    def matrix(self, people: list[dict[str, Any]], screens: list[dict[str, Any]]) -> list[dict]:
        """Who can do what (#126, permissions/matrix.py): a row per person and
        per screen, each cell the check's own answer now."""
        from homeframe.permissions.matrix import cells

        rows: list[dict[str, Any]] = []
        for person in people:
            pid = str(person["id"])
            admin = bool(person.get("admin"))
            assignment = self.person_assignment(pid, admin=admin)
            policies = self.person_policies(pid, admin=admin)
            rows.append({
                "key": f"person:{pid}", "kind": "person", "name": person.get("name") or pid,
                "profile": assignment.profile, "rooms": list(assignment.rooms),
                "ended": any(p.ended for p in policies),
                # This person's overrides (#150), as stored.
                "overrides": self.get().overrides_of(pid),
                "cells": cells(policies, admin=admin, facts=self.facts,
                               grants=self.live_grants(f"person:{pid}"),
                               overrides=self.get().overrides_of(pid)),
            })
        for screen in screens:
            key = str(screen["key"])
            assignment = self.screen_assignment(key)
            policies = self.screen_policies(key)
            row_cells = cells(policies, admin=False, facts=self.facts,
                              grants=self.live_grants(key))
            if key.startswith("tv:"):
                # A TV only ever secures (#331, `tv_opens`): lock, close, arm.
                for column in ("locks", "alarm"):
                    if row_cells[column]["level"] == "all":
                        row_cells[column]["level"] = "secure"
            rows.append({
                "key": key, "kind": screen.get("kind") or key.partition(":")[0],
                "name": screen.get("name") or key, "profile": assignment.profile,
                "room": screen.get("room"), "unknown_voice": assignment.unknown_voice,
                "ended": any(p.ended for p in policies),
                "cells": row_cells,
            })
        return rows

    # --- a door from a shared screen ----------------------------------

    def wall_pin_needed(self, caller: str, domain: str, service: str,
                        refs: set[str]) -> bool:
        """Whether a screen's call needs an adult's PIN whatever its board says:
        it opens a lock, a door, a gate, a garage door, the alarm or a car's
        remote start (`opens_sensitive`), from a screen in a room.

        A shared wall knows nobody, so a door it opened was opened by anyone in
        the hall: two taps were all it took. Locking, closing and
        arming stay one tap. A person's own app (#90) is signed in as them and
        is not asked; a kid's or a guest's screen never gets this far (the
        profile refuses it first)."""
        kind, _, ident = (caller or "").partition(":")
        if kind != "panel" or not ident:
            return False
        if not opens_sensitive(domain, service, refs, self.facts):
            return False
        from homeframe.panels.personal import owner

        panels = getattr(self._ctx, "panels", None)
        panel = panels.get(ident) if panels is not None else None
        return owner(self._ctx, panel) is None

    # --- what the check knows about the house --------------------------------

    def facts(self, entity_id: str) -> Fact | None:
        """An entity's domain, room, device class and name: the registry's, with
        the live state's attributes where the registry has nothing."""
        info = None
        registry = getattr(self._ctx, "registry", None)
        if registry is not None:
            info = registry.snapshot.entities.get(entity_id)
        state = None
        states = getattr(self._ctx, "states", None)
        if states is not None:
            state = states.get(entity_id)
        if info is None and state is None:
            return None
        attributes = (state or {}).get("attributes") or {}
        return Fact(
            domain=info.domain if info is not None else entity_id.partition(".")[0],
            area_id=info.area_id if info is not None else None,
            device_class=(info.device_class if info is not None and info.device_class
                          else attributes.get("device_class")),
            name=(info.name if info is not None and info.name
                  else str(attributes.get("friendly_name") or "")),
        )

    def screen_room(self, key: str) -> str | None:
        kind, _, ident = key.partition(":")
        if kind == "panel":
            panel = self._ctx.panels.get(ident)
            return panel.room_id if panel is not None else None
        if kind == "tv":
            try:
                from homeframe.tv import tvs

                return tvs.get(ident).get("room")
            except Exception:  # noqa: BLE001 - an unknown TV has no room
                return None
        return None

    # --- who is asking -------------------------------------------------------

    def _policy(self, assignment: Assignment, here: str | None, *,
                grants_of: str | None = None) -> Policy | None:
        """One profile made concrete: the assignment's profile and options,
        a person's own rooms (#126), and the live grants of `grants_of`
        (`person:<id>` or a screen key, #126)."""
        config = self.get()
        ended = assignment.expires is not None and assignment.expires < _today()
        options = config.options.get(assignment.profile)
        policy = policy_for(
            assignment.profile,
            options,
            here=here,
            ended=ended,
            simple_locks=config.simple_locks,
            music=assignment.music,
            play_next=assignment.play_next,
            scenes=self.scenes.allowed(options.scenes) if options is not None else (),
            own_rooms=assignment.rooms,
        )
        # One person's overrides (#150): the allows first, then the grants,
        # then the denials, so a deny wins over both. People only.
        overrides = (config.overrides_of(grants_of.removeprefix("person:"))
                     if grants_of and grants_of.startswith("person:") else {})
        if overrides:
            policy = with_allows(policy, overrides)
        if policy is not None and grants_of:
            self.note_expired()
            live = self.live_grants(grants_of)
            if not grants_of.startswith(("person:", "panel:")):
                # The hard rule, asked again at the check: a TV and the
                # visitors are never given a lock, whatever is stored (#150).
                live = [grant for grant in live if not grant.sensitive]
            if live:
                policy = with_grants(policy, live)
        if overrides:
            policy = with_denials(policy, assignment.profile, overrides, ended=ended)
        if policy is not None and policy.never:
            # ... held inside the scenes and scripts they run, too (#150).
            policy = replace(policy, inside=self.scenes.inside)
        return policy

    def follow_kid(self, person_id: str, kid: bool, *, admin: bool = False) -> str:
        """A person ticked as a kid under People gets the Kid profile, and one
        unticked goes back to Adult (#331): the two say the same thing. A
        profile somebody chose on purpose (Guest, Simple, Admin) stands, and so
        does an admin account's. Their profile after, which the page says."""
        config = self.get()
        stored = config.people.get(person_id)
        current = stored.profile if stored is not None else ("admin" if admin else "adult")
        if admin or (kid and current != "adult") or (not kid and current != "kid"):
            return current
        now = (stored or Assignment()).model_copy(
            update={"profile": "kid" if kid else "adult", "expires": None})
        people = {**config.people, person_id: now}
        self.save(config.model_copy(update={"people": people}), revision=config.revision)
        return now.profile

    def settle_kids(self) -> list[str]:
        """Anyone ticked Kid who still has the Adult profile gets the Kid one,
        as ticking does since 0.3.9 (`follow_kid`). A child ticked before
        that, or added under Chores, was left Adult. Run at start: the tick
        and the profile agree everywhere else, so this only mends old records.
        An admin account's person, and any other profile, stand. The ids moved."""
        ctx = self._ctx
        people = getattr(ctx, "people", None)
        users = getattr(ctx, "users", None)
        if people is None:
            return []
        admins: set[str] = set()
        for user_id in (users.list_ids() if users is not None else []):
            account = users.get(user_id)
            if (account is not None and account.role == "admin"
                    and account.person_entity_id):
                admins.add(person_id_for(account.person_entity_id))
        moved: list[str] = []
        for person in people.list():
            if not person.kid or person.id in admins:
                continue
            if self.person_assignment(person.id).profile != "adult":
                continue
            if self.follow_kid(person.id, True) == "kid":
                moved.append(person.id)
        if moved:
            audit = getattr(ctx, "audit", None)
            if audit is not None:
                audit.record(actor="homeframe", action="permissions.update",
                             target="people",
                             detail={"people": {pid: {"profile": "kid"} for pid in moved},
                                     "via": "kid"})
        return moved

    # --- accounts linked to nobody -----------------------------------------

    @staticmethod
    def account_person(account: Any) -> str:
        """The person key an account's profile is under: its person's, or its
        own (`account_<id>`) when it is linked to nobody."""
        if account.person_entity_id:
            return person_id_for(account.person_entity_id)
        return account_key(account.id)

    @staticmethod
    def _account_default(account: Any) -> str:
        """What an account linked to nobody has always been allowed: Admin for
        an admin account; Kid when the identity provider says it is a kid's
        (#140); Adult otherwise."""
        if account.role == "admin":
            return "admin"
        return "kid" if account.oidc_profile == "kid" else "adult"

    def set_account_profile(self, account: Any, profile: str | None) -> str:
        """A new account's profile, said on the record. Linked to nobody: the
        one chosen (else what it would have had). Linked to a person: the one
        chosen only if that person has none stored yet, so making a sign-in
        never changes what somebody already may do. The profile it has after."""
        config = self.get()
        if account.person_entity_id:
            person = person_id_for(account.person_entity_id)
            if profile is None or person in config.people:
                return self.person_assignment(person, admin=account.role == "admin").profile
            key = person
        else:
            key = account_key(account.id)
            profile = profile or self._account_default(account)
        people = {**config.people, key: Assignment(profile=profile)}
        self.save(config.model_copy(update={"people": people}), revision=config.revision)
        return profile

    def relink_account(self, before: Any, after: Any) -> None:
        """An account linked to a person, or unlinked, keeps what it may do:
        linked, its own profile goes to the person when the person has none;
        unlinked, it keeps its person's profile as its own."""
        if before.person_entity_id == after.person_entity_id:
            return
        config = self.get()
        people = dict(config.people)
        own = account_key(after.id)
        if after.person_entity_id:
            mine = people.pop(own, None)
            person = person_id_for(after.person_entity_id)
            if mine is not None and person not in people and not mine.is_default:
                people[person] = mine
        else:
            was = (self.person_assignment(person_id_for(before.person_entity_id),
                                          admin=after.role == "admin")
                   if before.person_entity_id
                   else Assignment(profile=self._account_default(after)))
            people[own] = was
        if people != config.people:
            self.save(config.model_copy(update={"people": people}), revision=config.revision)

    def forget_account(self, user_id: str) -> None:
        """A deleted account's own profile goes with it."""
        config = self.get()
        key = account_key(user_id)
        if key in config.people or key in config.overrides:
            people = {k: v for k, v in config.people.items() if k != key}
            overrides = {k: v for k, v in config.overrides.items() if k != key}
            self.save(config.model_copy(update={"people": people, "overrides": overrides}),
                      revision=config.revision)

    def settle_accounts(self) -> list[str]:
        """Every account linked to nobody gets its profile on the record, run at
        start. Before 0.4.1 such an account had none: it was Adult (Admin for an
        admin account, Kid by the identity provider's word), and that is what
        it is given, so nobody can do less or more than the day before. Now it
        is listed under Permissions, where it can be changed. The ones written."""
        users = getattr(self._ctx, "users", None)
        if users is None:
            return []
        config = self.get()
        people = dict(config.people)
        written: list[str] = []
        for user_id in users.list_ids():
            account = users.get(user_id)
            if account is None or account.person_entity_id:
                continue
            key = account_key(account.id)
            if key in people:
                continue
            people[key] = Assignment(profile=self._account_default(account))
            written.append(key)
        if written:
            self.save(config.model_copy(update={"people": people}), revision=config.revision)
            audit = getattr(self._ctx, "audit", None)
            if audit is not None:
                audit.record(actor="homeframe", action="permissions.update", target="people",
                             detail={"people": {key: {"profile": people[key].profile}
                                                for key in written},
                                     "via": "accounts"})
        return written

    def screen_assignment(self, key: str) -> Assignment:
        return self.get().screens.get(key) or Assignment()

    def person_assignment(self, person_id: str | None, *, admin: bool = False) -> Assignment:
        if person_id:
            stored = self.get().people.get(person_id)
            if stored is not None:
                return stored
        return Assignment(profile="admin" if admin else "adult")

    def visitors_guarded(self) -> dict[str, Any]:
        """The locks, alarm panels, garage doors, gates and doors on the guest
        board (and the boards its rules lead to), for the admin's warning
        (#331): `things` by id and name, and `can_open`, whether the visitors'
        profile would let them use those (Adult, Admin, or Simple with locks)."""
        from homeframe.models.dashboard import collect_entity_ids
        from homeframe.rules.presence import guest_reach

        access = getattr(self._ctx, "access", None)
        dashboards = getattr(self._ctx, "dashboards", None)
        things: list[dict[str, str]] = []
        if access is not None and dashboards is not None:
            seen: set[str] = set()
            for board_id in sorted(guest_reach(access, dashboards)):
                board = dashboards.get_published(board_id)
                if board is None:
                    continue
                for entity_id in sorted(collect_entity_ids(board)):
                    if entity_id in seen or "." not in entity_id:
                        continue
                    seen.add(entity_id)
                    fact = self.facts(entity_id)
                    if entity_id.partition(".")[0] in ("scene", "script", "automation"):
                        continue
                    if is_sensitive(entity_id, fact):
                        things.append({"id": entity_id,
                                       "name": fact.name if fact is not None and fact.name
                                       else entity_id})
        policies = self.screen_policies(VISITORS)
        can_open = not policies or all(policy.sensitive for policy in policies)
        return {"things": things[:50], "can_open": bool(things) and can_open,
                "profile": self.screen_assignment(VISITORS).profile}

    def screen_policies(self, key: str) -> list[Policy]:
        assignment = self.screen_assignment(key)
        policy = self._policy(assignment, self.screen_room(key), grants_of=key)
        if (policy is not None and key == VISITORS and assignment.profile == "guest"
                and policy.rooms is not None and not policy.rooms):
            # A Guest's rooms are the screen's own, and the visitors have no
            # room: their reach is the guest board itself (the connection is
            # scoped to its things, api/panel_ws). Unless Guest was given
            # rooms, that board's lights and the like work for them; the hard
            # rule (no locks, alarm, garage or doors), the settings and the
            # cameras hold as for any Guest (#331).
            config = self.get().options.get("guest")
            if config is None or config.rooms is None:
                policy = replace(policy, rooms=None)
        return [policy] if policy is not None else []

    def person_policies(self, person_id: str | None, *, admin: bool = False,
                        here: str | None = None) -> list[Policy]:
        """A person's policy (#126): their profile, their own rooms and their
        live grants. `here` is the room of the shared screen Homeframe knows
        them at (their voice); None on their own phone."""
        assignment = self.person_assignment(person_id, admin=admin)
        policy = self._policy(assignment, here,
                              grants_of=f"person:{person_id}" if person_id else None)
        if policy is not None and here and policy.rooms is not None:
            # At a shared screen a person also has the room it is in, as a
            # guest does: their own rooms are in addition to it (#126).
            policy = replace(policy, rooms=policy.rooms | {here})
        return [policy] if policy is not None else []

    def user_policies(self, user_id: str) -> list[Policy]:
        account = self._ctx.users.get(user_id)
        if account is None:
            return []
        # Linked to nobody: the account's own profile (`account_<id>`).
        person = self.account_person(account)
        if account.role != "admin" and account.oidc_profile == "kid":
            # The identity provider's groups say this account is a kid's
            # (#140, auth/oidc.py). It is held to the Kid profile unless the
            # house already gave its person a restricted one, which stands.
            stored = self.person_assignment(person)
            if stored.profile not in ("kid", "guest", "simple"):
                policy = self._policy(
                    Assignment(profile="kid", rooms=stored.rooms), None,
                    grants_of=f"person:{person}" if person else None,
                )
                return [policy] if policy is not None else []
        return self.person_policies(person, admin=account.role == "admin")

    def phone_policies(self, entity_id: str) -> list[Policy]:
        """What holds for what is sent to a person's own phone (`person.*`):
        their accounts' policies, else their own with no account (a child
        known only by their person). [] for nobody restricted."""
        if not self.get().restricts_anything:
            return []
        accounts = [
            user_id for user_id in self._ctx.users.list_ids()
            if getattr(self._ctx.users.get(user_id), "person_entity_id", None) == entity_id
        ]
        if not accounts:
            return self.person_policies(person_id_for(entity_id))
        return [policy for user_id in accounts for policy in self.user_policies(user_id)]

    def phone_rights(self, entity_id: str) -> tuple[bool, bool]:
        """(may see the cameras, may answer the door) on their own phone; a
        profile that cannot be read may do neither."""
        try:
            policies = self.phone_policies(entity_id)
        except Exception:  # noqa: BLE001 - an unreadable profile is told the words
            log.exception("permissions_phone_unread")
            return False, False
        return (check_category(policies, "cameras", now=_now()) is None,
                not any(policy.ended for policy in policies))

    def preview_policies(self, value: str) -> list[Policy]:
        """An admin's Preview as: a profile (`kid`) or a screen (`panel:kitchen`)."""
        if value in RESTRICTED:
            policy = self._policy(Assignment(profile=value), None)
            return [policy] if policy is not None else []
        if value.startswith(("panel:", "tv:")) or value == VISITORS:
            return self.screen_policies(value)
        return []

    def policies_for(self, caller: str) -> list[Policy]:
        """The policies that apply to a caller; [] for one with no profile."""
        caller = caller or ""
        if caller.startswith(PREVIEW_PREFIX):
            return self.preview_policies(caller[len(PREVIEW_PREFIX):].split("/", 1)[0])
        config = self.get()
        if not config.restricts_anything:
            return []
        kind, _, ident = caller.partition(":")
        if kind == "panel" and ident:
            # Someone's own app (#90, panels/personal.py) is theirs: their
            # profile applies (a Kid's phone is a Kid's), and the screen's
            # own, if it was given one, as well.
            from homeframe.panels.personal import owner

            account = owner(self._ctx, self._ctx.panels.get(ident))
            if account is not None:
                return self.user_policies(account.id) + self.screen_policies(caller)
        if kind in ("panel", "tv") and ident:
            return self.screen_policies(caller)
        if kind == "user" and ident:
            return self.user_policies(ident)
        if caller == "guest":
            return self.screen_policies(VISITORS)
        return []

    # --- the checks ----------------------------------------------------------

    def gate(
        self, caller: str, domain: str, service: str, refs: set[str], other_targets: bool
    ) -> Refusal | None:
        """`ServiceCaller`'s check: None to go ahead, else why not (written down)."""
        if (caller or "").startswith("tv:"):
            # A TV only ever secures (#331): it may lock, close and arm, and
            # never unlock, open or disarm, whatever its profile. The app has
            # never offered more; this holds it on the server too.
            refusal = tv_opens(domain, service, refs, other_targets, facts=self.facts,
                               profile=self.screen_assignment(caller).profile)
            if refusal is not None:
                self._write_down(caller, refusal, f"{domain}.{service}", sorted(refs))
                return refusal
        policies = self.policies_for(caller)
        if not policies:
            return None
        refusal = check_call(
            policies, domain, service, refs, facts=self.facts, now=_now(),
            other_targets=other_targets,
        )
        if refusal is not None and refusal.via:
            # A scene or script refused for what is inside it (#150): which.
            refusal = replace(refusal, said=self.inside_words(refusal))
            self._write_down(caller, refusal, f"{domain}.{service}", [refusal.via],
                             extra={"touches": refusal.touches, "via": refusal.via})
            return refusal
        if refusal is not None:
            self._write_down(caller, refusal, f"{domain}.{service}", sorted(refs))
        return refusal

    def inside_words(self, refusal: Refusal) -> str:
        """Why a scene or script was refused for what is inside it (#150), in
        words: "Movie Night turns on Living Room TV, which you may never use"."""
        via = self._name_of(refusal.via or "")
        if refusal.touches is None:
            return f"{via} can’t be checked for what you may never use, so it can’t run for you"
        return f"{via} uses {self._name_of(refusal.touches)}, which you may never use"

    def _name_of(self, entity_id: str) -> str:
        fact = self.facts(entity_id) if entity_id else None
        return fact.name if fact is not None and fact.name else entity_id

    def check_route(self, caller: str, categories: list[str], path: str) -> Refusal | None:
        """The screens' other routes (permissions/http.py)."""
        policies = self.policies_for(caller)
        if not policies:
            return None
        for category in categories:
            refusal = check_category(policies, category, now=_now())
            if refusal is not None:
                self._write_down(caller, refusal, category, [path])
                return refusal
        return None

    def sees_cameras(self, caller: str | None) -> bool:
        """Whether this caller may see the cameras: the same question as the
        `cameras` routes (permissions/http.py), asked without writing a refusal
        down, for what a screen is only told (a camera's name, a snapshot).
        A Guest screen may not; one whose profile cannot be read does not."""
        try:
            policies = self.policies_for(caller or "")
        except Exception:  # noqa: BLE001 - an unreadable profile shows no camera
            log.exception("permissions_cameras_unread")
            return False
        return not policies or check_category(policies, "cameras", now=_now()) is None

    def screen_sees_cameras(self, key: str) -> bool:
        """`sees_cameras` for a directive key (core/directives.py): a wall's
        panel id, or a signed-in phone's `viewer:<user id>`."""
        from homeframe.rules.presence import VIEWER_KEY_PREFIX

        if key.startswith(VIEWER_KEY_PREFIX):
            return self.sees_cameras(f"user:{key[len(VIEWER_KEY_PREFIX):]}")
        return self.sees_cameras(f"panel:{key}")

    def music_access(self, caller: str | None) -> dict[str, Any]:
        """What this caller may do with the music (#67): `level` full, queue
        or none; `play_next` (queue only); the house's guest `limit`; and
        `who`, the short name a "Guest added" badge shows."""
        policies = self.policies_for(caller) if caller else []
        return {
            "level": music_level(policies),
            "play_next": may_play_next(policies),
            "limit": self.get().guest_queue_limit,
            "who": self.short_name(caller or ""),
        }

    def refuse_music(self, caller: str, why: str, what: str) -> Refusal:
        """A music command a "queue only" caller may not send (#67), written
        down like every other refusal."""
        policies = self.policies_for(caller)
        profile = policies[0].profile if policies else "adult"
        refusal = Refusal(profile=profile, reason="guest_music", why=why)
        self._write_down(caller, refusal, "music", [what])
        return refusal

    # --- who used a guarded control (#150) -----------------------------------

    def note_guarded(self, caller: str, domain: str, service: str, refs: set[str], *,
                     pin_checked: bool, pin_user: str | None, ok: bool) -> None:
        """`ServiceCaller`'s witness: write down a guarded control used from a
        screen, with who it was as far as Homeframe knows.

        Guarded is a call the board asked a PIN for, or one on a lock, the
        alarm, a garage door, a gate or a door. Who is one of three things,
        and never a guess from who is home or in the room:

        - `pin`: a PIN was typed and was right; `account` is whose PIN it is.
          That is the PIN's owner, which is all a PIN can say.
        - `account`: the screen is somebody's own app (#90); `account` is them.
        - `nobody`: a shared screen and no PIN. "Someone at <screen>".

        The PIN itself is never passed here, kept or written.
        """
        kind, _, ident = (caller or "").partition(":")
        if kind != "panel" or not ident:
            return
        if not pin_checked and not (
            domain in SENSITIVE_DOMAINS or "garage" in f"{domain}.{service}"
            or any(is_sensitive(ref, self.facts(ref)) for ref in refs)
        ):
            return
        from homeframe.chores.household import HOUSEHOLD_PIN

        by, account = "nobody", None
        if pin_checked and ok and pin_user == HOUSEHOLD_PIN:
            # The household PIN from before each adult had their own (#239):
            # a shared PIN names nobody.
            by = "household_pin"
        elif pin_checked and ok and pin_user:
            by, account = "pin", pin_user
        else:
            from homeframe.panels.personal import owner

            mine = owner(self._ctx, self._ctx.panels.get(ident))
            if mine is not None:
                by, account = "account", mine.id
        targets = sorted(refs)[:8]
        what = f"{domain}.{service}"
        key = (caller, f"guarded:{what}:{by}:{account}:{ok}", ",".join(targets))
        now = time.monotonic()
        with self._lock:
            last = self._quiet.get(key)
            # The same tap again within a few seconds is one line, not ten.
            if last is not None and now - last < GUARDED_QUIET_S:
                return
            self._quiet[key] = now
        audit = getattr(self._ctx, "audit", None)
        if audit is None:
            return
        audit.record(
            actor=caller, action=GUARDED, target=targets[0] if targets else what,
            detail={"what": what, "targets": targets, "by": by, "account": account,
                    "screen": ident, "asked": pin_checked},
            outcome="ok" if ok else "refused",
        )

    def guarded_sentence(self, entry: dict[str, Any]) -> str:
        """A guarded control's audit entry in the admin's words (Activity)."""
        detail = entry.get("detail") or {}
        target = str(entry.get("target") or "")
        fact = self.facts(target) if "." in target else None
        thing = f"“{(fact.name if fact is not None and fact.name else target)}”"
        more = len(detail.get("targets") or []) - 1
        if more > 0:
            thing += f" and {more} more"
        panel = self._ctx.panels.get(str(detail.get("screen") or ""))
        screen = f"the screen “{panel.name}”" if panel is not None else "a screen since removed"
        account = self._ctx.users.get(str(detail.get("account") or "")) \
            if detail.get("account") else None
        name = account.name if account is not None else "an account since removed"
        verb = _GUARDED_VERBS.get(str(detail.get("what") or "").partition(".")[2], "used")
        if entry.get("outcome") == "refused":
            return f"Someone at {screen} typed a wrong PIN for {thing}."
        by = detail.get("by")
        if by == "pin":
            return f"Someone at {screen} {verb} {thing} with {name}’s PIN."
        if by == "household_pin":
            return (f"Someone at {screen} {verb} {thing} with the household PIN. "
                    "Set each adult's own PIN to know who.")
        if by == "account":
            return f"{name} {verb} {thing} from their own app, “{panel.name if panel else '?'}”."
        return f"Someone at {screen} {verb} {thing}. No PIN was asked for, so there is no name."

    def short_name(self, caller: str) -> str:
        """A caller in a few words, for a queue badge: the screen's name, the
        TV's, the person's, or "A guest"."""
        kind, _, ident = (caller or "").partition(":")
        try:
            if kind == "panel":
                panel = self._ctx.panels.get(ident)
                if panel is not None:
                    return panel.name
            elif kind == "tv":
                from homeframe.tv import tvs

                return str(tvs.get(ident).get("name") or ident)
            elif kind == "user":
                account = self._ctx.users.get(ident)
                if account is not None:
                    return account.name
        except Exception:  # noqa: BLE001 - a badge without a name is still a badge
            log.debug("permissions_short_name_failed", caller=caller)
        return "A guest"

    def write_down(self, caller: str, refusal: Refusal, what: str, targets: list[str],
                   *, extra: dict[str, Any] | None = None) -> None:
        """A refusal from elsewhere (the scoped voice, #68), written down like
        the screens' own."""
        self._write_down(caller, refusal, what, targets, extra=extra)

    def _write_down(self, caller: str, refusal: Refusal, what: str, targets: list[str],
                    *, extra: dict[str, Any] | None = None) -> None:
        log.info("permission_refused", caller=caller, profile=refusal.profile,
                 why=refusal.why, what=what, targets=targets[:8])
        key = (caller, what, ",".join(targets[:8]))
        now = time.monotonic()
        with self._lock:
            last = self._quiet.get(key)
            if last is not None and now - last < AUDIT_QUIET_S:
                return
            if len(self._quiet) > 512:
                self._quiet = {k: v for k, v in self._quiet.items() if now - v < AUDIT_QUIET_S}
            self._quiet[key] = now
        audit = getattr(self._ctx, "audit", None)
        if audit is None:
            return
        audit.record(
            actor=caller,
            action=REFUSED,
            target=targets[0] if targets else what,
            detail={"profile": refusal.profile, "why": refusal.why, "what": what,
                    "targets": targets[:8], **(extra or {})},
            outcome="refused",
        )

    def refusals(self, limit: int = 30) -> list[dict[str, Any]]:
        """The last refusals from the audit trail, newest first."""
        audit = getattr(self._ctx, "audit", None)
        if audit is None:
            return []
        try:
            entries = audit.tail(2000)
        except Exception:  # noqa: BLE001 - a missing trail is no refusals
            return []
        out = [entry for entry in entries if entry.get("action") == REFUSED][:limit]
        return [{**entry, "sentence": self.sentence(entry)} for entry in out]

    def who(self, caller: str) -> str:
        """A caller in the admin's words: the screen's or the person's name."""
        kind, _, ident = (caller or "").partition(":")
        if caller == "guest":
            return "A visitor on the Wi-Fi"
        if kind == "panel":
            panel = self._ctx.panels.get(ident)
            return f"The screen “{panel.name}”" if panel is not None else "A screen since removed"
        if kind == "tv":
            try:
                from homeframe.tv import tvs

                return f"The TV “{tvs.get(ident).get('name') or ident}”"
            except Exception:  # noqa: BLE001
                return "A TV since removed"
        if kind == "user":
            account = self._ctx.users.get(ident)
            return account.name if account is not None else "An account since removed"
        if kind == "person" and ident:
            # A grown-up the voice ID knew, giving access by voice (#239).
            return self._grantee(caller)
        if caller.startswith(PREVIEW_PREFIX):
            return "Preview as"
        return "Somebody"

    def sentence(self, entry: dict[str, Any]) -> str:
        """A refusal in the admin's words (Activity and the Permissions page)."""
        detail = entry.get("detail") or {}
        what = str(detail.get("what") or "")
        target = str(entry.get("target") or "")
        if what == "voice":
            said = str(detail.get("text") or "").strip()
            thing = f"to ask by voice: “{said}”" if said else "to ask that by voice"
        elif what in _ROUTE_WORDS:
            thing = _ROUTE_WORDS[what]
        else:
            fact = self.facts(target) if "." in target else None
            thing = f"to use “{(fact.name if fact is not None and fact.name else target) or what}”"
        profile = str(detail.get("profile") or "").title()
        why = ""
        if detail.get("via"):
            # A scene or script refused for what is inside it (#150).
            touches = str(detail.get("touches") or "")
            why = (f": it uses “{self._name_of(touches)}”, which they may never use" if touches
                   else ": what it does can’t be read, and they have a “Never allowed”")
        who = self.who(str(entry.get("actor") or ""))
        return f"{who} ({profile}) was not allowed {thing}{why}."

    # --- what a screen is served ---------------------------------------------

    def board_for(self, policies: list[Policy], record: dict[str, Any]) -> dict[str, Any]:
        """The board as this screen may use it: doors as status only, and a
        tile for a single thing it may never switch left off (the server
        refuses it anyway; this is so the glass does not offer it)."""
        if not policies:
            return record
        out = copy.deepcopy(record)
        # A live, confirmed grant to a door (#126) shows the Doors sheet's
        # controls; the server still refuses every door it does not name.
        no_doors = any(not policy.sensitive and not policy.granted_doors for policy in policies)
        # What the Doors sheet says under the doors (the runtime's `access.<ask>`).
        ask = "ask_adult" if any(p.profile == "kid" for p in policies) else "not_here"
        no_cameras = any(not policy.cameras for policy in policies)
        # A Guest is not shown the doors at all, not even as status
        # (permissions/boards.py): not a lock, the alarm, a garage door, a
        # gate or a door, on any board.
        # One a live, confirmed grant names (#126) is shown, as it is used.
        kid = any(policy.profile == "kid" for policy in policies)
        guest = any(policy.profile == "guest" for policy in policies)
        from homeframe.permissions.boards import doors_granted

        granted = doors_granted(policies) if guest else set()

        def gone(entity_id: Any) -> bool:
            if not isinstance(entity_id, str):
                return False
            if (guest and "." in entity_id and entity_id not in granted
                    and is_sensitive(entity_id, self.facts(entity_id))):
                return True
            return blocked(policies, entity_id, self.facts)

        for page in out.get("pages") or []:
            if guest:
                page["widgets"] = [
                    widget for widget in page.get("widgets") or []
                    if not (isinstance(widget.get("config"), dict)
                            and any(gone(widget["config"].get(key))
                                    for key in ("entity", "entity_id")))
                ]
            for widget in page.get("widgets") or []:
                config = widget.get("config")
                if not isinstance(config, dict):
                    continue
                if guest:
                    locks = config.get("locks")
                    entities = locks.get("entities") if isinstance(locks, dict) else locks
                    shown = [e for e in entities or [] if isinstance(e, str) and not gone(e)]
                    if not shown:
                        config.pop("locks", None)
                    elif isinstance(locks, dict):
                        locks["entities"] = shown
                    else:
                        config["locks"] = shown
                    car = config.get("car")
                    if isinstance(car, dict):
                        car.pop("remote_start", None)
                if widget.get("type") == "window" and no_doors:
                    locks = config.get("locks")
                    if isinstance(locks, list):
                        config["locks"] = {"entities": locks, "read_only": True, "ask": ask}
                    elif isinstance(locks, dict):
                        locks.update({"read_only": True, "ask": ask})
                    # The car's remote start (#307) is guarded like a door: a
                    # screen that may not touch the doors is not offered it.
                    car = config.get("car")
                    if isinstance(car, dict):
                        car.pop("remote_start", None)
                if no_cameras:
                    for key in ("cameras", "camera", "doorbell"):
                        config.pop(key, None)
                for key, value in list(config.items()):
                    if key != "locks":
                        config[key] = _without(value, gone)
                # An open tile's outside page is a link Homeframe cannot see into:
                # a Kid or Guest screen does not get it unless the household later
                # adds a box like a custom link's.
                if widget.get("type") == "window" and (kid or guest):
                    _drop_open_tile_urls(config.get("tiles"))
                    handheld = config.get("handheld")
                    if isinstance(handheld, dict):
                        _drop_open_tile_urls(handheld.get("tiles"))
                if guest:
                    widget["config"] = _unnamed(config, gone)
        for key in ("ambient", "chrome"):
            if isinstance(out.get(key), dict):
                out[key] = _without(out[key], gone)
        # Custom links (#339) open pages Homeframe cannot see into: a Kid or
        # Guest screen shows only the ones the household ticked for it.
        if out.get("links"):
            out["links"] = [
                link for link in out["links"]
                if isinstance(link, dict)
                and (not kid or link.get("kids") is True)
                and (not guest or link.get("guests") is True)
            ]
        return out

    def hello(self, policies: list[Policy]) -> dict[str, Any] | None:
        """What the screen is told about its profile (None: unrestricted)."""
        if not policies:
            return None
        first = policies[0]
        return {
            "profile": first.profile,
            "profiles": [policy.profile for policy in policies],
            "settings": all(policy.settings for policy in policies),
            "ended": any(policy.ended for policy in policies),
            # The music this screen may use (#67): what music mode and the
            # music sheet draw. `play_next` is "queue only"'s one option.
            "music": music_level(policies),
            "play_next": may_play_next(policies),
        }

    def voice_policy(self, key: str) -> VoicePolicy | None:
        """A Kid or Guest screen's voice assistant, made concrete (#68); None for
        any other screen, whose voice is the house's own."""
        policies = self.screen_policies(key)
        for policy in policies:
            if policy.profile in VOICE_PROFILES:
                return self._voice_policy(policy, self.screen_room(key))
        if policies:
            # Simple, or an Adult screen given less of the music: the house's own.
            return None
        # An Adult tablet that holds voices it does not know to a cautious
        # profile (#126): only with the house's voice ID to tell who spoke.
        config = self.get()
        cautious = self.screen_assignment(key).unknown_voice
        if cautious is None or not config.voice_speaker_entity or not key.startswith("panel:"):
            return None
        policy = self._policy(Assignment(profile=cautious), self.screen_room(key))
        if policy is None:
            return None
        return replace(self._voice_policy(policy, self.screen_room(key)), unknown=True)

    def person_voice_policy(self, person_id: str, room: str | None) -> VoicePolicy | None:
        """A person the voice ID knows, at a screen in `room` (#126): None
        when their voice is the house's own (Adult, Admin, Simple), else their
        Kid or Guest profile's voice in this room and their own rooms."""
        assignment = self.person_assignment(person_id)
        if assignment.profile not in VOICE_PROFILES:
            return None
        policy = self._policy(assignment, room)
        if policy is None:
            return None
        voice = replace(self._voice_policy(policy, room), rooms=frozenset(assignment.rooms))
        # What an admin denied this person (#150) their voice loses too. An
        # allow adds nothing by voice, as a temporary grant adds nothing.
        gone = {_VOICE_OF.get(capability, capability)
                for capability, effect in self.get().overrides_of(person_id).items()
                if effect == "deny"}
        return replace(voice, allow=voice.allow - gone) if gone else voice

    def default_voice_policy(self, profile: str) -> VoicePolicy | None:
        """A profile's voice with no screen: a satellite Homeframe can't place."""
        policy = self._policy(Assignment(profile=profile), None)  # type: ignore[arg-type]
        return self._voice_policy(policy, None) if policy is not None else None

    def _voice_policy(self, policy: Policy, room: str | None) -> VoicePolicy:
        voice = self.get().voice(policy.profile)
        return VoicePolicy(
            profile=policy.profile,
            allow=frozenset(voice.categories(policy.profile)),
            room=room,
            # The profile's approved list, as far as its checks allow (#65).
            scenes=policy.scenes,
            enabled=voice.enabled,
            ended=policy.ended,
            music=policy.music,
            media_hours=policy.media_hours,
            # A person's "Never allowed", inside an approved scene too (#150).
            never=policy.never,
            inside=policy.inside,
        )

    def voice_held_by(self, panel_id: str) -> str | None:
        """The profile that keeps this tablet's voice assistant off, or None.

        A tablet's wake word talks to Home Assistant's Assist, which acts as
        Home Assistant's own user, past every check here. On a Kid or Guest
        screen it runs only through the Homeframe integration's scoped agent
        (#68, voice/scoped.py): off while that profile's voice is off, the
        guest's stay has ended, or the integration has not routed this tablet
        through the scoped pipeline (docs/PERMISSIONS.md, "Voice").
        """
        state = self.voice_state(panel_id)
        return state["profile"] if state["mode"] == "off" else None

    def voice_state(self, panel_id: str) -> dict[str, Any]:
        """`ScopedVoice.state`: mode full, scoped or off, the profile, and why."""
        from homeframe.voice.scoped import scoped_voice_of

        return scoped_voice_of(self._ctx).state(panel_id)

    @staticmethod
    def simple(policies: list[Policy]) -> bool:
        """A Simple screen wears the Clear theme with the largest text."""
        return any(policy.profile == "simple" for policy in policies)


#: An override's capability as the scoped voice's category (model.py
#: VOICE_CATEGORIES), where the two differ: TV and music is the voice's music.
_VOICE_OF: dict[str, str] = {"media": "music"}

#: The same guarded tap again within this many seconds is not written again.
GUARDED_QUIET_S = 3.0
#: A guarded call's service in a word (Activity); anything else is "used".
_GUARDED_VERBS: dict[str, str] = {
    "unlock": "opened", "lock": "locked", "open": "opened",
    "open_cover": "opened", "close_cover": "closed", "stop_cover": "stopped",
    "alarm_disarm": "disarmed", "alarm_arm_home": "armed", "alarm_arm_away": "armed",
    "alarm_arm_night": "armed", "alarm_arm_vacation": "armed",
    "alarm_arm_custom_bypass": "armed",
}

#: The screens' other routes, as a refusal names them.
_ROUTE_WORDS: dict[str, str] = {
    "media": "to use the TV and music",
    "music": "to change the music",
    "music_add": "to add to the music queue",
    "destructive": "to delete something",
    "settings": "to change the screen's settings",
    "cameras": "to see the cameras",
}


class _NoAudit:
    """A context that writes nothing to the audit trail (a shadow's)."""

    def __init__(self, ctx: Any) -> None:
        self._inner = ctx
        self.audit = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def _unnamed(value: Any, gone: Any, depth: int = 0) -> Any:
    """`value` with every key whose value is a hidden entity's id removed
    (a car's `"lock": "lock.car"`), walked as `_without` walks."""
    if depth > 10:
        return value
    if isinstance(value, dict):
        return {key: _unnamed(item, gone, depth + 1) for key, item in value.items()
                if not (isinstance(item, str) and gone(item))}
    if isinstance(value, list):
        return [_unnamed(item, gone, depth + 1) for item in value]
    return value


def _drop_open_tile_urls(tiles: Any) -> None:
    """Remove the outside page from an `open` tile (Kid and Guest screens)."""
    if not isinstance(tiles, list):
        return
    for tile in tiles:
        if isinstance(tile, dict) and tile.get("kind") == "open":
            tile.pop("url", None)


def _without(value: Any, gone: Any, depth: int = 0) -> Any:
    """`value` with every list item that is (or names only) a blocked entity
    removed. Dicts and lists are walked; anything else is kept as it is."""
    if depth > 10:
        return value
    if isinstance(value, dict):
        return {key: _without(item, gone, depth + 1) for key, item in value.items()}
    if isinstance(value, list):
        kept = []
        for item in value:
            if isinstance(item, str) and gone(item):
                continue
            if isinstance(item, dict):
                named = item.get("entity") or item.get("entity_id")
                if isinstance(named, str) and gone(named):
                    continue
            kept.append(_without(item, gone, depth + 1))
        return kept
    return value


#: What a TV may do to a lock, the alarm, a garage door, a gate or a door
#: (#331): make it safe. Anything else aimed at one is refused.
TV_SECURING: frozenset[tuple[str, str]] = frozenset({
    ("lock", "lock"),
    ("cover", "close_cover"),
    ("cover", "stop_cover"),
    ("alarm_control_panel", "alarm_arm_away"),
    ("alarm_control_panel", "alarm_arm_home"),
    ("alarm_control_panel", "alarm_arm_night"),
    ("alarm_control_panel", "alarm_arm_vacation"),
    ("alarm_control_panel", "alarm_arm_custom_bypass"),
})


def tv_opens(domain: str, service: str, refs: set[str], other_targets: bool, *,
             facts: Any, profile: str = "adult") -> Refusal | None:
    """The refusal for a TV's call that would unlock, open or disarm something
    guarded (#331); None for one that only secures or touches nothing guarded."""
    domain, service = domain.lower(), service.lower()
    touches = (domain in SENSITIVE_DOMAINS or "garage" in f"{domain}.{service}"
               or any(is_sensitive(ref, facts(ref)) for ref in refs - {"all"}))
    if (domain, service) in TV_SECURING:
        return None
    if not touches and not (domain == "cover" and other_targets):
        # An area's covers could take in the garage door: only closing them.
        return None
    return Refusal(profile=profile, reason="ask_adult" if profile == "kid" else "not_here",
                   why="sensitive")


def _salvaged(raw: Any) -> PermissionsConfig:
    """A record that no longer validates (edited by hand) must not open anything
    up: every assignment that still reads is kept, the options are dropped (the
    profiles' own are stricter than any option), and nothing becomes Adult that
    was not."""
    keep: dict[str, dict[str, Assignment]] = {"screens": {}, "people": {}}
    for part in keep:
        for key, value in ((raw or {}).get(part) or {}).items():
            try:
                keep[part][str(key)] = Assignment.model_validate(value)
            except ValueError:
                # Unreadable: the strictest profile, rather than none at all.
                keep[part][str(key)] = Assignment(profile="guest", expires=date(2000, 1, 1))
    # A deny only ever closes things, so each one that still reads is kept;
    # an allow opens things, so none is.
    denies: dict[str, dict[str, str]] = {}
    stored = (raw or {}).get("overrides")
    for person, mine in (stored.items() if isinstance(stored, dict) else ()):
        if not isinstance(mine, dict):
            continue
        kept = {str(capability): "deny" for capability, effect in mine.items()
                if effect == "deny" and capability in OVERRIDE_CAPABILITIES}
        if kept:
            denies[str(person)] = kept
    try:
        revision = (raw or {}).get("revision", 0)
        try:
            return PermissionsConfig.model_validate(
                {**keep, "overrides": denies, "revision": revision})
        except ValueError:
            log.exception("permissions_overrides_unreadable")
        return PermissionsConfig.model_validate({**keep, "revision": revision})
    except ValueError:
        return PermissionsConfig()


def _now() -> datetime:
    """The house's local time (core/timezone.py sets the process's zone)."""
    return datetime.now().astimezone()


def _today() -> date:
    return _now().date()


def permissions_of(ctx: Any) -> Permissions | None:
    return getattr(ctx, "permissions", None)


def voice_held_by(ctx: Any, panel_id: str) -> str | None:
    """`Permissions.voice_held_by`, for a context that may have no permissions."""
    permissions = permissions_of(ctx)
    return permissions.voice_held_by(panel_id) if permissions is not None else None
