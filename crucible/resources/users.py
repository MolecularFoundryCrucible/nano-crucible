#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
User resource operations for Crucible API.

Provides organized access to user-related API endpoints.
"""

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional, Dict, List, Sequence, Union
from .base import BaseResource, ListResult
from ..constants import (
    DEFAULT_LIMIT, PLATFORM_ROLES, PROJECT_ACCESS_ROLES, PROJECT_SORTS)
from ..utils.deprecation import _deprecated_parameter, _deprecated, _removed, _removed_parameter
from ..utils.identifiers import (
    classify_user_reference,
    collapse_exact_lookup,
    is_orcid,
    require_canonical_identifier,
    validate_username,
)

if TYPE_CHECKING:
    from ..models import EffectiveResourceAccess, User

logger = logging.getLogger(__name__)


_EXACT_FILTER_MAX = 100


def _waiting_ref(user_ref):
    kind, normalized = classify_user_reference(user_ref)
    if kind == 'email':
        raise ValueError("Name a waiting account by ORCID, MFID, or username, "
                         "as shown by users.list(pending=True).")
    return normalized


def _as_query_list(value):
    """Normalize a scalar or sequence into a list for a repeatable query parameter."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


class UserOperations(BaseResource):
    """User-related API operations.

    Access via: client.users.get(), client.users.create(), etc.
    """

    @_removed_parameter('orcid', 'user_ref')
    def get(self, user_ref: Optional[str] = None,
            email: Optional[str] = None, username: Optional[str] = None,
            *, user_unique_id: Optional[str] = None) -> Dict:
        """Get a user by canonical unique ID, username, or email.

        Username and email references use exact collection filters and return
        the caller-authorized representation without a second request. Self
        and platform-administrator lookups may include email; other callers
        receive the public-safe representation.
        ``email`` and ``username`` remain supported keyword forms.

        Args:
            user_ref (str, optional): ORCID, user MFID, username, or email
            email (str, optional): User's email address
            username (str, optional): User's username
            user_unique_id (str, optional): Explicit canonical ORCID or user MFID

        Returns:
            Dict: UserRead for a canonical lookup or the exact collection item

        Raises:
            ValueError: If no identifier or multiple identifiers are provided
        """
        provided = [
            value for value in (user_ref, email, username, user_unique_id)
            if value is not None
        ]
        if len(provided) != 1:
            raise ValueError("Provide exactly one user reference.")
        if user_unique_id is not None:
            return self._get_by_unique_id(user_unique_id)
        if username is not None:
            return self._get_by_username(username)
        if email is not None:
            return self._get_by_email(email)

        assert user_ref is not None
        reference_kind, normalized = classify_user_reference(user_ref)
        if reference_kind in ('unique_id', 'reference'):
            return self._get_by_unique_id(normalized)
        if reference_kind == 'username':
            return self._get_by_username(normalized)
        return self._get_by_email(normalized)

    def _get_by_unique_id(self, unique_id: str) -> Dict:
        """Get a user by unique_id or any reference the API resolves."""
        raw = self._request('get', f'/users/{unique_id}')
        return require_canonical_identifier(raw, 'user')

    def _get_by_username(self, username: str) -> Dict:
        """Resolve an exact username through the user collection route."""
        reference_kind, normalized = classify_user_reference(username)
        if reference_kind != 'username':
            raise ValueError("username must be a valid 3-to-24-character username.")
        raw = self._request(
            'get',
            '/users',
            params={'username': normalized, 'limit': 2},
        )
        return collapse_exact_lookup(raw, 'user', username)

    def _get_by_email(self, email: str) -> Dict:
        """Resolve an exact email through the user collection route."""
        reference_kind, normalized = classify_user_reference(email)
        if reference_kind != 'email':
            raise ValueError("email must contain '@'.")
        raw = self._request(
            'get',
            '/users',
            params={'email': normalized, 'limit': 2},
        )
        return collapse_exact_lookup(raw, 'user', email)

    def search(self, q: str, limit: int = 20) -> List[Dict]:
        """Search for users by name or username. Available to all authenticated users.

        Matches the query term against username, first name, and last name
        simultaneously (case-insensitive). Returns UserPublicRead — no email
        exposed. Hard-capped at 50 results.

        Use client.users.list() for admin-level field-specific filtering.

        Args:
            q: Search term (e.g. "fabrice", "ron")

        Returns:
            List[Dict]: Matching users (username, first_name, last_name, orcid)
        """
        return self._request('get', '/users/search', params={'q': q, 'limit': limit})['items']

    @_removed("use client.account.profile() instead.")
    def me(self, *args, **kwargs):
        """Removed in 4.0.0: use client.account.profile() instead."""

    @_removed("use client.account.update_profile() instead.")
    def update_me(self, *args, **kwargs):
        """Removed in 4.0.0: use client.account.update_profile() instead."""

    @_removed("use client.users.get(user_unique_id)['api_key_status'] instead.")
    def verify_api_key(self, *args, **kwargs):
        """Removed in 4.0.0: use client.users.get(user_unique_id)['api_key_status'] instead."""

    @_deprecated_parameter('user_unique_id', 'user_ref')
    def set_platform_role(self, user_ref: str, platform_role: str) -> Dict:
        """Change a human user's platform role.

        **Requires human platform-administrator permissions.** Service-account
        callers are rejected even when they hold platform_role=admin, callers
        cannot change their own role, and service-account targets return 409
        pointing at client.service_accounts.set_platform_role(). Demoting the
        last human platform administrator returns 409.

        Args:
            user_ref: Canonical user ORCID or MFID
            platform_role: One of crucible.constants.PLATFORM_ROLES
                (none, contributor, admin)

        Returns:
            Dict: Updated UserRead with platform_role and user_capabilities
        """
        if platform_role not in PLATFORM_ROLES:
            raise ValueError(
                f"platform_role must be one of: {', '.join(PLATFORM_ROLES)}.")
        return self._request(
            'patch',
            f'/users/{user_ref}/platform_role',
            json={'platform_role': platform_role},
            privilege_mode='elevated',
        )

    def list_api_keys(self, user_ref: str, state: str = 'active',
                      limit: Optional[int] = DEFAULT_LIMIT,
                      cursor: Optional[str] = None) -> ListResult:
        """List a person's API keys, never the keys themselves. Platform administrators only.

        Args:
            user_ref: Canonical user ORCID, MFID, or username
            state: 'active', or 'inactive' for expired and revoked keys.
            limit: Maximum number of keys. None fetches all.
            cursor: Continuation token from a previous result's next_cursor.

        Returns:
            ListResult[Dict]: ApiKeyInfo records, newest first.
        """
        from .account import _key_page
        return _key_page(self, f'/users/{user_ref}/apikeys', state, limit, cursor,
                         privilege_mode='elevated')

    def create_api_key(self, user_ref: str, name: str,
                       expires_at: Optional[Union[datetime, str]] = None,
                       never_expires: bool = False) -> Dict:
        """Create an API key for a person or service account. Platform administrators only.

        Their other keys keep working, so a key can be replaced without
        downtime. Needs a recent browser sign-in, not an API key (403
        hub_session_required), and Crucible API 4.2.0 or later.

        Args:
            user_ref: Canonical user ORCID, MFID, or username
            name: What the key is for (1 to 100 characters).
            expires_at: When the key stops working, at most a year away; a
                year when omitted. A datetime should be timezone-aware.
            never_expires: The key works until it is revoked; not with expires_at.

        Returns:
            Dict: ApiKeyCreated. api_key holds the key and is returned only
                here, so store it now.

        Raises:
            ValueError: Both expires_at and never_expires were given.
        """
        from .account import _key_body
        from ..models import ApiKeyCreated
        raw = self._request('post', f'/users/{user_ref}/apikeys',
                            json=_key_body(name, expires_at, never_expires),
                            retry=False, log_body=False, privilege_mode='elevated')
        return ApiKeyCreated.model_validate(raw).model_dump()

    def revoke_api_key(self, user_ref: str, key_id: int) -> None:
        """Revoke one of a person's API keys. Platform administrators only.

        Another human administrator's keys need a recent sign-in, not an API
        key (403 hub_session_required).

        Args:
            user_ref: Canonical user ORCID, MFID, or username
            key_id: The key's id from list_api_keys()

        Raises:
            HTTPError 404: The key is not one of this person's.
        """
        self._request('delete', f'/users/{user_ref}/apikeys/{key_id}',
                      privilege_mode='elevated')

    @_deprecated_parameter('user_unique_id', 'user_ref')
    def revoke_api_keys(self, user_ref: str) -> None:
        """Revoke every API key held by a user, in one atomic call. Platform administrators only.

        The user's keys stop authenticating within the API's principal-cache
        TTL. Works for human users and service accounts. To revoke one key,
        use revoke_api_key().

        Args:
            user_ref: Canonical user ORCID or MFID
        """
        self._request(
            'delete',
            f'/users/{user_ref}/apikey',
            privilege_mode='elevated',
        )

    @_removed_parameter('orcids', 'user_unique_ids')
    def resolve(self, user_unique_ids: Optional[List[str]] = None,
                usernames: Optional[List[str]] = None,
                emails: Optional[List[str]] = None) -> Dict:
        """Batch-resolve users by canonical IDs, usernames, or emails.

        Open to all authenticated users and searches every user. Built on the
        exact filters of list(), in batches of 100 values (one request per
        email). Users that match nothing are left out.

        Args:
            user_unique_ids: List of canonical user ORCIDs or MFIDs
            usernames: List of username strings
            emails: List of email strings

        Returns:
            Dict: Mapping of canonical user ID to user record.
        """
        results: Dict[str, Dict] = {}
        batches: List[Dict[str, Any]] = []
        for key, values in (('unique_id', user_unique_ids), ('username', usernames)):
            values = list(dict.fromkeys(values or []))
            batches += [{key: values[i:i + _EXACT_FILTER_MAX]}
                        for i in range(0, len(values), _EXACT_FILTER_MAX)]
        batches += [{'email': email} for email in dict.fromkeys(emails or [])]
        for batch in batches:
            for user in self.list(limit=None, **batch):
                results.setdefault(user['unique_id'], user)
        return results

    def list(self, limit: Optional[int] = DEFAULT_LIMIT, offset: int = 0,
             q: Optional[str] = None,
             search_fields: Optional[Union[str, List[str]]] = None,
             first_name: Optional[str] = None,
             last_name: Optional[str] = None,
             username: Optional[Union[str, List[str]]] = None,
             email: Optional[str] = None,
             unique_id: Optional[Union[str, List[str]]] = None,
             is_service_account: Optional[bool] = None,
             platform_role: Optional[Union[str, List[str]]] = None,
             permissive: Optional[bool] = None,
             sort: Optional[str] = None,
             direction: Optional[str] = None,
             include_total: Optional[bool] = None,
             cursor: Optional[str] = None,
             pending: bool = False,
             **kwargs: Any) -> List[Dict]:
        """List users visible to the authenticated caller.

        Platform administrators see the full directory with email and platform
        roles. Other callers see users who share an access group with them.
        Broad collection records are public-safe. Exact unique-ID, username, or
        email filters may include email when the caller is that user or a
        platform administrator.

        ``platform_role`` filtering and ``sort``/``search_fields``/``q`` on
        email are administrator only; other callers receive 403 from the API.

        Args:
            limit (int): Maximum number of results to return (default: 100)
            offset (int): Starting position in the full result set (default: 0)
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            q (str, optional): Case-insensitive substring search across the
                fields named in search_fields, or name, username, and unique_id
            search_fields (list or str, optional): Fields searched by q. One or
                more of first_name, last_name, username, unique_id, email.
                Requires q
            first_name (str, optional): First-name filter, permissive substring
                unless permissive=False
            last_name (str, optional): Last-name filter, permissive substring
                unless permissive=False
            username (str or list, optional): Exact username filter; up to 100
                values, case-insensitive. Searches every user
            email (str, optional): Exact email filter. Searches every user
            unique_id (str or list, optional): Exact ORCID or MFID filter; up to
                100 values. Searches every user
            is_service_account (bool, optional): Restrict to service accounts
                or human users
            platform_role (list or str, optional): Platform-role filter. One or
                more of none, contributor, admin. Administrator only
            permissive (bool, optional): Substring (True, default) or exact
                matching for first_name and last_name
            sort (str, optional): One of name, username, unique_id, email.
                Omitted keeps the API's last-name, first-name order
            direction (str, optional): asc (default) or desc
            include_total (bool, optional): True always computes the total,
                False omits it, None preserves the API default
            pending (bool): List only accounts waiting for approval, with
                pending_at and sign_in_methods. Platform administrators only

        Returns:
            List[Dict]: User records in the API's requested order

        Example:
            >>> users = client.users.list(limit=50)
            >>> for user in users:
            ...     print(f"{user['first_name']} {user['last_name']} ({user['unique_id']})")
        """
        if search_fields is not None and not q:
            raise ValueError("search_fields requires q.")
        if platform_role is not None:
            roles = platform_role if isinstance(platform_role, (list, tuple)) else [platform_role]
            invalid = [role for role in roles if role not in PLATFORM_ROLES]
            if invalid:
                raise ValueError(
                    f"platform_role must be one of: {', '.join(PLATFORM_ROLES)}.")
        params = {
            'q': q,
            'search_fields': _as_query_list(search_fields),
            'first_name': first_name,
            'last_name': last_name,
            'username': _as_query_list(username),
            'email': email,
            'unique_id': _as_query_list(unique_id),
            'is_service_account': is_service_account,
            'platform_role': _as_query_list(platform_role),
            'permissive': permissive,
            'sort': sort,
            'direction': direction,
            'include_total': include_total,
        }
        params = {k: v for k, v in params.items() if v is not None}
        params.update({k: v for k, v in kwargs.items() if v is not None})
        if pending:
            params['pending'] = True
            return self._paginate('/users', params, limit, offset, cursor=cursor,
                                  privilege_mode='elevated')
        return self._paginate('/users', params, limit, offset, cursor=cursor)

    def approve(self, user_ref: str) -> Dict:
        """Let in an account that waits for approval. Platform administrators only.

        Args:
            user_ref: ORCID, MFID, or username of the waiting account, as
                listed by list(pending=True)

        Returns:
            Dict: The approved UserRead

        Raises:
            HTTPError 404: No such account.
            HTTPError 409: not_pending, the account is not waiting.
        """
        return self._request('post', f'/users/{_waiting_ref(user_ref)}/approve',
                             privilege_mode='elevated')

    def reject(self, user_ref: str) -> None:
        """Delete an account that waits for approval, freeing its username and login. Platform administrators only.

        Approved accounts are never deleted.

        Args:
            user_ref: ORCID, MFID, or username of the waiting account, as
                listed by list(pending=True)

        Raises:
            HTTPError 404: No such account.
            HTTPError 409: not_pending, or still_referenced when other
                records point at the account.
        """
        self._request('post', f'/users/{_waiting_ref(user_ref)}/reject',
                      privilege_mode='elevated')

    def create(self, user: Union['User', Dict],
               project_ids: Optional[Sequence[str]] = None) -> Dict:
        """Create a human user with an ORCID or a server-assigned MFID.

        If supplied, the ORCID must be canonical. When it is omitted, the API
        generates an MFID for the user.

        **Requires admin permissions.**

        Args:
            user: User model or dict with user information.
                  Required fields: first_name, last_name, username.
                  Optional: unique_id/orcid and email.
                  If a dict, may include a 'projects' key (list of project IDs)
                  as an alternative to the project_ids parameter.
            project_ids (list, optional): Project IDs to associate with the user.

        Returns:
            Dict: Created or updated user object

        Example:
            >>> from crucible.models import User
            >>> user = User(first_name="Jane", last_name="Doe", username="jane-doe")
            >>> new_user = client.users.create(user, project_ids=["project1"])
        """
        from ..models import User
        if isinstance(user, User):
            user_data = user.model_dump(exclude_none=True, exclude={'id'})
            user_projects = project_ids or []
        else:
            user_data = dict(user)
            user_projects = user_data.pop("projects", project_ids or [])

        if user_data.get('is_service_account') is not None:
            raise ValueError(
                "is_service_account cannot be supplied when creating a human user; "
                "use client.service_accounts.create() for service accounts."
            )
        missing = [
            field for field in ('first_name', 'last_name', 'username')
            if not user_data.get(field)
        ]
        if missing:
            raise ValueError(f"Human user creation requires: {', '.join(missing)}.")
        user_data['username'] = validate_username(user_data['username'])

        # The API accepts the legacy wire alias 'orcid' for an optional unique_id.
        if 'unique_id' in user_data:
            user_data['orcid'] = user_data.pop('unique_id')
        if user_data.get('orcid') is not None and not is_orcid(user_data['orcid']):
            raise ValueError("A supplied human unique_id must be an ORCID; omit it to generate an MFID.")

        return self._request('post', "/users", json={"user_info": user_data, "project_ids": user_projects})

    @_removed("use client.datasets.list(accessible_to_user=...) instead.")
    def list_datasets(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.list(accessible_to_user=...) instead."""

    @_removed_parameter('orcid', 'user_ref')
    @_removed_parameter('dsid', 'dataset_mfid')
    def check_dataset_access(self, user_ref: str,
                             dataset_mfid: str) -> 'EffectiveResourceAccess':
        """Return a user's effective access role for a dataset.

        Inspecting another user requires platform-administrator permissions.

        Args:
            user_ref (str): User MFID, ORCID, username, or email
            dataset_mfid (str): Dataset MFID

        Returns:
            EffectiveResourceAccess: Canonical user, resource, and effective role
        """
        from ..models import EffectiveResourceAccess

        raw = self._request('get', f'/users/{user_ref}/datasets/{dataset_mfid}')
        return EffectiveResourceAccess.model_validate(raw)

    @_deprecated_parameter('user_unique_id', 'user_ref')
    @_removed_parameter('orcid', 'user_unique_id')
    def list_access_groups(self, user_ref: str) -> List[str]:
        """List access group names for a user.

        Args:
            user_ref (str): Canonical user ORCID or MFID

        Returns:
            List[str]: Access group names the user belongs to
        """
        return self._request('get', f'/users/{user_ref}/access_groups')

    @_removed("use client.projects.add_user() or client.instruments.bind_service_account() instead.")
    def add_to_access_group(self, *args, **kwargs):
        """Removed in 4.0.0: use client.projects.add_user() or client.instruments.bind_service_account() instead."""

    @_deprecated("client.users.list_projects()")
    def get_projects(self, *args, **kwargs):
        """Deprecated: use list_projects()."""
        return self.list_projects(*args, **kwargs)

    @_deprecated_parameter('user_unique_id', 'user_ref')
    @_removed_parameter('orcid', 'user_unique_id')
    def list_projects(self, user_ref: str, limit: int = DEFAULT_LIMIT,
                     offset: int = 0,
                     role: Optional[Union[str, Sequence[str]]] = None,
                     sort: Optional[str] = None,
                     direction: Optional[str] = None,
                     include_metadata: bool = False,
                     cursor: Optional[str] = None) -> List[Dict]:
        """List the projects a user is a member of, with that user's role.

        Unlike ``client.projects.list(member_ref=...)``, whose ``role`` is the
        caller's, each project's ``role`` here is the listed user's.

        Args:
            user_ref (str): Canonical user ORCID or MFID
            limit (int): Maximum number of results to return (default: 100).
                Pass None to fetch all.
            offset (int): Starting position in the full result set (default: 0)
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            role: Only projects where the user holds one of these roles,
                from crucible.constants.PROJECT_ACCESS_ROLES.
            sort: One of crucible.constants.PROJECT_SORTS.
            direction: asc or desc. Requires sort.
            include_metadata: Include each project's scientific metadata.

        Returns:
            List[Dict]: Project objects the user is a member of
        """
        roles = _as_query_list(role)
        invalid = [r for r in (roles or []) if r not in PROJECT_ACCESS_ROLES]
        if invalid:
            raise ValueError(
                f"role must be one of: {', '.join(PROJECT_ACCESS_ROLES)}.")
        params = {'include_total': False}
        if roles:
            params['role'] = roles
        if include_metadata:
            params['include_metadata'] = True
        params.update(self._ordering_params(sort, direction, sorts=PROJECT_SORTS))
        return self._paginate(f'/users/{user_ref}/projects', params, limit, offset, cursor=cursor)

    @_deprecated_parameter('user_unique_id', 'user_ref')
    @_removed_parameter('orcid', 'user_unique_id')
    def update(self, user_ref: str, **kwargs: Any) -> Dict:
        """Partially update a user record.

        **Requires admin permissions.**

        Args:
            user_ref (str): Canonical user ORCID or MFID
            **kwargs: Fields to update. Accepted: first_name, last_name,
                      email, username.

        Returns:
            Dict: Updated user object
        """
        if 'is_service_account' in kwargs:
            raise ValueError("is_service_account cannot be changed through user update.")
        return self._request('patch', f'/users/{user_ref}', json=kwargs)

    @_removed("use client.account.create_api_key() instead.")
    def get_api_key(self, *args, **kwargs):
        """Removed in 4.0.0: use client.account.create_api_key() instead."""

    @_removed("use client.projects.remove_user() or client.instruments.unbind_service_account() instead.")
    def remove_from_access_group(self, *args, **kwargs):
        """Removed in 4.0.0: use client.projects.remove_user() or client.instruments.unbind_service_account() instead."""
