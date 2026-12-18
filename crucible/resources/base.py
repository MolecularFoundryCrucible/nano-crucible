#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Base resource class for Crucible API operations.

Provides shared functionality for all resource operation classes.
"""

# typing
from typing import Any, Dict, Optional, Sequence, Union

# internal modules
from ..constants import DEFAULT_LIMIT, MFID_FILTER_MAX
from ..utils.deprecation import _removed, _removed_parameter

class ListResult(list):
    """A list of records that also says whether more matches exist.

    ``has_more`` is True when the listing stopped at the requested limit
    with further matches left. ``total`` is the full match count when the
    server reported one, otherwise None. To continue, pass ``next_cursor``
    as ``cursor=`` (cursor-paged collections) or ``next_offset`` as
    ``offset=`` (offset-paged ones) to the same list method; the other is
    None. ``start`` is the offset of the first record, when known.
    """

    _META = ('has_more', 'total', 'next_cursor', 'next_offset', 'start')

    def __init__(self, items=(), has_more: bool = False, total: Optional[int] = None,
                 next_cursor: Optional[str] = None, next_offset: Optional[int] = None,
                 start: int = 0):
        super().__init__(items)
        self.has_more = has_more
        self.total = total
        self.next_cursor = next_cursor
        self.next_offset = next_offset
        self.start = start

    @classmethod
    def like(cls, source, items) -> 'ListResult':
        """Return items carrying source's list metadata, if it has any."""
        result = cls(items)
        for name in cls._META:
            if hasattr(source, name):
                setattr(result, name, getattr(source, name))
        return result


