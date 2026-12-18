#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sample resource operations for Crucible API.

Provides organized access to sample-related API endpoints.
"""

from datetime import date, datetime
import logging
from typing import Any, Optional, List, Dict, Sequence, Union
from ..models import Sample
from .base import BaseResource, ListResult
from .capabilities import AccessControlMixin, OwnershipMixin, ProjectAssignmentMixin
from ..constants import DEFAULT_LIMIT, SAMPLE_FACET_FIELDS, SAMPLE_SORTS, VISIBILITIES
from ..utils.deprecation import _deprecated, _removed, _removed_parameter
from ..utils.identifiers import is_mfid, require_canonical_identifier

logger = logging.getLogger(__name__)

# Query parameters accepted by GET /samples. The API rejects anything else
# with 422 extra_forbidden.
SAMPLE_LIST_PARAMS = frozenset({
    'accessible_to_project', 'accessible_to_user', 'affiliation',
    'anchor_mfid', 'creation_time_gte', 'creation_time_lte', 'cursor',
    'dataset_mfid', 'description', 'direction',
    'include_links', 'include_metadata', 'include_owner', 'include_total',
    'limit', 'modification_time_gte', 'modification_time_lte', 'offset',
    'owner_is_null', 'owner_ref', 'project_id',
    'project_mfid', 'project_mfid_is_null', 'project_scope', 'public',
    'sample_name', 'sample_type', 'sample_type_is_null', 'sort',
    'timestamp', 'mfid', 'visibility',
})

# Query parameters accepted by GET /samples/facets.
SAMPLE_FACET_PARAMS = frozenset({
    'accessible_to_project', 'accessible_to_user', 'affiliation',
    'creation_time_gte', 'creation_time_lte', 'cursor', 'dataset_mfid',
    'direction', 'field', 'limit', 'modification_time_gte',
    'modification_time_lte', 'owner_is_null', 'owner_ref', 'project_id',
    'project_mfid', 'project_mfid_is_null', 'project_scope',
    'sample_type', 'sample_type_is_null', 'sort', 'visibility',
})


class SampleOperations(ProjectAssignmentMixin, OwnershipMixin, AccessControlMixin, BaseResource):
    """Sample-related API operations.

    Access via: client.samples.get(), client.samples.list(), etc.
    """

    @staticmethod
    def _parse(raw: Dict) -> Dict:
        """Validate a raw API response dict through the Sample Pydantic model.

        Normalises field aliases (e.g. date_created → timestamp) and preserves
        any extra fields returned by the server (datasets, keywords, …).
        """
        from ..models import Sample
        return Sample.model_validate(raw).model_dump()

    @_removed_parameter('sample_id', 'sample_mfid')
    def get(self, sample_mfid: str, include_links: bool = False,
            include_metadata: bool = False, include_owner: bool = True,
            include_datasets: bool = False) -> Optional[Dict]:
        """Get a sample by its canonical MFID.

        Args:
            sample_mfid (str): Sample MFID
            include_links (bool): Whether to include immediate parent/child/associated links
            include_metadata (bool): Whether to include scientific metadata
            include_owner (bool): Resolve the owner into a public-safe user object (default: True)
            include_datasets (bool): Also embed the linked dataset records (default: False).
                Deprecated by the API: use include_links, or
                client.datasets.list(sample_mfid=...).

        Returns:
            Dict: Sample information with optional links and metadata
        """
        if include_datasets:
            import warnings
            warnings.warn(
                "include_datasets is deprecated by the Crucible API; use include_links=True, "
                "or client.datasets.list(sample_mfid=...) for the linked datasets.",
                DeprecationWarning, stacklevel=2)
        return self._get_by_mfid(
            sample_mfid,
            include_links=include_links,
            include_metadata=include_metadata,
            include_owner=include_owner,
            include_datasets=include_datasets,
        )

    def _get_by_mfid(self, sample_mfid: str, include_links: bool = False,
                     include_metadata: bool = False,
                     include_owner: bool = True,
                     include_datasets: bool = False) -> Optional[Dict]:
        """Get a sample through its canonical single-resource route."""
        if not is_mfid(sample_mfid):
            raise ValueError("sample_mfid must be an exact 26-character MFID.")
        params = {}
        if include_links:
            params['include_links'] = True
        if include_metadata:
            params['include_metadata'] = True
        if include_owner:
            params['include_owner'] = True
        if include_datasets:
            params['include_datasets'] = True
        raw = self._request('get', f"/samples/{sample_mfid}", params=params)
        if raw is None:
            return None
        return self._parse(require_canonical_identifier(raw, 'sample'))

    @_removed_parameter('dataset_id', 'dataset_mfid')
    @_removed_parameter('parent_id', 'parent_mfid')
    @_removed_parameter('parent_sample_mfid', 'parent_mfid')
    @_removed_parameter('owner_orcid', 'owner_ref')
    @_removed_parameter('include_datasets', 'include_links')
    def list(self, dataset_mfid: Optional[str] = None,
             parent_mfid: Optional[str] = None,
             include_metadata: bool = False, include_links: bool = False,
             include_owner: bool = False, limit: int = DEFAULT_LIMIT,
             offset: int = 0,
             accessible_to_user: Optional[Union[str, Sequence[str]]] = None,
             accessible_to_project: Optional[Union[str, Sequence[str]]] = None,
             project_id: Optional[str] = None,
             project_mfid: Optional[str] = None,
             project_scope: Optional[str] = None,
             sort: Optional[str] = None,
             direction: Optional[str] = None,
             visibility: Optional[str] = None,
             affiliation: Optional[Union[str, Sequence[str]]] = None,
             include_total: Optional[bool] = None,
             creation_time_gte: Optional[Union[str, date, datetime]] = None,
             creation_time_lte: Optional[Union[str, date, datetime]] = None,
             modification_time_gte: Optional[Union[str, date, datetime]] = None,
             modification_time_lte: Optional[Union[str, date, datetime]] = None,
             cursor: Optional[str] = None,
             mfid: Optional[Union[str, Sequence[str]]] = None,
             **kwargs: Any) -> List[Dict]:
        """List samples with optional filtering and automatic pagination.

        Args:
            mfid (str or list, optional): Only these sample MFIDs (up to 100).
                Unreadable, missing, or pending-deletion MFIDs are left out.
            dataset_mfid (str, optional): Get samples linked to this dataset MFID
            parent_mfid (str, optional): Get child samples from this parent MFID
            include_metadata (bool): Include scientific metadata in results
            include_links (bool): Include linked resources (parents, children, associated) per sample
            include_owner (bool): Resolve the owner into a public-safe user object per sample
            limit (int): Maximum total results to return (default: 100). Larger
                         requests are handled transparently by following the
                         server's keyset cursor. Pass None to fetch all matches.
            offset (int): Only for the parent-child sub-listing; a nonzero value
                          on the /samples collection raises RemovedError (use cursor).
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            accessible_to_user: User reference or references whose effective access
                                must include every result
            accessible_to_project: Project reference or references whose direct access
                                   must include every result
            project_id: Project slug used to scope results by project relationship
            project_mfid: Canonical project MFID used to scope results by project relationship
            project_scope: Project relationship to include: assigned, shared, or all.
                           Requires project_id or project_mfid and defaults to assigned.
            sort: Explicit ordering, one of crucible.constants.SAMPLE_SORTS.
                  Omit to keep the legacy unique_id descending order.
            direction: Sort direction, asc or desc. Requires sort.
            visibility: Restrict results by public visibility: all, public, or private.
            affiliation: Caller relationship each result must have: 'owner',
                         or 'member' (reached through the caller's own
                         grants). Accepts a single value or a sequence (OR).
            include_total: Request the exact authorization-filtered total. Omit
                           to keep the endpoint's default behavior.
            creation_time_gte: Inclusive lower creation-time bound. Accepts a
                datetime, date, or ISO 8601 string.
            creation_time_lte: Inclusive upper creation-time bound, same types.
            modification_time_gte: Inclusive lower modification-time bound,
                same types.
            modification_time_lte: Inclusive upper modification-time bound,
                same types.
            **kwargs: Query parameters for filtering samples

        Returns:
            List[Dict]: Sample information
        """
        params = {k: v for k, v in kwargs.items() if v is not None}
        selectors = self._access_selector_params(
            accessible_to_user, accessible_to_project)
        if parent_mfid and selectors:
            raise ValueError("Access selectors are supported only by the top-level sample list")
        project_params = self._project_scope_params(
            project_id, project_mfid, project_scope)
        if parent_mfid and dataset_mfid is None and project_params:
            raise ValueError("Project scope is supported only by the top-level sample list")
        collection_params = {}
        self._apply_mfid_filter(params, mfid)
        if 'mfid' in params:
            collection_params['mfid'] = params.pop('mfid')
        collection_params.update(self._ordering_params(sort, direction, sorts=SAMPLE_SORTS))
        from ..constants import SAMPLE_AFFILIATIONS
        collection_params.update(self._affiliation_params(affiliation, SAMPLE_AFFILIATIONS))
        collection_params.update(self._choice_params(
            visibility=(visibility, VISIBILITIES)))
        collection_params.update(self._time_range_params(
            creation_time_gte=creation_time_gte,
            creation_time_lte=creation_time_lte,
            modification_time_gte=modification_time_gte,
            modification_time_lte=modification_time_lte))
        if include_total is not None:
            collection_params['include_total'] = include_total
        if parent_mfid and dataset_mfid is None and collection_params:
            raise ValueError(
                "Ordering, visibility, affiliation, time, and mfid filters are "
                "supported only by the top-level sample list")
        params.update(selectors)
        params.update(project_params)
        params.update(collection_params)
        if dataset_mfid is not None:
            params['dataset_mfid'] = dataset_mfid
        if include_metadata:
            params['include_metadata'] = True
        if include_links:
            params['include_links'] = True
        if include_owner:
            params['include_owner'] = True
        if parent_mfid and dataset_mfid is None:
            endpoint = f"/samples/{parent_mfid}/children"
        else:
            endpoint = "/samples"
            self._validate_filter_params(params, SAMPLE_LIST_PARAMS, endpoint)
            if offset:
                from ..errors import RemovedError
                from ..utils.deprecation import removed_message
                raise RemovedError(removed_message(
                    "The 'offset' argument of samples.list()",
                    "/samples uses keyset pagination; pass the previous result's next_cursor as cursor instead."))
        raw = self._paginate(endpoint, params, limit, offset, cursor=cursor)
        return ListResult.like(raw, [self._parse(s) for s in raw])

    def facets(self, field: str, limit: int = 100,
               sort: Optional[str] = None, direction: Optional[str] = None,
               cursor: Optional[str] = None,
               facet_query: Optional[str] = None, **filters) -> Dict:
        """Group samples into value buckets with counts, without fetching records.

        Args:
            field: Field to group by, one of
                   crucible.constants.SAMPLE_FACET_FIELDS.
            limit: Maximum number of buckets to return (default: 100, max 1000).
            sort: Bucket ordering, one of crucible.constants.FACET_SORTS
                  (default: value).
            direction: Bucket ordering direction, asc or desc (default: asc).
            cursor: Continuation cursor from a previous response's next_cursor.
            facet_query: Case-insensitive search within the buckets' values,
                labels, and related identifiers; every word must match. Counts
                are unchanged and the null bucket is left out.
            **filters (Any): Any sample list filter, restricting which samples
                       contribute to the counts.

        Returns:
            Dict: field, items (buckets with value, label, count, and a typed
                  owner/project reference where applicable), limit, and
                  next_cursor.
        """
        return self._facets('/samples/facets', field, SAMPLE_FACET_FIELDS,
                            SAMPLE_FACET_PARAMS, limit=limit, sort=sort,
                            direction=direction, cursor=cursor, filters=filters,
                            facet_query=facet_query)

    def count(self, project_id: Optional[str] = None,
              project_mfid: Optional[str] = None,
              project_scope: Optional[str] = None, **kwargs) -> int:
        """Return the total number of samples matching the given filters without fetching items."""
        params = {k: v for k, v in kwargs.items() if v is not None}
        self._apply_mfid_filter(params, params.pop('mfid', None))
        params.update(self._project_scope_params(
            project_id, project_mfid, project_scope))
        self._normalize_time_filters(params)
        self._validate_filter_params(params, SAMPLE_LIST_PARAMS, '/samples')
        result = self._request('get', '/samples', params={**params, 'limit': 1})
        return result['total']

    @_removed_parameter('sample_id', 'child_mfid')
    @_removed_parameter('sample_mfid', 'child_mfid')
    def list_parents(self, child_mfid: str, limit: int = DEFAULT_LIMIT,
                     offset: int = 0, relationship_type: Optional[str] = None,
                     cursor: Optional[str] = None,
                     **kwargs: Any) -> List[Dict]:
        """List the parents of a given sample with optional filtering.

        Args:
            child_mfid (str): Child sample MFID
            limit (int): Maximum number of results to return (default: 100)
            offset (int): Starting position in the full result set (default: 0)
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            relationship_type (str, optional): Only return parents linked with
                this kind of link, one of crucible.constants.RELATIONSHIP_TYPES.
            **kwargs: Query parameters for filtering samples

        Returns:
            List[Dict]: Parent samples
        """
        params = {k: v for k, v in kwargs.items() if v is not None}
        if relationship_type is not None:
            params['relationship_type'] = relationship_type
        return self._paginate(f"/samples/{child_mfid}/parents", params, limit, offset, cursor=cursor)

    @_removed_parameter('sample_id', 'parent_mfid')
    @_removed_parameter('sample_mfid', 'parent_mfid')
    def list_children(self, parent_mfid: str, limit: int = DEFAULT_LIMIT,
                      offset: int = 0, relationship_type: Optional[str] = None,
                      cursor: Optional[str] = None,
                      **kwargs: Any) -> List[Dict]:
        """List the children of a given sample with optional filtering.

        Args:
            parent_mfid (str): Parent sample MFID
            limit (int): Maximum number of results to return (default: 100)
            offset (int): Starting position in the full result set (default: 0)
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            relationship_type (str, optional): Only return children linked with
                this kind of link, one of crucible.constants.RELATIONSHIP_TYPES.
            **kwargs: Query parameters for filtering samples

        Returns:
            List[Dict]: Children samples
        """
        params = {k: v for k, v in kwargs.items() if v is not None}
        if relationship_type is not None:
            params['relationship_type'] = relationship_type
        return self._paginate(f"/samples/{parent_mfid}/children", params, limit, offset, cursor=cursor)

    def create(self, sample: Optional[Union[Sample, Dict]] = None,
               scientific_metadata: Optional[Dict] = None,
               parents: Optional[List[Dict]] = None,
               children: Optional[List[Dict]] = None,
               **kwargs) -> Dict:
        """Create a new sample record.

        Args:
            sample (Sample or dict): The sample's fields, as a Sample model or a dict
                validated through it. Use
                `owner` with an ORCID, MFID, username, or email to
                create for a specific owner; `owner_orcid` raises RemovedError. `project_id`
                accepts the human-readable ID and `project_mfid` accepts the canonical
                MFID. Matching selectors may be supplied together.
            scientific_metadata (dict, optional): Scientific metadata to attach after creation.
            parents (list, optional): Parent samples to link ({unique_id: ...}).
            children (list, optional): Child samples to link ({unique_id: ...}).

        Returns:
            Dict: Created sample record.
        """
        from ..errors import RemovedError
        from ..utils.deprecation import removed_message

        if kwargs:
            raise RemovedError(removed_message(
                "Passing keyword arguments to samples.create()",
                "pass the fields as a Sample or a dict instead: samples.create(Sample(...))."))
        if isinstance(sample, dict):
            sample = Sample.model_validate(sample)
        elif not isinstance(sample, Sample):
            if sample is None:
                raise ValueError("Pass the sample's fields: samples.create(Sample(...)) or a dict.")
            raise TypeError(f"Expected a Sample or a dict, got {type(sample).__name__}.")

        sample_info = {
            k: v for k, v in sample.model_dump(
                exclude={'capabilities', 'project'}).items()
            if v is not None
        }

        if sample_info.get('owner_orcid') is not None:
            raise RemovedError(removed_message(
                "Setting Sample.owner_orcid when creating a sample",
                "set Sample.owner to an ORCID, MFID, username, or email instead."))
        self._owner_ref_body(sample_info, 'Sample')

        new_samp = self._parse(
            self._request('post', "/samples", json=sample_info))
        sample_mfid = new_samp['unique_id']

        for p in parents or []:
            self._request('post', f"/samples/{p['unique_id']}/children/{sample_mfid}")
        for chd in children or []:
            self._request('post', f"/samples/{sample_mfid}/children/{chd['unique_id']}")

        if scientific_metadata:
            self._add_first_scientific_metadata(sample_mfid, scientific_metadata)

        return new_samp

    @_removed_parameter('unique_id', 'sample_mfid')
    def update(self, sample_mfid: str, sample_name: Optional[str] = None,
               description: Optional[str] = None, timestamp: Optional[str] = None,
               *, sample_type: Optional[str] = None,
               parents: Optional[List[Dict]] = None,
               children: Optional[List[Dict]] = None,
               **removed) -> Dict:
        """Update an existing sample.

        Args:
            sample_mfid (str): Sample MFID
            sample_name (str, optional): Human-readable sample name
            sample_type (str, optional): Category of sample (for filtering)
            description (str, optional): Sample description
            timestamp (str, optional): User-defined timestamp
            parents (List[Dict], optional): Parent samples to link
            children (List[Dict], optional): Child samples to link

        Returns:
            Dict: Updated sample object
        """
        if removed:
            from ..errors import RemovedError
            from ..utils.deprecation import removed_message
            replacements = {
                'owner_orcid': 'use client.samples.transfer_ownership() instead.',
                'owner_id': 'use client.samples.transfer_ownership() instead.',
                'owner_user_id': 'use client.samples.transfer_ownership() instead.',
                'project_id': 'use client.samples.reassign_project() instead.',
                'public': 'use set_public() or set_private() instead.',
                'date_created': 'creation_time is assigned by the server; drop it.',
                'creation_date': 'creation_time is assigned by the server; drop it.',
            }
            name = next(iter(removed))
            if name not in replacements:
                raise TypeError(f"samples.update() got an unexpected keyword argument '{name}'")
            raise RemovedError(removed_message(f"The '{name}' argument of samples.update()",
                                               replacements[name]))

        sample_info = {
            "sample_name": sample_name,
            "sample_type": sample_type,
            "description": description,
            "timestamp": timestamp,
        }

        sample_info = {k: v for k, v in sample_info.items() if v is not None}

        if sample_info:
            upd_samp = self._request('patch', f"/samples/{sample_mfid}", json=sample_info)
        else:
            upd_samp = self.get(sample_mfid)

        for p in parents or []:
            parent_sample_mfid = p['unique_id']
            child_sample_mfid = upd_samp['unique_id']
            self._request(
                'post', f"/samples/{parent_sample_mfid}/children/{child_sample_mfid}")

        for chd in children or []:
            parent_sample_mfid = upd_samp['unique_id']
            child_sample_mfid = chd['unique_id']
            self._request(
                'post', f"/samples/{parent_sample_mfid}/children/{child_sample_mfid}")

        return upd_samp

    def link_dataset(self, sample_mfid: str, dataset_mfid: str) -> Dict:
        """Link a dataset to this sample.

        Delegates to DatasetOperations.link_sample.

        Args:
            sample_mfid (str): Sample MFID
            dataset_mfid (str): Dataset MFID

        Returns:
            Dict: Information about the created link
        """
        return self._client.datasets.link_sample(dataset_mfid, sample_mfid)

    def unlink_dataset(self, sample_mfid: str, dataset_mfid: str) -> Dict:
        """Remove the link between a sample and a dataset.

        **Requires admin permissions.**

        Args:
            sample_mfid (str): Sample MFID
            dataset_mfid (str): Dataset MFID

        Returns:
            Dict: Deletion confirmation
        """
        return self._client.datasets.unlink_sample(dataset_mfid, sample_mfid)

    @_removed("use client.samples.link_dataset() instead.")
    def add_dataset(self, *args, **kwargs):
        """Removed in 4.0.0: use client.samples.link_dataset() instead."""

    @_removed("use client.samples.unlink_dataset() instead.")
    def remove_dataset(self, *args, **kwargs):
        """Removed in 4.0.0: use client.samples.unlink_dataset() instead."""

    @_removed("use client.samples.link_dataset() instead.")
    def add_to_dataset(self, *args, **kwargs):
        """Removed in 4.0.0: use client.samples.link_dataset() instead."""

    @_removed("use client.samples.unlink_dataset() instead.")
    def remove_from_dataset(self, *args, **kwargs):
        """Removed in 4.0.0: use client.samples.unlink_dataset() instead."""

    @_removed("use client.samples.unlink() instead.")
    def remove_child(self, *args, **kwargs):
        """Removed in 4.0.0: use client.samples.unlink() instead."""

    @_removed_parameter('parent_id', 'parent_mfid')
    @_removed_parameter('parent_sample_mfid', 'parent_mfid')
    @_removed_parameter('child_id', 'child_mfid')
    @_removed_parameter('child_sample_mfid', 'child_mfid')
    def link(self, parent_mfid: str, child_mfid: str,
             relationship_type: Optional[str] = None) -> Dict:
        """Link two samples with a parent-child relationship.

        Args:
            parent_mfid (str): Parent sample MFID
            child_mfid (str): Child sample MFID
            relationship_type (str, optional): Kind of link, one of
                crucible.constants.RELATIONSHIP_TYPES. Describes the child
                relative to the parent, so 'is_part_of' reads "child
                is_part_of parent". Omit to leave the kind unspecified; on a
                link that already exists, omitting it preserves the type
                already stored rather than clearing it.

        Returns:
            Dict: Created link object
        """
        # Send the parameter only when the caller set it: the server treats a
        # supplied relationship_type as an overwrite, so an unconditional
        # param would clear the stored type on a re-link that just meant
        # "make sure this link exists".
        extra = ({'params': {'relationship_type': relationship_type}}
                 if relationship_type is not None else {})
        return self._request(
            'post', f"/samples/{parent_mfid}/children/{child_mfid}", **extra)

    def unlink(self, parent_mfid: str, child_mfid: str) -> Dict:
        """Remove the parent-child link between two samples.

        Args:
            parent_mfid (str): Parent sample MFID
            child_mfid (str): Child sample MFID

        Returns:
            Dict: Deletion confirmation
        """
        return self._request(
            'delete', f"/samples/{parent_mfid}/children/{child_mfid}")

    def search(self, q: str, project_id: Optional[str] = None,
               limit: int = 20,
               owner_ref: Optional[Union[str, Sequence[str]]] = None) -> List[Dict]:
        """Fuzzy name search across samples. Available to all authenticated users.

        Matches against sample_name. Returns samples the caller can read.
        For scientific metadata search use search_metadata().

        Args:
            q: Search term. Typo-tolerant.
            project_id: Optional project to scope results to.
            limit: Max results (default 20, max 50).
            owner_ref: Owner or owners (up to 10, any matches): unique_id,
                linked ORCID, username, or email.

        Returns:
            List[Dict]: Matching SampleResponse records, ranked by relevance.
        """
        params = {'q': q, 'limit': limit}
        if project_id:
            params['project_id'] = project_id
        if owner_ref is not None:
            params['owner_ref'] = owner_ref
            self._owner_filters(params)
        result = self._request('get', '/samples/search', params=params)
        return result.get('items', result) if isinstance(result, dict) else result

    @_removed_parameter('sample_id', 'sample_mfid')
    @_deprecated("client.graphs.get()")
    def graph(self, sample_mfid: str, recursive: bool = False,
              as_networkx: bool = False) -> Any:
        """Deprecated: use client.graphs.get(sample_mfid, ...), which takes the same arguments."""
        return self._client.graphs.get(
            sample_mfid, recursive=recursive, as_networkx=as_networkx)

    @_removed_parameter('sample_id', 'sample_mfid')
    def download(self, sample_mfid: str,
                 output_dir: str = 'crucible-downloads') -> List[str]:
        """Save the sample record as record.json.

        Args:
            sample_mfid: Sample MFID
            output_dir: Directory to save the record (default: 'crucible-downloads/')

        Returns:
            List[str]: Path to the saved record.json
        """
        import json as _json
        import os

        record = self.get(sample_mfid, include_metadata=True)
        record_dir = os.path.join(output_dir, sample_mfid)
        os.makedirs(record_dir, exist_ok=True)
        json_path  = os.path.join(record_dir, 'record.json')
        with open(json_path, 'w') as fh:
            _json.dump(record, fh, indent=2)
        logger.info(f"Saved record to {json_path}")
        return [json_path]
