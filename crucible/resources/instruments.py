#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Instrument resource operations for Crucible API.

Provides organized access to instrument-related API endpoints.
"""

import logging
from typing import TYPE_CHECKING, Any, Optional, List, Dict, Sequence, Union
from .base import BaseResource, ListResult
from ..utils.deprecation import _deprecated_parameter, _deprecated, _removed
from .capabilities import AccessControlMixin, OwnershipMixin, SettingsMixin
from ..constants import DEFAULT_LIMIT
from ..utils.identifiers import (
    IdentifierNotFoundError,
    classify_slug_reference,
    collapse_exact_lookup,
    is_mfid,
    require_canonical_identifier,
    validate_slug,
)

if TYPE_CHECKING:
    from ..models import Instrument, ProjectMember

logger = logging.getLogger(__name__)

# Exact-match filters accepted by GET /instruments, besides the options that
# list() takes as named parameters.
INSTRUMENT_LIST_FILTERS = frozenset({
    'instrument_id', 'instrument_name', 'manufacturer', 'model', 'location',
    'description', 'instrument_type', 'owner_ref', 'other_id', 'other_id_source',
    'include_total', 'instrument_type_is_null', 'manufacturer_is_null',
    'creation_time_gte', 'creation_time_lte', 'modification_time_gte',
    'modification_time_lte',
})

# Query parameters accepted by GET /instruments/facets.
INSTRUMENT_FACET_PARAMS = (INSTRUMENT_LIST_FILTERS - {'include_total'}) | {
    'affiliation', 'cursor', 'direction', 'field', 'limit', 'mfid', 'owner_id',
    'sort', 'status',
}

# Roles that can be granted to an instrument member; ownership moves only
# through transfer_ownership().
INSTRUMENT_MEMBER_ROLES = ('viewer', 'editor', 'admin')


class InstrumentOperations(SettingsMixin, OwnershipMixin, AccessControlMixin, BaseResource):
    """Instrument-related API operations.

    Access via: client.instruments.get(), client.instruments.list(), etc.
    """

    _settings_collection = 'instruments'

    @staticmethod
    def _parse(raw: Dict) -> Dict:
        """Validate an API response through the Instrument model."""
        from ..models import Instrument
        return Instrument.model_validate(raw).model_dump()

    def list(self, include_metadata: bool = False, limit: int = DEFAULT_LIMIT,
             offset: int = 0, include_owner: bool = False,
             status: Optional[Union[str, Sequence[str]]] = None,
             affiliation: Optional[Union[str, Sequence[str]]] = None,
             sort: Optional[str] = None, direction: Optional[str] = None,
             cursor: Optional[str] = None,
             mfid: Optional[Union[str, Sequence[str]]] = None,
             **filters: Any) -> List[Dict]:
        """List instruments, defaulting to the active lifecycle state.

        Args:
            include_metadata (bool): Include scientific metadata in results
            limit (int): Maximum number of results to return
            offset (int): Starting position in the full result set (default: 0)
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            include_owner (bool): Resolve the owner into a public-safe user object
            status (str or list, optional): Filter by active, maintenance, or
                                    decommissioned; several values match any.
                                    When omitted, the API defaults to active
                                    (or every status for an instrument_id lookup).
            affiliation: Caller relationship: 'owner', 'maintainer' (editor or
                         admin member), or 'member' (any role), combined with
                         OR, to list the caller's instruments.
            sort: Explicit ordering, one of crucible.constants.INSTRUMENT_SORTS.
            direction: Sort direction, asc or desc. Requires sort. Without it,
                       created, updated and activity default to desc and
                       everything else to asc.
            mfid (str or list, optional): Only these instrument MFIDs (up to 100).
            **filters: Exact-match filters accepted by GET /instruments, such as
                       instrument_id (case-insensitive slug), manufacturer,
                       model, location, instrument_type, owner_ref (up to 10 owners), other_id.
                       manufacturer, location, and instrument_type take a list
                       (up to 50, any matches); instrument_type_is_null and
                       manufacturer_is_null select missing values, and combine
                       with values of the same field as OR. creation_time_gte,
                       creation_time_lte, modification_time_gte, and
                       modification_time_lte take a datetime, date, or ISO 8601
                       string.

        Returns:
            List[Dict]: Instrument objects with specifications, the caller's
                        effective ``role`` on each record, and metadata
        """
        from ..constants import INSTRUMENT_AFFILIATIONS, INSTRUMENT_SORTS

        params = {k: v for k, v in filters.items() if v is not None}
        self._validate_filter_params(params, INSTRUMENT_LIST_FILTERS, '/instruments')
        self._normalize_time_filters(params)
        self._apply_mfid_filter(params, mfid)
        if include_metadata:
            params['include_metadata'] = True
        if include_owner:
            params['include_owner'] = True
        if status is not None:
            params['status'] = self._instrument_statuses(status)
        params.update(self._affiliation_params(affiliation, INSTRUMENT_AFFILIATIONS))
        params.update(self._ordering_params(sort, direction, sorts=INSTRUMENT_SORTS))
        raw = self._paginate('/instruments', params, limit, offset, cursor=cursor)
        return ListResult.like(raw, [self._parse(item) for item in raw])

    def facets(self, field: str, limit: int = 100,
               sort: Optional[str] = None, direction: Optional[str] = None,
               cursor: Optional[str] = None,
               facet_query: Optional[str] = None,
               status: Optional[Union[str, Sequence[str]]] = None,
               affiliation: Optional[Union[str, Sequence[str]]] = None,
               mfid: Optional[Union[str, Sequence[str]]] = None,
               **filters: Any) -> Dict:
        """Group instruments into value buckets with counts, without fetching records.

        Each field is counted under every filter except its own.

        Args:
            field: Field to group by, one of
                   crucible.constants.INSTRUMENT_FACET_FIELDS.
            limit: Maximum number of buckets to return (default: 100, max 1000).
            sort: Bucket ordering, one of crucible.constants.FACET_SORTS
                  (default: value).
            direction: Bucket ordering direction, asc or desc (default: asc).
            cursor: Continuation cursor from a previous response's next_cursor.
            facet_query: Case-insensitive search within the buckets' values,
                labels, and related identifiers; every word must match. Counts
                are unchanged and the null bucket is left out.
            status, affiliation, mfid, **filters: Any instruments.list() filter,
                restricting which instruments contribute to the counts.

        Returns:
            Dict: field, items (buckets with value, label, count, and an owner
                  reference for owner buckets), limit, and next_cursor.
        """
        from ..constants import INSTRUMENT_AFFILIATIONS, INSTRUMENT_FACET_FIELDS

        params = {k: v for k, v in filters.items() if v is not None}
        self._apply_mfid_filter(params, mfid)
        if status is not None:
            params['status'] = self._instrument_statuses(status)
        params.update(self._affiliation_params(affiliation, INSTRUMENT_AFFILIATIONS))
        return self._facets('/instruments/facets', field, INSTRUMENT_FACET_FIELDS,
                            INSTRUMENT_FACET_PARAMS, limit=limit, sort=sort,
                            direction=direction, cursor=cursor, filters=params,
                            facet_query=facet_query)

    @staticmethod
    def _instrument_status(status: str) -> str:
        from ..constants import INSTRUMENT_STATUSES

        if status not in INSTRUMENT_STATUSES:
            raise ValueError(f"status must be one of: {', '.join(INSTRUMENT_STATUSES)}")
        return status

    @classmethod
    def _instrument_statuses(cls, status: Union[str, Sequence[str]]) -> Union[str, List[str]]:
        if isinstance(status, str):
            return cls._instrument_status(status)
        return [cls._instrument_status(value) for value in status]

    def _resource_mfid(self, instrument_ref: str) -> str:
        """Return the MFID for an instrument MFID or slug (slugs ignore case)."""
        if is_mfid(instrument_ref):
            return instrument_ref
        return self._get_by_instrument_id(instrument_ref, include_owner=False)['unique_id']

    def get(self, instrument_ref: Optional[str] = None,
            instrument_id: Optional[str] = None,
            include_metadata: bool = False, include_owner: bool = True,
            *, instrument_mfid: Optional[str] = None,
            instrument_name: Optional[str] = None,
            include_members: bool = False) -> Optional[Dict]:
        """Get an instrument by canonical MFID or human-readable slug.

        ``instrument_id`` explicitly selects the human-readable API identifier.

        Args:
            instrument_ref (str, optional): Instrument MFID or slug
            instrument_id (str, optional): Explicit instrument slug
            include_metadata (bool): Whether to include scientific metadata
            include_owner (bool): Resolve the owner into a public-safe user object (default: True)
            instrument_mfid (str, optional): Explicit instrument MFID
            instrument_name (str, optional): Removed in 4.0.0; passing it raises RemovedError.
            include_members (bool): Include the members, owner first, as
                ``members`` (ProjectMember records). The API returns
                ``members: None`` to callers who are not members.

        Returns:
            Dict or None: Instrument information if found, None otherwise

        Raises:
            ValueError: If no reference or multiple references are provided
        """
        provided = [
            value for value in
            (instrument_ref, instrument_id, instrument_mfid, instrument_name)
            if value is not None
        ]
        if len(provided) != 1:
            raise ValueError("Provide exactly one instrument reference.")

        if instrument_name is not None:
            from ..errors import RemovedError
            from ..utils.deprecation import removed_message
            raise RemovedError(removed_message(
                "Looking up an instrument by instrument_name",
                "names may repeat, so pass an instrument MFID or instrument_id instead."))
        options = dict(include_metadata=include_metadata, include_owner=include_owner,
                       include_members=include_members)
        if instrument_id is not None:
            if is_mfid(instrument_id):
                from ..errors import RemovedError
                from ..utils.deprecation import removed_message
                raise RemovedError(removed_message(
                    "Passing an MFID as instrument_id", "use instrument_mfid instead."))
            return self._get_by_instrument_id(instrument_id, **options)
        if instrument_mfid is not None:
            return self._get_by_mfid(instrument_mfid, **options)

        assert instrument_ref is not None
        reference_kind = classify_slug_reference(instrument_ref, 'instrument')
        if reference_kind == 'mfid':
            return self._get_by_mfid(instrument_ref, **options)
        return self._get_by_instrument_id(instrument_ref, **options)

    def _get_by_mfid(self, instrument_mfid: str,
                     include_metadata: bool = False,
                     include_owner: bool = True,
                     include_members: bool = False) -> Optional[Dict]:
        """Get an instrument through its canonical single-resource route."""
        if not is_mfid(instrument_mfid):
            raise ValueError("instrument_mfid must be an exact 26-character MFID.")
        params = {}
        if include_metadata:
            params['include_metadata'] = True
        if include_owner:
            params['include_owner'] = True
        if include_members:
            params['include_members'] = True
        raw = self._request('get', f'/instruments/{instrument_mfid}', params=params or None)
        if raw is None:
            return None
        return self._parse(require_canonical_identifier(raw, 'instrument'))

    def _get_by_instrument_id(self, instrument_id: str,
                              include_metadata: bool = False,
                              include_owner: bool = True,
                              include_members: bool = False) -> Dict:
        """Resolve an exact, case-insensitive instrument slug through the
        collection route, which searches every lifecycle status."""
        if not isinstance(instrument_id, str) or not instrument_id:
            raise ValueError("instrument_id must be a non-empty string.")
        params = {'instrument_id': instrument_id, 'limit': 2}
        if include_metadata:
            params['include_metadata'] = True
        if include_owner:
            params['include_owner'] = True
        if include_members:
            params['include_members'] = True
        raw = self._request('get', '/instruments', params=params)
        return self._parse(collapse_exact_lookup(raw, 'instrument', instrument_id))

    def create(self, instrument: Union['Instrument', Dict],
               scientific_metadata: Optional[Dict] = None) -> Dict:
        """Create a new instrument as an authenticated human caller.

        Service accounts cannot create instruments. If the instrument already
        exists, this method returns the existing record.

        Args:
            instrument: Instrument model or dict with instrument details.
                        Required fields: instrument_id, instrument_name, and location.
                        Owner defaults to the authenticated identity.
            scientific_metadata (Dict, optional): Scientific metadata to attach after creation.

        Returns:
            Dict: Created (or existing) instrument object

        Raises:
            ValueError: If instrument_id is missing
        """
        import warnings
        from ..models import Instrument
        if isinstance(instrument, Instrument):
            payload = instrument.model_dump(
                include={
                    'instrument_id',
                    'instrument_name',
                    'manufacturer',
                    'model',
                    'owner_orcid',
                    'owner',
                    'location',
                    'description',
                    'instrument_type',
                    'other_id',
                    'other_id_source',
                },
                exclude_none=True,
            )
        else:
            payload = dict(instrument)
            payload.pop('capabilities', None)

        if not payload.get('instrument_id'):
            raise ValueError(
                "instrument_id is required (a unique slug identifying the instrument, "
                "distinct from its auto-assigned MFID)."
            )
        validate_slug(payload['instrument_id'], 'instrument')
        if payload.get('owner_orcid') is not None:
            from ..errors import RemovedError
            from ..utils.deprecation import removed_message
            raise RemovedError(removed_message(
                "Setting Instrument.owner_orcid when creating an instrument",
                "set Instrument.owner to an ORCID, MFID, username, or email instead."))
        self._owner_ref_body(payload, 'Instrument')

        try:
            existing = self._get_by_instrument_id(payload['instrument_id'])
        except IdentifierNotFoundError:
            existing = None
        if existing:
            warnings.warn(
                f"Instrument '{payload['instrument_id']}' already exists; returning existing record.",
                UserWarning, stacklevel=2,
            )
            return existing

        result = self._request('post', '/instruments', json=payload)
        if scientific_metadata:
            self._add_first_scientific_metadata(result['unique_id'], scientific_metadata)
        return self._parse(result)

    @_deprecated_parameter('unique_id', 'instrument_ref')
    def update(self, instrument_ref: str, **kwargs: Any) -> Dict:
        """Partially update an instrument record.

        **Requires editor permission.**

        Args:
            instrument_ref (str): Instrument unique identifier (MFID)
            **kwargs: Fields to update. Accepted: instrument_id, instrument_name,
                      location, manufacturer, model, instrument_type, description,
                      other_id, other_id_source.

        Returns:
            Dict: Updated instrument object
        """
        if 'owner' in kwargs or 'owner_orcid' in kwargs:
            raise ValueError(
                "Instrument ownership cannot be changed with update(); "
                "use transfer_ownership() instead."
            )
        if 'capabilities' in kwargs:
            raise ValueError("Instrument capabilities are response-only.")
        if kwargs.get('instrument_id') is not None:
            validate_slug(kwargs['instrument_id'], 'instrument')
        return self._parse(self._request('patch', f'/instruments/{self._resource_mfid(instrument_ref)}', json=kwargs))

    @_deprecated_parameter('instrument_mfid', 'instrument_ref')
    @_deprecated_parameter('sa_unique_id', 'service_account_ref')
    def bind_service_account(self, instrument_ref: str, service_account_ref: str) -> List['ProjectMember']:
        """Bind a service account as an operator of an instrument.

        Requires admin on the instrument (its owner or an admin member).
        A bound service account gets contributor on every dataset assigned
        to the instrument.

        Args:
            instrument_ref (str): Instrument unique identifier (MFID)
            service_account_ref (str): Service account unique identifier (MFID)

        Returns:
            List[ProjectMember]: The instrument's operator group members
        """
        from ..models import ProjectMember
        raw = self._request('post', f'/instruments/{self._resource_mfid(instrument_ref)}/service_accounts/{service_account_ref}')
        return [ProjectMember.model_validate(m) for m in raw]

    @_deprecated_parameter('instrument_mfid', 'instrument_ref')
    @_deprecated_parameter('sa_unique_id', 'service_account_ref')
    def unbind_service_account(self, instrument_ref: str, service_account_ref: str) -> List['ProjectMember']:
        """Remove a service account as an operator of an instrument.

        Requires admin on the instrument (its owner or an admin member).

        Args:
            instrument_ref (str): Instrument unique identifier (MFID)
            service_account_ref (str): Service account unique identifier (MFID)

        Returns:
            List[ProjectMember]: The instrument's operator group members
        """
        from ..models import ProjectMember
        raw = self._request('delete', f'/instruments/{self._resource_mfid(instrument_ref)}/service_accounts/{service_account_ref}')
        return [ProjectMember.model_validate(m) for m in raw]

    def list_service_accounts(self, instrument_mfid: str) -> List['ProjectMember']:
        """List service accounts bound to an instrument.

        Args:
            instrument_mfid (str): Instrument unique identifier (MFID)

        Returns:
            List[ProjectMember]: Bound service accounts and their operator roles
        """
        from ..models import ProjectMember
        raw = self._request('get', f'/instruments/{self._resource_mfid(instrument_mfid)}/service_accounts')
        return [ProjectMember.model_validate(member) for member in raw]

    @_deprecated("client.instruments.list_users()")
    def get_users(self, *args, **kwargs):
        """Deprecated: use list_users()."""
        return self.list_users(*args, **kwargs)

    def list_users(self, instrument_ref: str, limit: int = DEFAULT_LIMIT,
                   offset: int = 0,
                   cursor: Optional[str] = None) -> Optional[List['ProjectMember']]:
        """List the instrument's members, highest role first, owner first.

        Every member reads the datasets assigned to the instrument.

        Returns:
            List[ProjectMember] or None: None when the caller is not a member
            and not a platform administrator.
        """
        from ..errors import CrucibleAPIError
        from ..models import ProjectMember

        try:
            raw = self._paginate(f'/instruments/{self._resource_mfid(instrument_ref)}/users',
                                 {}, limit, offset, cursor=cursor)
        except CrucibleAPIError as exc:
            if exc.status == 403:
                return None
            raise
        return ListResult.like(raw, [ProjectMember.model_validate(m) for m in raw])

    @staticmethod
    def _member_role(role: str) -> str:
        if role not in INSTRUMENT_MEMBER_ROLES:
            if role == 'owner':
                raise ValueError("Use transfer_ownership() to change the instrument owner.")
            raise ValueError(f"role must be one of: {', '.join(INSTRUMENT_MEMBER_ROLES)}")
        return role

    def _members_request(self, method: str, instrument_ref: str, user: str,
                         role: Optional[str] = None) -> List['ProjectMember']:
        from ..models import ProjectMember

        params = {'role': self._member_role(role)} if role is not None else None
        raw = self._request(
            method, f'/instruments/{self._resource_mfid(instrument_ref)}/users/{user}',
            params=params)
        return [ProjectMember.model_validate(m) for m in raw]

    def add_user(self, instrument_ref: str, user: str,
                 role: str = 'viewer') -> List['ProjectMember']:
        """Add a member: 'viewer' reads the instrument's datasets, 'editor'
        also edits details, 'admin' also changes status, binds service
        accounts, and manages members.

        Requires admin on the instrument; you cannot grant above your own role.
        ``user`` accepts an ORCID, MFID, or username; service accounts are
        bound with bind_service_account() instead.

        Returns:
            List[ProjectMember]: The instrument's members after the change.
        """
        return self._members_request('post', instrument_ref, user, role)

    def update_user_role(self, instrument_ref: str, user: str,
                         role: str) -> List['ProjectMember']:
        """Change a member's role (same rules as add_user()). Returns the members."""
        return self._members_request('patch', instrument_ref, user, role)

    def remove_user(self, instrument_ref: str, user: str) -> List['ProjectMember']:
        """Remove a member. Requires admin on the instrument, except to remove
        yourself. Returns the remaining members."""
        return self._members_request('delete', instrument_ref, user)

    def set_access(self, mfid: str, kind: str, principal: str, permission: str):
        """Removed for instruments: use add_user() or update_user_role()."""
        from ..errors import RemovedError
        from ..utils.deprecation import removed_message
        raise RemovedError(removed_message(
            "Granting access on an instrument", "use add_user() or update_user_role() instead."))

    def revoke_access(self, mfid: str, kind: str, principal: str):
        """Removed for instruments: use remove_user()."""
        from ..errors import RemovedError
        from ..utils.deprecation import removed_message
        raise RemovedError(removed_message(
            "Revoking access on an instrument", "use remove_user() instead."))

    def set_status(self, instrument_mfid: str, status: str) -> Dict:
        """Change an instrument lifecycle status.

        Args:
            instrument_mfid (str): Instrument unique identifier (MFID)
            status (str): One of active, maintenance, or decommissioned

        Returns:
            Dict: Updated instrument response
        """
        raw = self._request(
            'post', f'/instruments/{self._resource_mfid(instrument_mfid)}/status',
            params={'status': self._instrument_status(status)})
        return self._parse(raw)

    def search(self, q: str, limit: int = 20,
               include_owner: bool = False,
               status: Optional[str] = None,
               affiliation: Optional[Union[str, Sequence[str]]] = None,
               owner_ref: Optional[Union[str, Sequence[str]]] = None) -> List[Dict]:
        """Fuzzy search across instruments. Available to all authenticated users.

        Matches against instrument_name, instrument_type, and manufacturer
        (best score across the three).

        Args:
            q: Search term. Typo-tolerant.
            limit: Max results (default 20, max 50).
            include_owner: Resolve the owner into a public-safe user object.
            status: Restrict results to active, maintenance, or decommissioned.
            affiliation: 'owner', 'maintainer' (editor or admin member), or
                         'member' (any role), to search only the caller's
                         instruments.
            owner_ref: Owner or owners (up to 10, any matches): unique_id,
                linked ORCID, username, or email.

        Returns:
            List[Dict]: Matching instrument records, ranked by relevance.
        """
        from ..constants import INSTRUMENT_AFFILIATIONS

        params = {'q': q, 'limit': limit}
        if include_owner:
            params['include_owner'] = True
        if status is not None:
            params['status'] = self._instrument_status(status)
        params.update(self._affiliation_params(affiliation, INSTRUMENT_AFFILIATIONS))
        if owner_ref is not None:
            params['owner_ref'] = owner_ref
            self._owner_filters(params)
        result = self._request('get', '/instruments/search', params=params)
        items = result.get('items', result) if isinstance(result, dict) else result
        return [self._parse(item) for item in items]

    @_removed("use create() instead; it finds an existing instrument itself.")
    def get_or_create(self, *args, **kwargs):
        """Removed in 4.0.0: use create() instead."""