class BaseResource:
    """Base class for resource-specific operations.

    All resource classes inherit from this and get access to the
    parent client's _request method for making API calls.
    """

    def __init__(self, client):
        """
        Initialize resource operations.

        Args:
            client: Parent CrucibleClient instance
        """
        self._client = client
        self._request = client._request  # Delegate HTTP requests to main client

    @staticmethod
    def _access_selector_params(
        accessible_to_user: Optional[Union[str, Sequence[str]]] = None,
        accessible_to_project: Optional[Union[str, Sequence[str]]] = None,
    ) -> dict:
        """Build repeated typed access-selector query parameters."""
        def normalize(value, name):
            if value is None:
                return []
            values = [value] if isinstance(value, str) else list(value)
            if any(not isinstance(item, str) or not item for item in values):
                raise ValueError(f"{name} values must be non-empty strings")
            return values

        users = normalize(accessible_to_user, 'accessible_to_user')
        projects = normalize(accessible_to_project, 'accessible_to_project')
        if len(users) + len(projects) > 10:
            raise ValueError("At most 10 access selectors may be supplied")

        params = {}
        if users:
            params['accessible_to_user'] = users
        if projects:
            params['accessible_to_project'] = projects
        return params

    @staticmethod
    def _project_scope_params(
        project_id: Optional[str] = None,
        project_mfid: Optional[str] = None,
        project_scope: Optional[str] = None,
    ) -> dict:
        from ..constants import PROJECT_SCOPES
        from ..utils.identifiers import is_mfid

        if project_scope is not None and project_id is None and project_mfid is None:
            raise ValueError("project_scope requires project_id or project_mfid.")
        if project_scope is not None and project_scope not in PROJECT_SCOPES:
            raise ValueError(
                f"project_scope must be one of: {', '.join(PROJECT_SCOPES)}.")
        if project_id is not None and (
                not isinstance(project_id, str) or not project_id):
            raise ValueError("project_id must be a non-empty string.")
        if project_mfid is not None and not is_mfid(project_mfid):
            raise ValueError("project_mfid must be an exact 26-character MFID.")

        params = {}
        if project_id is not None:
            params['project_id'] = project_id
        if project_mfid is not None:
            params['project_mfid'] = project_mfid
        if project_scope is not None:
            params['project_scope'] = project_scope
        return params

    @staticmethod
    def _ordering_params(sort: Optional[str] = None,
                         direction: Optional[str] = None,
                         sorts=None) -> dict:
        """Build validated sort and direction query parameters.

        The API returns 422 for a direction without a sort, so that pairing is
        rejected locally.
        """
        from ..constants import RESOURCE_SORTS, SORT_DIRECTIONS

        sorts = RESOURCE_SORTS if sorts is None else sorts
        if direction is not None and sort is None:
            raise ValueError("direction requires sort.")
        if sort is not None and sort not in sorts:
            raise ValueError(f"sort must be one of: {', '.join(sorts)}.")
        if direction is not None and direction not in SORT_DIRECTIONS:
            raise ValueError(
                f"direction must be one of: {', '.join(SORT_DIRECTIONS)}.")

        params = {}
        if sort is not None:
            params['sort'] = sort
        if direction is not None:
            params['direction'] = direction
        return params

    _TIME_BOUNDS = ('creation_time_gte', 'creation_time_lte',
                    'modification_time_gte', 'modification_time_lte')

    @staticmethod
    def _time_range_params(**bounds) -> dict:
        """Normalize time bounds into timezone-aware ISO 8601 query parameters.

        The API requires an explicit offset. A bare date covers the whole day,
        so it starts at midnight for a ``_gte``/``_after`` bound and ends at
        the last microsecond for a ``_lte``/``_before`` bound. A datetime
        without a timezone is taken as UTC.
        """
        from datetime import date, datetime, time, timezone

        params = {}
        for name, value in bounds.items():
            if value is None:
                continue
            if isinstance(value, str) and value:
                text = value.strip()
                try:
                    if len(text) == 10:
                        value = date.fromisoformat(text)
                    else:
                        if text[-1] in 'Zz':
                            text = text[:-1] + '+00:00'
                        value = datetime.fromisoformat(text)
                except ValueError:
                    params[name] = value
                    continue
            if isinstance(value, datetime):
                if value.tzinfo is None:
                    value = value.replace(tzinfo=timezone.utc)
                params[name] = value.isoformat()
            elif isinstance(value, date):
                bound = time.max if name.endswith(('_lte', '_before')) else time.min
                params[name] = datetime.combine(
                    value, bound, tzinfo=timezone.utc).isoformat()
            else:
                raise ValueError(
                    f"{name} must be a datetime, date, or non-empty ISO 8601 string.")
        return params

    def _normalize_time_filters(self, params: dict) -> None:
        """Apply _time_range_params to any time bounds already in params."""
        params.update(self._time_range_params(
            **{k: params.pop(k) for k in self._TIME_BOUNDS if k in params}))

    @staticmethod
    def _apply_mfid_filter(params: dict, mfid=None) -> None:
        """Set the repeatable mfid filter in place, mapping the deprecated unique_id filter to it."""
        legacy = params.pop('unique_id', None)
        if legacy is not None:
            from ..errors import RemovedError
            from ..utils.deprecation import removed_message
            raise RemovedError(removed_message("The 'unique_id' list filter", "use 'mfid' instead."))
        if mfid is not None:
            values = [mfid] if isinstance(mfid, str) else list(mfid)
            if not 1 <= len(values) <= MFID_FILTER_MAX:
                raise ValueError(f"mfid takes 1 to {MFID_FILTER_MAX} values.")
            params['mfid'] = values

    @staticmethod
    def _choice_params(**choices) -> dict:
        """Validate single-choice query parameters against their allowed values.

        Each keyword maps to a ``(value, allowed)`` pair. ``None`` values are
        omitted so the server default applies.
        """
        params = {}
        for name, (value, allowed) in choices.items():
            if value is None:
                continue
            if value not in allowed:
                raise ValueError(
                    f"{name} must be one of: {', '.join(allowed)}.")
            params[name] = value
        return params

    @staticmethod
    def _affiliation_params(affiliation, allowed=None) -> dict:
        """Build the repeated affiliation query parameter."""
        from ..constants import AFFILIATIONS

        allowed = allowed or AFFILIATIONS
        if affiliation is None:
            return {}
        values = [affiliation] if isinstance(affiliation, str) else list(affiliation)
        if not values:
            return {}
        if len(values) > 5:
            raise ValueError("At most 5 affiliation values may be supplied")
        for value in values:
            if value not in allowed:
                raise ValueError(
                    f"affiliation values must be one of: {', '.join(allowed)}.")
        return {'affiliation': values}

    def _facets(self, endpoint: str, field: str, fields, allowed,
                limit: int = 100, sort: Optional[str] = None,
                direction: Optional[str] = None,
                cursor: Optional[str] = None,
                filters: Optional[dict] = None,
                facet_query: Optional[str] = None) -> dict:
        """Fetch one page of facet buckets for a grouping field."""
        from ..constants import FACET_SORTS, SORT_DIRECTIONS
        from ..models import FacetResponse

        if field not in fields:
            raise ValueError(f"field must be one of: {', '.join(fields)}.")

        params = {k: v for k, v in (filters or {}).items() if v is not None}
        self._normalize_time_filters(params)
        params['field'] = field
        params['limit'] = limit
        # Unlike the list endpoints, facets carry their own sort default and
        # accept a direction on its own.
        params.update(self._choice_params(
            sort=(sort, FACET_SORTS), direction=(direction, SORT_DIRECTIONS)))
        if cursor is not None:
            params['cursor'] = cursor
        if facet_query is not None:
            params['facet_query'] = facet_query
        self._validate_filter_params(params, allowed | {'facet_query'}, endpoint)

        raw = self._request('get', endpoint, params=params)
        return FacetResponse.model_validate(raw).model_dump()

    def _resource_mfid(self, reference: str) -> str:
        """Return the MFID for a reference to this resource type.

        Datasets and samples are addressed only by MFID. Projects and
        instruments override this to also resolve their slugs.
        """
        return reference

    @staticmethod
    def _owner_ref_body(details: dict, label: str) -> dict:
        """Send a create body's owner as owner_ref, the API's name for it."""
        owner = details.pop('owner', None)
        if owner is None:
            return details
        if not isinstance(owner, str):
            raise ValueError(f"{label}.owner must be a string identifier on create.")
        if details.get('owner_ref') not in (None, owner):
            raise ValueError(f"Pass {label}.owner or owner_ref, not both.")
        details['owner_ref'] = owner
        return details

    @staticmethod
    def _owner_filters(params: dict) -> dict:
        """Rename deprecated owner filters in place and check owner_ref."""
        import warnings
        from ..constants import OWNER_REF_MAX

        for old, new in (('owner_id', 'owner_ref'), ('owner_id_is_null', 'owner_is_null')):
            if old in params:
                warnings.warn(f"The '{old}' filter is deprecated; use '{new}' instead.",
                              DeprecationWarning, stacklevel=4)
                value = params.pop(old)
                if params.get(new) not in (None, value):
                    raise ValueError(f"Pass '{new}' or '{old}', not both.")
                params[new] = value
        refs = params.get('owner_ref')
        if refs is not None and not isinstance(refs, str):
            refs = list(refs)
            if not refs or len(refs) > OWNER_REF_MAX:
                raise ValueError(f"owner_ref takes 1 to {OWNER_REF_MAX} values.")
            params['owner_ref'] = refs
        return params

    @staticmethod
    def _validate_filter_params(params: dict, allowed, endpoint: str) -> dict:
        """Reject query parameters the endpoint does not accept.

        The API rejects unknown query parameters with 422 extra_forbidden, so
        catching them here turns an opaque server error into a local one that
        names the offending key.

        Args:
            params: Query parameters about to be sent.
            allowed: Container of accepted parameter names.
            endpoint: API path, used in the error message.

        Returns:
            dict: The same params, unchanged, when every key is accepted.

        Raises:
            ValueError: If any key is not accepted by the endpoint.
        """
        BaseResource._owner_filters(params)
        unknown = [key for key in params if key not in allowed]
        if not unknown:
            return params

        import difflib
        details = []
        for key in sorted(unknown):
            close = difflib.get_close_matches(key, sorted(allowed), n=3)
            if close:
                details.append(f"{key!r} (did you mean {', '.join(repr(c) for c in close)}?)")
            else:
                details.append(repr(key))
        raise ValueError(
            f"{endpoint} does not accept these filters: {'; '.join(details)}. "
            f"Accepted filters: {', '.join(sorted(allowed))}."
        )

    def _paginate(self, endpoint: str, params: dict,
                  limit: Optional[int] = DEFAULT_LIMIT, offset: int = 0,
                  privilege_mode: Optional[str] = None,
                  cursor: Optional[str] = None,
                  page_max: Optional[int] = None) -> 'ListResult':
        """Fetch all matching records from a paginated envelope endpoint.

        Supports both pagination styles transparently, detected from the first
        response:

        * Keyset (cursor) pagination: the response carries a non-null
          'next_cursor' token, or no 'total' to page by; pages are followed
          sequentially until the cursor is exhausted.
        * Offset pagination: the first response carries 'total' and a null or
          absent 'next_cursor'; remaining pages are fetched in parallel by
          offset.

        Args:
            endpoint: API path (e.g. '/datasets')
            params:   Query parameters (must NOT include 'limit', 'offset', or 'cursor')
            limit:    Maximum number of records to return. Pass None to fetch all.
            offset:   Starting position in the full result set, for endpoints that
                      still page by offset; keyset endpoints use cursor.
            privilege_mode: Per-call privilege mode applied to every page.
            cursor:   Continuation token from a previous ListResult.next_cursor;
                      the listing resumes there instead of at offset.
            page_max: Largest page the endpoint accepts, when below API_PAGE_MAX.

        Returns:
            list: Raw item dicts, up to limit items (or all items if limit is None)

        Raises:
            ValueError: If limit is negative
        """
        from concurrent.futures import ThreadPoolExecutor
        from ..constants import API_PAGE_MAX
        page_cap = API_PAGE_MAX if page_max is None else min(API_PAGE_MAX, page_max)

        if limit is not None and limit < 0:
            raise ValueError("limit must be non-negative or None")
        if limit == 0:
            return ListResult()

        # Passed through only when set, so callers that never ask for a mode
        # keep emitting the exact same request as before.
        mode = {} if privilege_mode is None else {'privilege_mode': privilege_mode}

        page_size = page_cap if limit is None else min(page_cap, limit)
        first_params = {**params, 'limit': page_size}
        if cursor:
            first_params['cursor'] = cursor
        elif offset:
            first_params['offset'] = offset
        first = self._request('get', endpoint, params=first_params, **mode)
        items = list(first['items'])

        if cursor or first.get('next_cursor') or first.get('total') is None:
            cursor = first.get('next_cursor')
            while cursor and (limit is None or len(items) < limit):
                request_limit = (
                    page_cap if limit is None
                    else min(page_cap, limit - len(items))
                )
                resp = self._request('get', endpoint,
                                     params={**params, 'limit': request_limit,
                                             'cursor': cursor}, **mode)
                page = list(resp['items'])
                if not page:
                    break
                items.extend(page)
                cursor = resp.get('next_cursor')
            items = items if limit is None else items[:limit]
            return ListResult(items, has_more=bool(cursor), total=first.get('total'),
                              next_cursor=cursor or None)

        total = first['total']
        need = total - offset if limit is None else min(total - offset, limit)
        has_more = offset + need < total
        next_offset = offset + need if has_more else None
        if len(items) >= need:
            return ListResult(items[:need], has_more=has_more, total=total,
                              next_offset=next_offset, start=offset)

        remaining_offsets = range(offset + page_size, offset + need, page_cap)

        def _fetch(off):
            request_limit = min(page_cap, offset + need - off)
            r = self._request('get', endpoint,
                              params={**params, 'limit': request_limit, 'offset': off},
                              **mode)
            return r['items']

        with ThreadPoolExecutor(max_workers=min(len(remaining_offsets), 8)) as pool:
            for page in pool.map(_fetch, remaining_offsets):
                items.extend(page)

        return ListResult(items[:need], has_more=has_more, total=total,
                          next_offset=next_offset, start=offset)

    def search_metadata(self, q: str, limit: int = 20,
                        owner_ref: Optional[Union[str, Sequence[str]]] = None) -> list:
        """Full-text search across scientific metadata of all accessible resources.

        Results are ranked by relevance (rank field) and include resource_type, name,
        owner_orcid, creation_time, modification_time, and scientific_metadata.
        Resources with pending or approved deletion requests are excluded.

        Args:
            q: Plain-text search query (English-language stemmed).
            limit: Max results to return (default 20, max 50).
            owner_ref: Owner or owners (up to 10, any matches): unique_id,
                linked ORCID, username, or email.

        Returns:
            List of result dicts with unique_id, resource_type, name, owner_orcid,
            creation_time, modification_time, rank, and scientific_metadata.
        """
        params: Dict[str, Any] = {"q": q, "limit": limit}
        if owner_ref is not None:
            params['owner_ref'] = owner_ref
            self._owner_filters(params)
        resp = self._request('get', '/resources/metadata/search', params=params)
        if isinstance(resp, dict) and 'items' in resp:
            return resp['items']
        return resp or []

    @_removed("use search_metadata() instead.")
    def search_scientific_metadata(self, *args, **kwargs):
        """Removed in 4.0.0: use search_metadata() instead."""

    def _metadata_request(self, request, etag: Optional[str] = None) -> dict:
        from requests.structures import CaseInsensitiveDict
        headers: CaseInsensitiveDict = CaseInsensitiveDict()
        raw = request(response_headers=headers, headers={'If-Match': etag} if etag else None)
        return {**raw, 'etag': headers.get('ETag')}

    @_removed_parameter('resource_id', 'resource_mfid')
    def get_scientific_metadata(self, resource_mfid: str) -> dict:
        """Get scientific metadata for a resource.

        Returns:
            dict: {'unique_id': str, 'scientific_metadata': dict, 'etag': str}.
                Pass etag to update_scientific_metadata() or
                replace_scientific_metadata() to refuse the write if the
                metadata changed since.
        """
        return self._metadata_request(lambda **kw: self._request(
            'get', f'/resources/{self._resource_mfid(resource_mfid)}/metadata', **kw))

    @_removed_parameter('resource_id', 'resource_mfid')
    def replace_scientific_metadata(self, resource_mfid: str, metadata: dict,
                                    etag: Optional[str] = None) -> dict:
        """Replace a resource's scientific metadata with a new document. Requires editor access.

        Args:
            etag: The etag from get_scientific_metadata(); the write is then
                refused with 412 etag_mismatch if the metadata changed since.

        Returns:
            dict: As get_scientific_metadata(), after the write.
        """
        return self._metadata_request(lambda **kw: self._request(
            'post', f'/resources/{self._resource_mfid(resource_mfid)}/metadata',
            json=metadata, params={'overwrite': True}, **kw), etag)

    def _add_first_scientific_metadata(self, resource_ref: str, metadata: dict) -> dict:
        """Attach metadata to a record this client just created.

        POST without overwrite needs only CREATE, so it works when the caller
        created the record for someone else; a merging PATCH needs EDIT.
        """
        return self._request(
            'post', f'/resources/{self._resource_mfid(resource_ref)}/metadata', json=metadata)

    @_removed_parameter('resource_id', 'resource_mfid')
    def update_scientific_metadata(self, resource_mfid: str, metadata: dict,
                                   overwrite: bool = False, etag: Optional[str] = None) -> dict:
        """Merge into, or replace, a resource's scientific metadata. Requires editor access.

        A merge combines objects key by key at every depth, so nested keys not
        named are kept. Any other value, a list or None included, replaces the
        stored value; None stores null and does not remove the key. To remove
        keys, replace the whole document with overwrite=True.

        Args:
            metadata: The keys to merge, or the whole document with overwrite=True.
            overwrite: If True, replace all metadata (POST); if False, merge (PATCH).
            etag: The etag from get_scientific_metadata(); the write is then
                refused with 412 etag_mismatch if the metadata changed since.

        Returns:
            dict: As get_scientific_metadata(), after the write.
        """
        if overwrite:
            return self.replace_scientific_metadata(resource_mfid, metadata, etag=etag)
        return self._metadata_request(lambda **kw: self._request(
            'patch', f'/resources/{self._resource_mfid(resource_mfid)}/metadata',
            json=metadata, **kw), etag)
