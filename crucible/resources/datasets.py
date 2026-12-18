#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dataset resource operations for Crucible API.

Provides organized access to dataset-related API endpoints.
"""

import os
import logging
import requests
from datetime import date, datetime
from typing import Any, Callable, Optional, List, Dict, Sequence, Union

import mfid

# internal modules
from .base import BaseResource, ListResult
from ..errors import RemovedError
from ..utils.deprecation import removed_message
from .capabilities import (
    AccessControlMixin, InstrumentAssignmentMixin, OwnershipMixin, ProjectAssignmentMixin)
from ..constants import (
    DATASET_AFFILIATIONS, DATASET_FACET_FIELDS, DATASET_SORTS, DEFAULT_LIMIT, VISIBILITIES)
from ..utils.deprecation import _deprecated, _removed, _removed_parameter
from ..utils.identifiers import is_mfid, require_canonical_identifier
from ..models import AssociatedFile, Dataset

# upload/download
from .gcs.upload import upload_file_gcs

# set up logging
logger = logging.getLogger(__name__)

# Query parameters accepted by GET /datasets. The API rejects anything else
# with 422 extra_forbidden.
DATASET_LIST_PARAMS = frozenset({
    'accessible_to_project', 'accessible_to_user', 'affiliation',
    'anchor_mfid', 'creation_time_gte', 'creation_time_lte', 'cursor',
    'data_format', 'data_format_is_null', 'data_type', 'dataset_name',
    'direction', 'include_links', 'include_metadata', 'include_owner',
    'include_total', 'instrument_mfid', 'instrument_mfid_is_null',
    'keyword', 'limit', 'measurement',
    'measurement_is_null', 'modification_time_gte',
    'modification_time_lte', 'offset', 'owner_is_null', 'owner_ref',
    'project_id', 'project_mfid', 'project_mfid_is_null',
    'project_scope', 'public', 'sample_mfid', 'session_name',
    'session_name_is_null', 'size_gte', 'size_lte', 'sort', 'timestamp', 'mfid',
    'visibility',
})

# Query parameters accepted by GET /datasets/facets.
DATASET_FACET_PARAMS = frozenset({
    'accessible_to_project', 'accessible_to_user', 'affiliation',
    'creation_time_gte', 'creation_time_lte', 'cursor', 'data_format',
    'data_format_is_null', 'direction', 'field', 'instrument_mfid',
    'instrument_mfid_is_null', 'limit', 'measurement',
    'measurement_is_null', 'modification_time_gte',
    'modification_time_lte', 'owner_is_null', 'owner_ref', 'project_id',
    'project_mfid', 'project_mfid_is_null', 'project_scope',
    'sample_mfid', 'session_name', 'session_name_is_null', 'size_gte',
    'size_lte', 'sort', 'visibility',
})


def _reject_size_filter(params: Dict) -> None:
    if 'size' in params:
        raise RemovedError(removed_message(
            "The exact 'size' dataset filter", "pass size_gte and size_lte instead."))


def _filename_conflict(error) -> Optional[str]:
    """Return the existing file MFID from a 409 filename_exists response, else None."""
    response = getattr(error, 'response', None)
    if response is None or response.status_code != 409:
        return None
    try:
        detail = response.json().get('detail')
    except (ValueError, AttributeError):
        return None
    if isinstance(detail, dict) and detail.get('code') == 'filename_exists':
        return detail.get('file_mfid')
    return None


class DatasetOperations(ProjectAssignmentMixin, InstrumentAssignmentMixin, OwnershipMixin,
                        AccessControlMixin, BaseResource):
    """Dataset-related API operations.

    Access via: client.datasets.get(), client.datasets.list(), etc.
    """

    @staticmethod
    def _parse(raw: Dict) -> Dict:
        """Validate a raw API response dict through the Dataset Pydantic model.

        Normalises field aliases (e.g. creation_date → timestamp) and preserves
        any extra fields returned by the server (keywords, scientific_metadata, …).
        """
        from ..models import Dataset
        return Dataset.model_validate(raw).model_dump()

    @_removed_parameter('dsid', 'dataset_mfid')
    def get(self, dataset_mfid: str, include_metadata: bool = False,
            include_links: bool = False, include_owner: bool = True) -> Optional[Dict]:
        """Get a dataset by its canonical MFID.

        Args:
            dataset_mfid (str): Dataset MFID
            include_metadata (bool): Whether to include scientific metadata
            include_links (bool): Whether to include immediate parent/child/associated links
            include_owner (bool): Resolve the owner into a public-safe user object (default: True)

        Returns:
            Dict: Dataset object with optional metadata and links
        """
        return self._get_by_mfid(
            dataset_mfid,
            include_metadata=include_metadata,
            include_links=include_links,
            include_owner=include_owner,
        )

    def _get_by_mfid(self, dataset_mfid: str, include_metadata: bool = False,
                     include_links: bool = False,
                     include_owner: bool = True) -> Optional[Dict]:
        """Get a dataset through its canonical single-resource route."""
        if not is_mfid(dataset_mfid):
            raise ValueError("dataset_mfid must be an exact 26-character MFID.")
        params = {}
        if include_links:
            params['include_links'] = True
        if include_metadata:
            params['include_metadata'] = True
        if include_owner:
            params['include_owner'] = True

        raw = self._request('get', f'/datasets/{dataset_mfid}', params=params or None)
        if raw is None:
            return None
        return self._parse(require_canonical_identifier(raw, 'dataset'))


    @_removed_parameter('sample_id', 'sample_mfid')
    @_removed_parameter('owner_orcid', 'owner_ref')
    def list(self, sample_mfid: Optional[str] = None, include_metadata: bool = False,
             include_links: bool = False, include_owner: bool = False,
             limit: int = DEFAULT_LIMIT, offset: int = 0,
             accessible_to_user: Optional[Union[str, Sequence[str]]] = None,
             accessible_to_project: Optional[Union[str, Sequence[str]]] = None,
             instrument_mfid: Optional[Union[str, Sequence[str]]] = None,
             instrument_id: Optional[str] = None,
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
             **kwargs) -> List[Dict]:
        """List datasets with optional filtering and automatic pagination.

        Args:
            sample_mfid (str, optional): If provided, returns datasets for this sample
            mfid (str or list, optional): Only these dataset MFIDs (up to 100).
                Unreadable, missing, or pending-deletion MFIDs are left out.
            limit (int): Maximum total results to return (default: 100). Larger
                         requests are handled transparently by following the
                         server's keyset cursor. Pass None to fetch all matches.
            offset (int): Removed in 4.0.0; a nonzero value raises RemovedError.
                          Pass the previous result's next_cursor as cursor.
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            include_metadata (bool): Include scientific metadata in results
            include_links (bool): Include linked resources (parents, children, associated) per dataset
            include_owner (bool): Resolve the owner into a public-safe user object per dataset
            accessible_to_user: User reference or references whose effective access
                                must include every result
            accessible_to_project: Project reference or references whose direct access
                                   must include every result
            instrument_mfid: Canonical instrument MFID or MFIDs (any matches)
            instrument_id: Instrument slug (any casing), resolved to its MFID.
                May accompany a matching instrument_mfid.
            project_id: Project slug used to scope results by project relationship
            project_mfid: Canonical project MFID used to scope results by project relationship
            project_scope: Project relationship to include: assigned, shared, or all.
                           Requires project_id or project_mfid and defaults to assigned.
            sort: Explicit ordering, one of crucible.constants.DATASET_SORTS.
                  Omit to keep the legacy unique_id descending order.
            direction: Sort direction, asc or desc. Requires sort.
            visibility: Restrict results by public visibility: all, public, or private.
            affiliation: Caller relationship each result must have: 'owner',
                         'member' (reached through the caller's own grants),
                         or 'instrument' (read as a member of the dataset's
                         instrument). Accepts a single value or a sequence (OR).
            include_total: Request the exact authorization-filtered total. Omit
                           to keep the endpoint's default behavior.
            creation_time_gte: Inclusive lower creation-time bound. Accepts a
                datetime, date, or ISO 8601 string.
            creation_time_lte: Inclusive upper creation-time bound, same types.
            modification_time_gte: Inclusive lower modification-time bound,
                same types.
            modification_time_lte: Inclusive upper modification-time bound,
                same types.
            **kwargs (Any): Query parameters for filtering. Supported fields include:
                keyword, public, dataset_name, owner_ref (up to 10 owners), owner_is_null, timestamp,
                size_gte and size_lte (inclusive total file size in bytes), data_format, data_type, measurement, and session_name. Filters expect exact matches (case sensitive) except for
                keywords, which are case insensitive and match substrings. measurement,
                data_format, and session_name take a list (up to 50, any matches), and
                a field's *_is_null=True combines with its values as OR.

        Returns:
            List[Dict]: Dataset objects matching filter criteria
        """
        params = {k: v for k, v in kwargs.items() if v is not None}
        _reject_size_filter(params)
        self._apply_mfid_filter(params, mfid)
        if 'instrument_name' in params:
            raise RemovedError(removed_message(
                "Filtering datasets by instrument_name", "pass instrument_mfid or instrument_id instead."))
        selectors = self._access_selector_params(
            accessible_to_user, accessible_to_project)
        params.update(selectors)
        params.update(self._project_scope_params(
            project_id, project_mfid, project_scope))
        params.update(self._ordering_params(sort, direction, sorts=DATASET_SORTS))
        params.update(self._affiliation_params(affiliation, DATASET_AFFILIATIONS))
        params.update(self._choice_params(
            visibility=(visibility, VISIBILITIES)))
        params.update(self._time_range_params(
            creation_time_gte=creation_time_gte,
            creation_time_lte=creation_time_lte,
            modification_time_gte=modification_time_gte,
            modification_time_lte=modification_time_lte))
        if include_total is not None:
            params['include_total'] = include_total
        if sample_mfid is not None:
            params['sample_mfid'] = sample_mfid
        if instrument_mfid is not None:
            params['instrument_mfid'] = instrument_mfid
        if instrument_id is not None:
            params['instrument_id'] = instrument_id
        self._resolve_instrument_filter(params)
        if include_metadata:
            params['include_metadata'] = True
        if include_links:
            params['include_links'] = True
        if include_owner:
            params['include_owner'] = True
        if offset:
            raise RemovedError(removed_message(
                "The 'offset' argument of datasets.list()",
                "/datasets uses keyset pagination; pass the previous result's next_cursor as cursor instead."))
        self._validate_filter_params(params, DATASET_LIST_PARAMS, '/datasets')
        raw = self._paginate('/datasets', params, limit, offset, cursor=cursor)
        return ListResult.like(raw, [self._parse(d) for d in raw])

    def facets(self, field: str, limit: int = 100,
               sort: Optional[str] = None, direction: Optional[str] = None,
               cursor: Optional[str] = None,
               facet_query: Optional[str] = None, **filters) -> Dict:
        """Group datasets into value buckets with counts, without fetching records.

        Args:
            field: Field to group by, one of
                   crucible.constants.DATASET_FACET_FIELDS.
            limit: Maximum number of buckets to return (default: 100, max 1000).
            sort: Bucket ordering, one of crucible.constants.FACET_SORTS
                  (default: value).
            direction: Bucket ordering direction, asc or desc (default: asc).
            cursor: Continuation cursor from a previous response's next_cursor.
            facet_query: Case-insensitive search within the buckets' values,
                labels, and related identifiers; every word must match. Counts
                are unchanged and the null bucket is left out.
            **filters (Any): Any dataset list filter, restricting which datasets
                       contribute to the counts, including instrument_id.

        Returns:
            Dict: field, items (buckets with value, label, count, and a typed
                  owner/project/instrument reference where applicable), limit,
                  and next_cursor.
        """
        filters = {k: v for k, v in filters.items() if v is not None}
        _reject_size_filter(filters)
        self._resolve_instrument_filter(filters)
        return self._facets('/datasets/facets', field, DATASET_FACET_FIELDS,
                            DATASET_FACET_PARAMS, limit=limit, sort=sort,
                            direction=direction, cursor=cursor, filters=filters,
                            facet_query=facet_query)

    def count(self, project_id: Optional[str] = None,
              project_mfid: Optional[str] = None,
              project_scope: Optional[str] = None, **kwargs) -> int:
        """Return the total number of datasets matching the given filters without fetching items."""
        params = {k: v for k, v in kwargs.items() if v is not None}
        _reject_size_filter(params)
        self._apply_mfid_filter(params, params.pop('mfid', None))
        params.update(self._project_scope_params(
            project_id, project_mfid, project_scope))
        self._resolve_instrument_filter(params)
        self._normalize_time_filters(params)
        self._validate_filter_params(params, DATASET_LIST_PARAMS, '/datasets')
        result = self._request('get', '/datasets', params={**params, 'limit': 1})
        return result['total']

    def _resolve_instrument_filter(self, params: Dict) -> None:
        """Replace an instrument_id slug filter with its instrument_mfid in place."""
        slug = params.pop('instrument_id', None)
        if slug is None:
            return
        instrument = self._client.instruments.get(instrument_id=slug, include_owner=False)
        if not instrument:
            raise ValueError(f"Instrument '{slug}' not found.")
        mfid = instrument['unique_id']
        if params.get('instrument_mfid') not in (None, mfid):
            raise ValueError(
                f"instrument_id '{slug}' and instrument_mfid "
                f"'{params['instrument_mfid']}' identify different instruments.")
        params['instrument_mfid'] = mfid


    def create(self, dataset: Union[Dataset, Dict], scientific_metadata: Optional[Dict] = None,
               keywords: Optional[List[str]] = None,
               files: Optional[List[Union[str, AssociatedFile]]] = None,
               upload_files: bool = True,
               files_to_upload: Optional[List[str]] = None,
               ingestor: Optional[str] = None,
               verbose: bool = False,
               wait_for_ingestion_response: bool = False,
               skip_ingestion: bool = False) -> Dict:
        """Create a new dataset record with scientific metadata and keywords.

        Args:
            dataset (Dataset or dict): The dataset's fields, as a Dataset model or a
                dict validated through it. Use `owner` with
                an ORCID, MFID, username, or email to create for a
                specific owner; `owner_orcid` raises RemovedError. `project_id` and `instrument_id` accept
                human-readable IDs; `project_mfid` and `instrument_mfid` accept
                canonical MFIDs. Matching ID and MFID selectors may be supplied together.
            scientific_metadata (dict, optional): Scientific metadata
            keywords (list, optional): Keywords to associate with dataset
            files (list, optional): Files to attach. Each item is either a local
                path (str) or an AssociatedFile describing a file that lives
                elsewhere (Globus, NERSC, a shared filesystem, etc.).
                - A str path is uploaded to a Crucible store when upload_files=True (default),
                  or cataloged without upload when upload_files=False: it is
                  hashed, named by its path relative to the deepest folder
                  holding all such paths, and recorded with its absolute path
                  and storage_backend='local' (see
                  AssociatedFile.from_local_files()).
                - An AssociatedFile is always cataloged via add_remote_file() -
                  it must set storage_backend to a location label other than
                  the store types 'gcs' and 's3', since there's no local file to
                  upload from a model description.
            upload_files (bool): Whether str paths in `files` are uploaded to a store
                (default: True) or just cataloged by their local path (False).
                Only affects str items - AssociatedFile items are routed by
                their own storage_backend regardless of this flag.
            files_to_upload: Removed in 4.0.0; passing it raises RemovedError. Use `files`.
        Returns:
            Dict: created_record, scientific_metadata_record, dataset_mfid, files
                (files is the per-item result of adding each entry in `files`,
                in the same order). ``dsid`` is retained for compatibility.
        """
        if scientific_metadata is None:
            scientific_metadata = {}

        if keywords is None:
            keywords = []

        if files_to_upload is not None:
            raise RemovedError(removed_message(
                "The 'files_to_upload' keyword of datasets.create()", "use 'files' instead."))
        if files is None:
            files = []
        if not upload_files:
            local = iter(AssociatedFile.from_local_files(
                [f for f in files if not isinstance(f, AssociatedFile)]))
            files = [f if isinstance(f, AssociatedFile) else next(local) for f in files]

        if isinstance(dataset, dict):
            dataset = Dataset.model_validate(dataset)
        elif not isinstance(dataset, Dataset):
            raise TypeError(f"Expected a Dataset or a dict, got {type(dataset).__name__}.")
        dataset_details = dataset.model_dump(
            exclude={'capabilities', 'instrument', 'project'})

        if dataset_details.get('owner_orcid') is not None:
            raise RemovedError(removed_message(
                "Setting Dataset.owner_orcid when creating a dataset",
                "set Dataset.owner to an ORCID, MFID, username, or email instead."))
        self._owner_ref_body(dataset_details, 'Dataset')

        if dataset_details.get('instrument_name') is not None:
            if (dataset_details.get('instrument_id') is None
                    and dataset_details.get('instrument_mfid') is None):
                raise RemovedError(removed_message(
                    "Identifying a dataset's instrument by instrument_name",
                    "names may repeat, so set instrument_mfid or instrument_id instead."))
            # Records read from the API carry instrument_name; the ID already names the instrument.
            del dataset_details['instrument_name']

        if not dataset_details.get('unique_id'):
            dataset_details['unique_id'] = mfid.mfid()[0]

        logger.debug('Creating new dataset record...')

        clean_dataset = {k: v for k, v in dataset_details.items() if v is not None}
        new_ds_record = self._parse(self._request('post', '/datasets', json=clean_dataset))
        dataset_mfid = new_ds_record['unique_id']

        # add scientific metadata
        scimd = None
        if scientific_metadata:
            logger.debug(f'Adding scientific metadata record for {dataset_mfid}')
            scimd = self._add_first_scientific_metadata(dataset_mfid, scientific_metadata)


        # add keywords
        if keywords:
            logger.debug(f'Adding keywords to dataset {dataset_mfid}: {keywords}')
            for kw in keywords:
                self.add_keyword(dataset_mfid, kw)

        file_results = []
        for file in files:
            logger.debug(f'Adding {file} to dataset {dataset_mfid}')
            if isinstance(file, AssociatedFile):
                file_results.append(self.add_remote_file(dataset_mfid, file))
            else:
                file_results.append(self.add_file(dataset_mfid,
                                                  file,
                                                  ingestion_class=ingestor,
                                                  wait_for_ingestion_response=False,
                                                  skip_ingestion = skip_ingestion))

        if wait_for_ingestion_response and not skip_ingestion:
            pending = [r for r in file_results
                       if isinstance(r, dict) and (r.get('ingestion_request') or {}).get('id')]
            if pending:
                logger.debug(f'Waiting on {len(pending)} ingestion request(s) for {dataset_mfid}')
            for file_result in pending:
                file_result['ingestion_request'] = self._client.ingestions.wait(
                    file_result['ingestion_request']['id'])

        result = {"created_record": new_ds_record,
                  "scientific_metadata_record": scimd,
                  "dataset_mfid": dataset_mfid,
                  "files": file_results}
        return result

    @_removed_parameter('dsid', 'dataset_mfid')
    def update(self, dataset_mfid: str, **updates) -> Dict:
        """Update an existing dataset with new field values.

        'owner_orcid' and 'project_id' are no longer accepted here (422) -
        use transfer_ownership() / reassign_project() instead.

        Instrument assignment is not available through generic PATCH - use
        assign_instrument().

        Args:
            dataset_mfid (str): Dataset MFID
            **updates (Any): Fields to update (e.g., dataset_name="New Name")

        Returns:
            Dict: Updated dataset object

        Example:
            >>> client.datasets.update("my-dataset-id", dataset_name="Updated Name")
        """
        if 'public' in updates:
            raise RemovedError(removed_message(
                "The 'public' field of datasets.update()", "use set_public() or set_private() instead."))
        instrument_fields = sorted({'instrument_id', 'instrument_name'} & updates.keys())
        if instrument_fields:
            raise RemovedError(removed_message(
                f"The {' and '.join(repr(f) for f in instrument_fields)} field of datasets.update()",
                "use assign_instrument() instead."))
        response_only = {'capabilities', 'instrument', 'project'} & updates.keys()
        if response_only:
            fields = ', '.join(sorted(response_only))
            raise ValueError(f"Dataset fields are response-only: {fields}.")
        updated = None
        if updates:
            updated = self._parse(
                self._request('patch', f'/datasets/{dataset_mfid}', json=updates))
        if updated is None:
            updated = self.get(dataset_mfid)
        return updated

    @_removed_parameter('dsid', 'dataset_mfid')
    def list_files(self, dataset_mfid: str) -> List[Dict]:
        """List files attached to a dataset.

        Args:
            dataset_mfid: Dataset MFID

        Returns:
            List[Dict]: File records (mfid, filename, storage_path, storage_backend,
                access_note, size, sha256_hash, dataset_mfid, store_id). For a stored
                file (one with a store_id), storage_path is null until it has
                been ingested.
        """
        raw = self._request('get', f'/datasets/{dataset_mfid}/files')
        return [self._client.files._parse(f) for f in raw]

    def search(self, q: str, project_id: Optional[str] = None,
               limit: int = 20,
               owner_ref: Optional[Union[str, Sequence[str]]] = None) -> List[Dict]:
        """Fuzzy name search across datasets. Available to all authenticated users.

        Matches against dataset_name. Returns datasets the caller can read.
        For scientific metadata search use search_metadata().

        Args:
            q: Search term. Typo-tolerant — "pero" finds "perovskite".
            project_id: Optional project to scope results to.
            limit: Max results (default 20, max 50).
            owner_ref: Owner or owners (up to 10, any matches): unique_id,
                linked ORCID, username, or email.

        Returns:
            List[Dict]: Matching DatasetResponse records, ranked by relevance.
        """
        params = {'q': q, 'limit': limit}
        if project_id:
            params['project_id'] = project_id
        if owner_ref is not None:
            params['owner_ref'] = owner_ref
            self._owner_filters(params)
        result = self._request('get', '/datasets/search', params=params)
        raw = result.get('items', result) if isinstance(result, dict) else result
        return [self._parse(dataset) for dataset in raw]

    # Keyword Methods
    @_deprecated("client.datasets.list_keywords()")
    def get_keywords(self, *args, **kwargs):
        """Deprecated: use list_keywords()."""
        return self.list_keywords(*args, **kwargs)

    @_removed_parameter('dsid', 'dataset_mfid')
    def list_keywords(self, dataset_mfid: str,
                     limit: int = DEFAULT_LIMIT) -> List[Dict]:
        """List keywords, optionally filtered by dataset.

        Args:
            dataset_mfid (str): Dataset MFID
            limit (int): Maximum number of results to return

        Returns:
            List[Dict]: Keyword objects with keyword text and num_datasets counts
        """
        return self._request('get', f'/datasets/{dataset_mfid}/keywords')

    @_removed_parameter('dsid', 'dataset_mfid')
    def add_keyword(self, dataset_mfid: str, keyword: str) -> Dict:
        """Add a keyword to a dataset.

        Args:
            dataset_mfid (str): Dataset MFID
            keyword (str): Keyword/tag to associate with dataset

        Returns:
            Dict: Keyword object with updated usage count
        """
        return self._request(
            'post', f'/datasets/{dataset_mfid}/keywords', params={'keyword': keyword})

    # Dataset Linking Methods
    def link_sample(self, dataset_mfid: str, sample_mfid: str) -> Dict:
        """Link a sample to a dataset.

        Args:
            dataset_mfid (str): Dataset MFID
            sample_mfid (str): Sample MFID

        Returns:
            Dict: Information about the created link
        """
        return self._request('post', f"/datasets/{dataset_mfid}/samples/{sample_mfid}")

    def unlink_sample(self, dataset_mfid: str, sample_mfid: str) -> Dict:
        """Remove the link between a dataset and a sample.

        **Requires admin permissions.**

        Args:
            dataset_mfid (str): Dataset MFID
            sample_mfid (str): Sample MFID

        Returns:
            Dict: Deletion confirmation
        """
        return self._request('delete', f"/datasets/{dataset_mfid}/samples/{sample_mfid}")

    def link(self, parent_mfid: str, child_mfid: str,
             relationship_type: Optional[str] = None) -> Dict:
        """Link two datasets with a parent-child relationship.

        Args:
            parent_mfid (str): Parent dataset MFID
            child_mfid (str): Child dataset MFID
            relationship_type (str, optional): Kind of link, one of
                crucible.constants.RELATIONSHIP_TYPES. Describes the child
                relative to the parent.

        Returns:
            Dict: Information about the created link
        """
        options = ({'params': {'relationship_type': relationship_type}}
                   if relationship_type is not None else {})
        return self._request(
            'post', f"/datasets/{parent_mfid}/children/{child_mfid}", **options)

    def unlink(self, parent_mfid: str, child_mfid: str) -> Dict:
        """Remove the parent-child link between two datasets.

        Args:
            parent_mfid (str): Parent dataset MFID
            child_mfid (str): Child dataset MFID

        Returns:
            Dict: Deletion confirmation
        """
        return self._request(
            'delete', f"/datasets/{parent_mfid}/children/{child_mfid}")

    @_removed("use client.datasets.link_sample() instead.")
    def add_sample(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.link_sample() instead."""

    @_removed("use client.datasets.unlink_sample() instead.")
    def remove_sample(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.unlink_sample() instead."""

    @_removed("use client.datasets.unlink() instead.")
    def remove_child(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.unlink() instead."""

    @_removed("use client.datasets.link() instead.")
    def link_parent_child(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.link() instead."""


    @_removed_parameter('parent_dataset_id', 'parent_mfid')
    @_removed_parameter('parent_dataset_mfid', 'parent_mfid')
    def list_children(self, parent_mfid: str, limit: int = DEFAULT_LIMIT,
                      offset: int = 0, relationship_type: Optional[str] = None,
                      cursor: Optional[str] = None,
                      **kwargs) -> List[Dict]:
        """List the children of a given dataset with optional filtering.

        Args:
            parent_mfid (str): Parent dataset MFID
            limit (int): Maximum number of results to return
            offset (int): Starting position in the full result set (default: 0)
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            relationship_type (str, optional): Only return children linked with
                this kind of link, one of crucible.constants.RELATIONSHIP_TYPES.
            **kwargs (Any): Query parameters for filtering datasets

        Returns:
            List[Dict]: Children datasets
        """
        params = {k: v for k, v in kwargs.items() if v is not None}
        if relationship_type is not None:
            params['relationship_type'] = relationship_type
        raw = self._paginate(
            f"/datasets/{parent_mfid}/children", params, limit, offset, cursor=cursor)
        return ListResult.like(raw, [self._parse(dataset) for dataset in raw])

    @_removed_parameter('child_dataset_id', 'child_mfid')
    @_removed_parameter('child_dataset_mfid', 'child_mfid')
    def list_parents(self, child_mfid: str, limit: int = DEFAULT_LIMIT,
                     offset: int = 0, relationship_type: Optional[str] = None,
                     cursor: Optional[str] = None,
                     **kwargs) -> List[Dict]:
        """List the parents of a given dataset with optional filtering.

        Args:
            child_mfid (str): Child dataset MFID
            limit (int): Maximum number of results to return
            offset (int): Starting position in the full result set (default: 0)
            cursor (str, optional): Continuation token from a previous
                result's next_cursor; the listing resumes there.
            relationship_type (str, optional): Only return parents linked with
                this kind of link, one of crucible.constants.RELATIONSHIP_TYPES.
            **kwargs (Any): Query parameters for filtering datasets

        Returns:
            List[Dict]: Parent datasets
        """
        params = {k: v for k, v in kwargs.items() if v is not None}
        if relationship_type is not None:
            params['relationship_type'] = relationship_type
        raw = self._paginate(
            f"/datasets/{child_mfid}/parents", params, limit, offset, cursor=cursor)
        return ListResult.like(raw, [self._parse(dataset) for dataset in raw])

    def postprocess(self, dataset_mfid: str, pipeline: str,
                    parameters: Optional[Dict] = None,
                    idempotency_key: Optional[str] = None) -> Dict:
        """Queue a postprocessing pipeline on a dataset. Requires contributor access.

        Each call starts a new run unless it repeats an idempotency key: the
        same key, caller, and dataset return the original run, so a retried
        request cannot start a second one. Follow the run with
        client.postprocessing.get(run_id).

        Args:
            dataset_mfid (str): Dataset MFID.
            pipeline (str): Pipeline name from client.postprocessing.pipelines().
            parameters (dict, optional): Pipeline parameters, validated by the
                server against the pipeline's parameters_schema.
            idempotency_key (str, optional): Up to 128 characters identifying
                this request, e.g. f"{flow_run_id}:{pipeline}:{dataset_mfid}".

        Returns:
            Dict: The PostprocessingRun record (status "requested" for a new run).
                warnings lists what stood in the way, though the run is queued
                either way: no_live_worker (no worker offering the pipeline
                runs, so the run waits for one) or queue_deferred (the message
                queue did not take it yet; the server sends it again).

        Raises:
            HTTPError 422: Unknown pipeline (unknown_pipeline), invalid
                parameters, or a dataset or sample named in them that the
                caller cannot read (invalid_record_reference).
        """
        from ..models import PostprocessingRun

        headers = {'Idempotency-Key': idempotency_key} if idempotency_key else None
        raw = self._request(
            'post', f"/datasets/{dataset_mfid}/postprocess",
            json={'pipeline': pipeline, 'parameters': parameters or {}},
            headers=headers, retry=idempotency_key is not None)
        return PostprocessingRun(**raw).model_dump()

    @_removed("use client.datasets.postprocess(dataset_mfid, 'carrier_segmentation') instead.")
    def request_carrier_segmentation(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.postprocess(dataset_mfid, 'carrier_segmentation') instead."""

    @_removed("use client.datasets.postprocess(dataset_mfid, 'insitu_aggregation') instead.")
    def request_insitu_aggregation(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.postprocess(dataset_mfid, 'insitu_aggregation') instead."""

    @_removed("use client.datasets.postprocess(dataset_mfid, 'rga_analysis') instead.")
    def request_rga_analysis(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.postprocess(dataset_mfid, 'rga_analysis') instead."""

    @_removed("use client.datasets.postprocess(dataset_mfid, 'mosaic_stitch') instead.")
    def request_mosaic_stitch(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.postprocess(dataset_mfid, 'mosaic_stitch') instead."""

    @_deprecated("client.graphs.get()")
    def graph(self, dataset_mfid: str, recursive: bool = False,
              as_networkx: bool = False) -> Any:
        """Deprecated: use client.graphs.get(dataset_mfid, ...), which takes the same arguments."""
        return self._client.graphs.get(
            dataset_mfid, recursive=recursive, as_networkx=as_networkx)

    #%% Upload Methods

    @_removed_parameter('dsid', 'dataset_mfid')
    def add_file(self,
                 dataset_mfid: str,
                 file_path: str,
                 ingestion_class: Optional[str] = None,
                 wait_for_ingestion_response: bool = False,
                 multipart: Optional[bool] = None,
                 chunk_size_mb: Optional[int] = None,
                 max_workers: Optional[int] = None,
                 skip_ingestion: bool = False,
                 upload_protocol: Optional[str] = None,
                 progress: Optional[Callable[[str, int, int], None]] = None,
                 replace: bool = False,
                 store_id: Optional[str] = None) -> Dict:

        """Upload a file to a dataset and request ingestion.

        Args:
            dataset_mfid: Dataset MFID
            file_path: Local path to the file
            ingestion_class: Ingestion class for the worker (e.g. 'lammps', 'nexus').
                Defaults to the server-side default if omitted. With
                skip_ingestion it is recorded on the not-requested ingestion
                request.
            wait_for_ingestion_response: Block until ingestion completes. Ignored if
                skip_ingestion is True.
            multipart: Removed in 4.0.0; passing it raises RemovedError.
            chunk_size_mb: Removed in 4.0.0; passing it raises RemovedError.
            max_workers: Parts uploaded in parallel (default: the
                upload_max_workers setting).
            skip_ingestion: Upload the file without requesting ingestion. Request it
                later with client.files.request_ingestion(mfid). Also implied
                when client.request_ingestion is False.
            upload_protocol: Removed in 4.0.0; passing it raises RemovedError.
            progress: Called as progress(filename, bytes_done, total) while
                the parts upload.
            replace: If the dataset already has this filename with different
                content, replace that file's content (same MFID and filename)
                instead of raising FileExistsWithDifferentContent. Also implied
                by client.replace_existing.
            store_id: Store to upload to (see client.storage.stores()). Defaults
                to client.upload_store; when both are None the server uses the
                project's default store, then the instrument's, then its own.
                With replace, a replaced file's new content goes to this store
                too; without a store it stays in the file's current one.

        Returns:
            Dict: {'associated_file': AssociatedFileRead, 'ingestion_request': IngestionRequest}
        """
        for name, value in (('multipart', multipart), ('chunk_size_mb', chunk_size_mb),
                            ('upload_protocol', upload_protocol)):
            if value is not None:
                raise RemovedError(removed_message(
                    f"The '{name}' argument of datasets.add_file()",
                    "every upload uses signed multipart; drop it."))
        filename = os.path.basename(file_path)
        skip_ingestion = skip_ingestion or not getattr(self._client, 'request_ingestion', True)
        replace = replace or getattr(self._client, 'replace_existing', False)

        file_record, was_existing = upload_file_gcs(self._client,
                                                    dataset_mfid,
                                                    file_path,
                                                    max_workers=max_workers,
                                                    progress=progress,
                                                    replace=replace,
                                                    store_id=store_id)
        file_record = self._client.files._parse(file_record)

        stored_filename = file_record.get('filename', filename)
        file_id         = file_record.get('mfid')

        if was_existing:
            logger.info(
                f"{stored_filename} already exists in dataset {dataset_mfid}, skipping ingestion")
            return {'associated_file': file_record, 'ingestion_request': None}

        if skip_ingestion:
            ingestion_request = self._client.files._skip_ingestion(file_id, ingestion_class)
            logger.info(f"Uploaded {stored_filename} to dataset {dataset_mfid}, ingestion not requested")

        else:
            ingestion_request = self._client.files.request_ingestion(file_id, ingestion_class, wait_for_ingestion_response)

        return {'associated_file': file_record, 'ingestion_request': ingestion_request}


    @_removed_parameter('dsid', 'dataset_mfid')
    def add_remote_file(self, dataset_mfid: str, file: AssociatedFile,
                        replace: bool = False) -> Dict:
        """Register a file that lives outside Crucible's stores (Globus, NERSC,
        a shared filesystem path, etc.) without uploading it.

        Crucible only catalogs the pointer here; it never verifies the file
        exists or fetches bytes on your behalf. The filename is the file's
        identity in the dataset: repeating it with the same sha256_hash, size,
        and storage_backend returns the existing record, and any other
        difference is a 409 conflict unless ``replace`` is set.

        Args:
            dataset_mfid: Dataset MFID
            file (AssociatedFile): Must have `storage_backend` set to a location
                label other than the store types 'gcs' and 's3' (e.g. 'globus',
                'local'), `size`, and
                `sha256_hash`. `filename` must be a canonical relative POSIX
                path such as "freq_001/kpoints.json" (no leading, trailing, or
                repeated "/", no "." or ".." components); the server does not
                normalize it. `storage_path` is optional; omit it to catalog
                the file now and set its location later via
                client.files.update(mfid, storage_path=...).
                AssociatedFile.from_local_files() builds these for local files.
            replace: If the dataset already has this filename with different
                content, update that record's hash, size, location, backend,
                and access note instead of failing. Defaults to
                client.replace_existing.

        Returns:
            Dict: The created, existing, or replaced file record.

        Raises:
            HTTPError 409: ``filename_exists`` without replace, or
                ``storage_backend_class_change`` when replacing a stored file.
            HTTPError 422: The filename is not a canonical relative path, or
                ``stored_file_needs_upload`` for a store type as storage_backend.
        """
        from ..utils.io import STORE_TYPES
        if not file.storage_backend or file.storage_backend in STORE_TYPES:
            raise ValueError(
                "add_remote_file() requires storage_backend set to a location label "
                f"other than {' or '.join(map(repr, STORE_TYPES))} (e.g. 'globus'). "
                "Use add_file() to upload a local file to a Crucible store."
            )
        replace = replace or getattr(self._client, 'replace_existing', False)

        payload = file.model_dump(exclude={'mfid', 'dataset_mfid'}, exclude_none=True)
        try:
            record = self._client.files._parse(self._request(
                'post', f'/datasets/{dataset_mfid}/files', json=payload))
        except requests.exceptions.HTTPError as e:
            existing = _filename_conflict(e)
            if not (replace and existing):
                raise
            updates = {k: v for k, v in payload.items() if k != 'filename'}
            return self._client.files.update(existing, **updates)

        # A repeated filename returns the existing record without updating its location.
        if file.storage_path and record.get('storage_path') != file.storage_path:
            return self._client.files.update(record['mfid'], storage_path=file.storage_path)
        return record

    @_removed("use client.datasets.add_file instead.")
    def add_file_to_dataset(self, *args, **kwargs):
        """Removed in 4.0.0: use client.datasets.add_file instead."""


    #%% Download Methods

    @_removed_parameter('dsid', 'dataset_mfid')
    def get_download_links(self, dataset_mfid: str, disposition: Optional[str] = None) -> Dict:
        """Get signed download URLs for all ingested files in a dataset.

        Args:
            dataset_mfid: Dataset MFID
            disposition: "attachment" (the server default) to download, or
                "inline" to let a browser display the files.

        Returns:
            Dict: Mapping of file MFID → signed URL, or None for a file whose
                stored location the server will not serve. Empty dict if no
                ingested files.
        """
        params = {'disposition': disposition} if disposition else None
        try:
            return self._request('get', f"/datasets/{dataset_mfid}/download_links", params=params)
        except requests.exceptions.HTTPError as e:
            if e.response is not None:
                if e.response.status_code == 404:
                    logger.debug(
                        f"No ingested files in storage for dataset {dataset_mfid}")
                    return {}
                if e.response.status_code in (502, 503, 504):
                    logger.warning(f"Could not retrieve download links for {dataset_mfid}: "
                                   f"{e.response.status_code} {e.response.reason}.")
                    return {}
            raise

    def _fetch_files(self, dataset_mfid: str, output_dir: str,
                     overwrite_existing: bool = True,
                     include: Optional[List[str]] = None,
                     exclude: Optional[List[str]] = None) -> List[str]:
        """Download ingested files for a dataset. Returns list of downloaded paths."""
        from .gcs.download import download_dataset_files
        return download_dataset_files(
            self._client, dataset_mfid, output_dir,
            link_map=self.get_download_links(dataset_mfid),
            all_files=self.list_files(dataset_mfid),
            overwrite_existing=overwrite_existing,
            include=include, exclude=exclude,
        )

    @_removed_parameter('dsid', 'dataset_mfid')
    def download(self, dataset_mfid: str, file_name: Optional[str] = None,
                 output_dir: str = 'crucible-downloads',
                 no_files: bool = False,
                 no_record: bool = False,
                 overwrite_existing: bool = True,
                 include: Optional[List[str]] = None,
                 exclude: Optional[List[str]] = None) -> List[str]:
        """Download a dataset's files and optionally save its record as JSON.

        Args:
            dataset_mfid: Dataset MFID
            file_name: Removed in 4.0.0; raises. Use include=['pattern'] with glob syntax.
            output_dir: Directory to save files (default: 'crucible-downloads/')
            no_files: Skip file download, save record.json only.
            no_record: Skip saving record.json, just download files.
            overwrite_existing: Overwrite existing files (default: True)
            include: Glob patterns - only download matching files
            exclude: Glob patterns - skip matching files

        Returns:
            List[str]: Paths of all downloaded items (record.json + data files)
        """
        if file_name is not None:
            raise RemovedError(removed_message(
                "The 'file_name' argument of datasets.download()",
                "use include=['pattern'] with glob syntax instead."))

        os.makedirs(output_dir, exist_ok=True)
        downloaded = []

        if not no_record:
            record = self.get(dataset_mfid, include_metadata=True)
            record_dir = os.path.join(output_dir, dataset_mfid)
            os.makedirs(record_dir, exist_ok=True)
            json_path   = os.path.join(record_dir, 'record.json')
            with open(json_path, 'w') as fh:
                import json as _json
                _json.dump(record, fh, indent=2)
            logger.info(f"Saved record to {json_path}")
            downloaded.append(json_path)

        if not no_files:
            dest = os.path.join(output_dir, dataset_mfid)
            os.makedirs(dest, exist_ok=True)
            files = self._fetch_files(dataset_mfid, output_dir=dest,
                                      overwrite_existing=overwrite_existing,
                                      include=include, exclude=exclude)
            downloaded.extend(files)
            if files:
                logger.info(f"Downloaded {len(files)} file(s) to {dest}")

        return downloaded

    #%% Thumbnail Methods

    @_removed_parameter('dsid', 'dataset_mfid')
    def get_thumbnails(self, dataset_mfid: str,
                       limit: int = DEFAULT_LIMIT) -> List[Dict]:
        """Get all thumbnails for a dataset.

        The ``limit`` parameter is retained for compatibility. The API route
        is not paginated and returns every thumbnail.
        """
        return self._request('get', f'/datasets/{dataset_mfid}/thumbnails')

    @staticmethod
    def _encode_thumbnail(image):
        """Return raw base64 image data and an inferred local filename."""
        import base64
        from ..utils import data2thumbnail, is_base64

        if is_base64(image):
            if isinstance(image, bytes):
                image = image.decode('ascii')
            return image, None

        image_path = data2thumbnail(image)
        with open(image_path, 'rb') as f:
            thumbnail_b64str = base64.b64encode(f.read()).decode('utf-8')
        return thumbnail_b64str, os.path.basename(image_path)

    @_removed_parameter('dsid', 'dataset_mfid')
    def add_thumbnail(self, dataset_mfid: str, image,
                      thumbnail_name: Optional[str] = None) -> Dict:
        """Encode and add a thumbnail, returning the API thumbnail record."""
        thumbnail_b64str, inferred_name = self._encode_thumbnail(image)
        thumbnail_data = {
            'thumbnail_name': thumbnail_name or inferred_name or f"{dataset_mfid}_thumbnail",
            'thumbnail_b64str': thumbnail_b64str,
        }
        return self._request(
            'post', f'/datasets/{dataset_mfid}/thumbnails', json=thumbnail_data)

    @_removed_parameter('dsid', 'dataset_mfid')
    def update_thumbnail(self, dataset_mfid: str, thumbnail_id: int,
                         image=None, thumbnail_name: Optional[str] = None) -> Dict:
        """Rename or replace a thumbnail and return the updated API record."""
        if image is None and thumbnail_name is None:
            raise ValueError("Provide image, thumbnail_name, or both.")
        if thumbnail_name is not None and (
                not isinstance(thumbnail_name, str) or not thumbnail_name.strip()):
            raise ValueError("thumbnail_name must be a nonblank string.")

        thumbnail_data = {}
        if thumbnail_name is not None:
            thumbnail_data['thumbnail_name'] = thumbnail_name
        if image is not None:
            thumbnail_b64str, _ = self._encode_thumbnail(image)
            thumbnail_data['thumbnail_b64str'] = thumbnail_b64str

        return self._request(
            'patch',
            f'/datasets/{dataset_mfid}/thumbnails/{thumbnail_id}',
            json=thumbnail_data,
        )

    @_removed_parameter('dsid', 'dataset_mfid')
    def delete_thumbnail(self, dataset_mfid: str, thumbnail_id: int) -> Dict:
        """Delete a thumbnail from a dataset."""
        return self._request(
            'delete', f'/datasets/{dataset_mfid}/thumbnails/{thumbnail_id}')

    #%% Ingestion Methods - removed, use client.ingestions.*

    @_removed("use client.ingestions.list(dataset_mfid=..., file_mfid=...) instead.")
    def get_ingestion_requests(self, *args, **kwargs):
        """Removed in 4.0.0: use client.ingestions.list(dataset_mfid=..., file_mfid=...) instead."""

    @_removed("use client.ingestions.get(reqid) instead.")
    def get_request_status(self, *args, **kwargs):
        """Removed in 4.0.0: use client.ingestions.get(reqid) instead."""

    @_removed("use client.ingestions.update(reqid, status) instead.")
    def update_ingestion_status(self, *args, **kwargs):
        """Removed in 4.0.0: use client.ingestions.update(reqid, status) instead."""
