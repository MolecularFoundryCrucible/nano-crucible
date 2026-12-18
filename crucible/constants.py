#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Package-wide constants for the Crucible API client.
"""

DEFAULT_LIMIT = 100   # default page size for list requests
API_PAGE_MAX  = 1000  # server hard cap per request
API_KEY_PAGE_MAX = 200  # cap on the API key list routes
MFID_FILTER_MAX = 100  # values per repeatable mfid filter
OWNER_REF_MAX = 10  # values per repeatable owner_ref filter

PROJECT_MEMBER_ROLES = ('viewer', 'contributor', 'editor', 'admin')
PROJECT_ACCESS_ROLES = ('viewer', 'contributor', 'editor', 'admin', 'owner')  # member_role filter; grants cannot assign owner
PROJECT_SCOPES = ('assigned', 'shared', 'all')

# Ordering options. RESOURCE_SORTS are those datasets and samples share.
RESOURCE_SORTS = ('created', 'updated', 'name', 'unique_id', 'project', 'owner')
DATASET_SORTS = ('created', 'updated', 'name', 'unique_id', 'measurement', 'session',
                 'data_format', 'project', 'instrument', 'owner', 'size')
SAMPLE_SORTS = ('created', 'updated', 'name', 'unique_id', 'sample_type', 'project', 'owner')
SORT_DIRECTIONS = ('asc', 'desc')
PROJECT_SORTS = ('project_id', 'title', 'created', 'updated', 'activity', 'lead', 'role')
INSTRUMENT_SORTS = ('instrument_id', 'name', 'created', 'updated', 'activity', 'location',
                    'owner', 'status')
VISIBILITIES = ('all', 'public', 'private')
AFFILIATIONS = ('owner',)
DATASET_AFFILIATIONS = ('owner', 'member', 'instrument')
SAMPLE_AFFILIATIONS = ('owner', 'member')
INSTRUMENT_AFFILIATIONS = ('owner', 'maintainer', 'member')
INSTRUMENT_STATUSES = ('active', 'maintenance', 'decommissioned')

# Facet grouping fields and bucket ordering.
DATASET_FACET_FIELDS = ('session', 'measurement', 'data_format', 'owner',
                        'instrument', 'project')
SAMPLE_FACET_FIELDS = ('sample_type', 'owner', 'project')
INSTRUMENT_FACET_FIELDS = ('instrument_type', 'location', 'manufacturer', 'owner', 'status')
PROJECT_FACET_FIELDS = ('lead', 'role')
FACET_SORTS = ('value', 'label', 'count')

# Deletion workflow scoping and ordering.
DELETION_REQUEST_SCOPES = ('accessible', 'submitted', 'reviewable')
DELETION_REQUEST_SORTS = ('request_time', 'resource_name', 'project_id',
                          'requester_name', 'status')
DELETION_AUDIT_SCOPES = ('all', 'submitted')

# Join request workflow.
JOIN_REQUEST_STATUSES = ('pending', 'approved', 'rejected', 'withdrawn')
JOIN_REQUEST_SCOPES = ('accessible', 'submitted', 'reviewable')
JOIN_REQUEST_SORTS = ('request_time', 'review_time', 'status', 'project',
                      'requester_name')
JOIN_REQUEST_FACET_FIELDS = ('status', 'project', 'requester')

# Postprocessing run states.
POSTPROCESSING_RUN_STATUSES = ('requested', 'running', 'completed', 'failed')

# Platform-wide roles a human user or service account may hold.
PLATFORM_ROLES = ('none', 'contributor', 'admin')
API_KEY_STATES = ('active', 'inactive')

# Values for the Crucible-Privilege-Mode request header.
PRIVILEGE_MODES = ('normal', 'elevated')

# None sends no header and the server decides: elevated for an administrator's
# API key, normal for a sign-in and for everyone else. Sending 'elevated'
# explicitly would instead be rejected with a 403 for ineligible callers.
DEFAULT_PRIVILEGE_MODE = None

# Kinds of parent/child link between two datasets, or between two samples.
# Oriented child-relative-to-parent: 'is_part_of' reads "child is_part_of
# parent". A link may also carry no type at all. Client-side completion list;
# the server is authoritative for what it currently accepts.
RELATIONSHIP_TYPES = ('is_derived_from', 'is_part_of')

# GCS bucket that dataset file storage_path values are prefixed with.
GCS_BUCKET_PREFIX = 'mf-storage-prod/'

# Multipart upload defaults (tuned via benchmarking — see testing/tune_results.jsonl)
UPLOAD_MAX_WORKERS   = 8    # concurrent upload threads

AVAILABLE_INGESTORS = [
    'AFMIngestor',
    'ApiUploadIngestor',
    'BcfIngestor',
    'BerkeleyEmdIngestor',
    'BioGlowIngestor',
    'CLHyperspecIngestor',
    'CLSyncRasterScanIngestor',
    'CanonCaptureScopeFoundryH5Ingestor',
    'CziIngestor',
    'DigitalMicrographIngestor',
    'EmiIngestor',
    'H5Ingestor',
    'HyperspecScopeFoundryH5Ingestor',
    'HyperspecSweepScopeFoundryH5Ingestor',
    'ImageIngestor',
    'InSituPlIngestor',
    'InorganicXRDIngestor',
    'NirvanaMultiPosLineScanIngestor',
    'NirvanaMultiPosSpecRunIngestor',
    'PtychographyH5Ingestor',
    'QSpleemARRESEKIngestor',
    'QSpleemARRESMMIngestor',
    'QSpleemDepositionMonitorIngestor',
    'QSpleemImageIngestor',
    'QSpleemSPLEEMImageIngestor',
    'QSpleemSVRampIngestor',
    'QSpleemSVRampSpinIngestor',
    'RgaTeyBatchIngestor',
    'ScopeFoundryH5Ingestor',
    'SerIngestor',
    'SimpleTiledImageScopeFoundryH5Ingestor',
    'SingleSpecScopeFoundryH5Ingestor',
    'SpinbotCameraCaptureIngestor',
    'SpinbotPhotoRunIngestor',
    'SpinbotSpecLineIngestor',
    'SpinbotSpecRunIngestor',
    'ToupcamLiveScopeFoundryH5Ingestor',
    'VeloxEmdIngestor',
]
