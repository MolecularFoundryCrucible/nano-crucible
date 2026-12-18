#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pydantic models for Crucible API request and response objects.
"""

from pydantic import AliasChoices, AliasPath, BaseModel, ConfigDict, Field
from typing import Dict, List, Literal, Optional, Union

# Base model

class CrucibleResource(BaseModel):
    """Shared fields common to all Crucible resources."""

    unique_id: Optional[str] = None
    public: Optional[bool] = False
    creation_time: Optional[str] = None
    modification_time: Optional[str] = None
    resource_type: Optional[str] = None
    scientific_metadata: Optional[Dict] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, extra='allow')


# Models

class PublicUser(BaseModel):
    """Public-safe user record embedded in resource responses."""

    unique_id: str
    username: Optional[str] = None
    first_name: str
    last_name: str

    model_config = ConfigDict(from_attributes=True, extra='allow')


class ResourceCapabilities(BaseModel):
    """Caller-specific actions available for an exact resource response."""

    can_edit: bool
    can_manage_access: bool
    can_change_status: bool
    can_transfer: bool
    max_grant_role: Optional[Literal['viewer', 'contributor', 'editor', 'admin']] = None
    can_view_access: Optional[bool] = None
    can_delete: Optional[bool] = None
    can_request_deletion: Optional[bool] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class EntryCapabilities(BaseModel):
    """What the caller may do to one access entry or group member.

    can_remove: the matching DELETE would succeed. can_change_role: a role
    change would succeed for at least one other role, listed in
    assignable_roles. All are false for callers who can only view access.
    """

    can_remove: Optional[bool] = None
    can_change_role: Optional[bool] = None
    assignable_roles: List[str] = []

    model_config = ConfigDict(from_attributes=True, extra='allow')


class AccountCapabilities(BaseModel):
    """Account-level actions the caller may take, from /account/profile.

    A flag is None when the server did not report it, in which case callers
    should let the API decide rather than refuse.
    """

    can_manage_service_accounts: Optional[bool] = None
    can_manage_users: Optional[bool] = None
    can_create_project: Optional[bool] = None
    can_register_instrument: Optional[bool] = None
    can_create_sample: Optional[bool] = None
    can_create_dataset: Optional[bool] = None
    can_create_for_others: Optional[bool] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class AccountAuthorization(BaseModel):
    """The caller's platform role and privilege mode, from /account/profile."""

    platform_role: Optional[str] = None
    effective_privilege_mode: Optional[Literal['normal', 'elevated']] = None
    can_elevate: bool = False

    model_config = ConfigDict(from_attributes=True, extra='allow')


class InstrumentReference(BaseModel):
    """Lightweight instrument identity embedded in dataset responses."""

    unique_id: str
    instrument_id: Optional[str] = None
    instrument_name: str

    model_config = ConfigDict(from_attributes=True, extra='allow')


class ProjectReference(BaseModel):
    """Lightweight project identity embedded in dataset responses."""

    unique_id: str
    project_id: str
    title: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class Sample(CrucibleResource):
    sample_name: Optional[str] = None
    sample_type: Optional[str] = None
    owner_orcid: Optional[str] = None
    owner: Optional[Union[str, PublicUser]] = None
    project_id: Optional[str] = None
    project_mfid: Optional[str] = Field(
        default=None, validation_alias=AliasChoices('project_mfid', AliasPath('project', 'unique_id')))
    project: Optional[ProjectReference] = None
    project_relation: Optional[Literal['assigned', 'shared']] = None
    description: Optional[str] = None
    timestamp: Optional[str] = None
    datasets: Optional[List[Dict]] = None
    deletion_request: Optional[Dict] = None
    links: Optional[List[Dict]] = None
    capabilities: Optional[ResourceCapabilities] = None


class Dataset(CrucibleResource):
    dataset_name: Optional[str] = None
    owner_orcid: Optional[str] = None
    owner: Optional[Union[str, PublicUser]] = None
    project_id: Optional[str] = None
    project_mfid: Optional[str] = Field(
        default=None, validation_alias=AliasChoices('project_mfid', AliasPath('project', 'unique_id')))
    instrument_name: Optional[str] = None
    instrument_id: Optional[str] = None
    instrument_mfid: Optional[str] = Field(
        default=None, validation_alias=AliasChoices('instrument_mfid', AliasPath('instrument', 'unique_id')))
    instrument: Optional[InstrumentReference] = None
    project: Optional[ProjectReference] = None
    project_relation: Optional[Literal['assigned', 'shared']] = None
    measurement: Optional[str] = None
    data_type: Optional[str] = None
    session_name: Optional[str] = None
    data_format: Optional[str] = None
    size: Optional[int] = None
    timestamp: Optional[str] = None
    deletion_request: Optional[Dict] = None
    links: Optional[List[Dict]] = None
    capabilities: Optional[ResourceCapabilities] = None


class Instrument(CrucibleResource):
    instrument_id: Optional[str] = None
    instrument_name: Optional[str] = None
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    owner_orcid: Optional[str] = None
    owner: Optional[Union[str, PublicUser]] = None
    location: Optional[str] = None
    description: Optional[str] = None
    instrument_type: Optional[str] = None
    other_id: Optional[str] = None
    other_id_source: Optional[str] = None
    status: Optional[str] = None
    capabilities: Optional[ResourceCapabilities] = None
    members: Optional[List['ProjectMember']] = None


class Project(BaseModel):
    project_id: str
    organization: str
    unique_id: Optional[str] = None
    owner: Optional[Union[str, PublicUser]] = None
    lead: Optional[Dict] = None
    project_lead: Optional[str] = None
    project_lead_orcid: Optional[str] = None
    project_lead_email: Optional[str] = None
    project_lead_username: Optional[str] = None
    status: Optional[str] = None
    title: Optional[str] = None
    scientific_metadata: Optional[Dict] = None
    creation_time: Optional[str] = None
    modification_time: Optional[str] = None
    members: Optional[List['ProjectMember']] = None
    capabilities: Optional[ResourceCapabilities] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class User(BaseModel):
    unique_id: Optional[str] = None
    username: Optional[str] = None
    orcid: Optional[str] = None
    orcid_verified: Optional[bool] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    is_service_account: Optional[bool] = None
    pending_at: Optional[str] = None
    sign_in_methods: Optional[List[str]] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ProjectMember(User):
    '''A project member's profile plus their standing role in the project.'''

    role: str
    capabilities: Optional[EntryCapabilities] = None


class AccessGrant(BaseModel):
    '''One principal's access to a resource (GET/PUT /resources/{mfid}/access/...).'''

    principal_id: str
    # str too, so a principal type added by a newer API does not fail the whole listing.
    principal_type: Union[Literal[
        'user', 'service_account', 'project', 'instrument', 'instrument_members',
        'public', 'system', 'unknown'
    ], str]
    permission: Literal['viewer', 'contributor', 'editor', 'admin', 'owner']
    # The {kind} of set_access()/revoke_access(); None for public access and
    # grants that follow instrument assignment or system configuration.
    kind: Optional[Union[Literal['users', 'projects'], str]] = None
    slug: Optional[str] = None
    display_name: Optional[str] = None
    capabilities: Optional[EntryCapabilities] = None

    model_config = ConfigDict(from_attributes=True)


class EffectiveResourceAccess(BaseModel):
    '''A user's effective permission on one resource.'''

    resource_mfid: str
    user_id: str
    effective_access: Literal[
        'none', 'viewer', 'contributor', 'editor', 'admin', 'owner', 'platform_admin'
    ]

    model_config = ConfigDict(from_attributes=True)


class OwnershipTransfer(BaseModel):
    '''Result of POST /resources/{mfid}/transfer_ownership.'''

    resource_mfid: Optional[str] = None
    resource_id: Optional[str] = None
    previous_owner: Optional[User] = None
    new_owner: User

    model_config = ConfigDict(from_attributes=True)


class ProjectReassignment(BaseModel):
    '''Result of POST /resources/{mfid}/project.'''

    resource_id: str
    previous_project_id: Optional[str] = None
    new_project_id: str
    resource_mfid: Optional[str] = None
    previous_project_mfid: Optional[str] = None
    new_project_mfid: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class InstrumentAssignment(BaseModel):
    '''Result of PUT /datasets/{dataset_mfid}/instrument.

    previous_instrument_name is the dataset's old instrument_name label. For
    datasets whose name never named a registered instrument, it is the only
    record of what was there, since previous_instrument is None for those.
    '''

    dataset_mfid: str
    previous_instrument: Optional[InstrumentReference] = None
    previous_instrument_name: Optional[str] = None
    instrument: InstrumentReference

    model_config = ConfigDict(from_attributes=True)


class AssociatedFile(BaseModel):
    '''A file attached to a dataset.'''

    mfid: Optional[str] = None
    dataset_mfid: Optional[str] = None
    filename: Optional[str] = None
    storage_path: Optional[str] = None
    storage_backend: Optional[str] = 'gcs'
    access_note: Optional[str] = None
    size: Optional[int] = None
    sha256_hash: Optional[str] = None
    store_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, extra='allow')

    @classmethod
    def from_local_files(cls, paths: List[str], storage_backend: str = 'local',
                         access_note: Optional[str] = None) -> List['AssociatedFile']:
        '''Build catalog-only records for local files, hashing each one.

        Each filename is the file's path relative to the deepest directory
        containing all of them, so files sharing a basename in different
        folders keep distinct names. storage_path is the absolute path.

        Raises:
            FileNotFoundError: A path is not an existing file.
        '''
        import os
        from pathlib import Path
        from .utils.io import hash_file

        resolved = [Path(p).resolve() for p in paths]
        for path in resolved:
            if not path.is_file():
                raise FileNotFoundError(f"Not a file: {path}")
        if not resolved:
            return []
        root = Path(os.path.commonpath([p.parent for p in resolved]))
        return [
            cls(filename=path.relative_to(root).as_posix(),
                storage_path=str(path),
                storage_backend=storage_backend,
                access_note=access_note,
                size=path.stat().st_size,
                sha256_hash=hash_file(str(path))[0])
            for path in resolved
        ]


class ServiceAccountKeyStatus(BaseModel):
    '''Issue and expiry state of a service account's current API key.'''

    created_at: Optional[str] = None
    expires_at: Optional[str] = None
    valid: Optional[bool] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class ApiKeyInfo(BaseModel):
    '''One of a person's API keys, without the key itself.'''

    id: Optional[int] = None
    name: Optional[str] = None
    last4: Optional[str] = None
    status: Optional[str] = None
    created_at: Optional[str] = None
    last_used_at: Optional[str] = None
    expires_at: Optional[str] = None
    revoked_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class ApiKeyCreated(ApiKeyInfo):
    '''A new API key. api_key is returned only once, at creation.'''

    api_key: Optional[str] = None


class ServiceAccountAdmin(BaseModel):
    '''A service account as seen by an administrator, with role and key state.'''

    unique_id: Optional[str] = None
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    is_service_account: Optional[bool] = True
    platform_role: Optional[str] = None
    api_key_status: Optional[ServiceAccountKeyStatus] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class FacetBucket(BaseModel):
    '''One grouped value and its count from a facet response.

    Owner, project, and instrument facets also carry a typed reference object
    under the matching key, preserved by extra='allow'.
    '''

    value: Optional[str] = None
    label: Optional[str] = None
    count: Optional[int] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class FacetResponse(BaseModel):
    '''A page of facet buckets for one grouping field.'''

    field: Optional[str] = None
    items: List[FacetBucket] = []
    limit: Optional[int] = None
    next_cursor: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class DeletionRequestCapabilities(BaseModel):
    '''What the calling user may do with a deletion request.'''

    can_review: Optional[bool] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class DeletionRequest(BaseModel):
    '''A pending or resolved request to delete a resource.'''

    id: Optional[int] = None
    resource_type: Optional[str] = None
    resource_id: Optional[str] = None
    resource_name: Optional[str] = None
    project_id: Optional[str] = None
    project_mfid: Optional[str] = None
    requester_id: Optional[str] = None
    requester: Optional[Dict] = None
    reason: Optional[str] = None
    status: Optional[str] = None          # "pending" | "approved" | "rejected"
    request_time: Optional[str] = None
    review_time: Optional[str] = None
    reviewer_id: Optional[str] = None
    reviewer: Optional[Dict] = None
    reviewer_notes: Optional[str] = None
    capabilities: Optional[DeletionRequestCapabilities] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, extra='allow')


class JoinRequestCapabilities(BaseModel):
    '''What the calling user may do with a join request.'''

    can_review: Optional[bool] = None
    can_withdraw: Optional[bool] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class JoinRequest(BaseModel):
    '''A pending or closed request to join a project.'''

    id: Optional[int] = None
    status: Optional[str] = None          # "pending" | "approved" | "rejected" | "withdrawn"
    project_mfid: Optional[str] = None
    project: Optional[Dict] = None        # {unique_id, project_id, title}; None if the project is gone
    requester_id: Optional[str] = None
    requester: Optional[Dict] = None
    reason: Optional[str] = None
    request_time: Optional[str] = None
    reviewer_id: Optional[str] = None
    reviewer: Optional[Dict] = None
    review_time: Optional[str] = None
    reviewer_notes: Optional[str] = None
    granted_role: Optional[str] = None
    capabilities: Optional[JoinRequestCapabilities] = None
    group_name: Optional[str] = None      # server alias of project.project_id, deprecated by the API

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, extra='allow')


class Store(BaseModel):
    '''A store the server can keep uploaded files in.'''

    id: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    default: bool = False

    model_config = ConfigDict(from_attributes=True, extra='allow')


class DeletedFile(BaseModel):
    '''A deleted file whose content is kept and can be restored until restorable_until.'''

    file_mfid: str
    dataset_mfid: Optional[str] = None
    filename: Optional[str] = None
    size: Optional[int] = None
    sha256_hash: Optional[str] = None
    store_id: Optional[str] = None
    deleted_at: Optional[str] = None
    restorable_until: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class Pipeline(BaseModel):
    '''A postprocessing pipeline that can run on a dataset.'''

    name: Optional[str] = None
    description: Optional[str] = None
    parameters_schema: Optional[Dict] = None
    deployments: Optional[List[str]] = None
    running: Optional[bool] = None
    last_seen_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, extra='allow')


class PostprocessingRun(BaseModel):
    '''One run of a postprocessing pipeline on a dataset.'''

    run_id: Optional[int] = None
    dataset_mfid: Optional[str] = None
    pipeline: Optional[str] = None
    parameters: Optional[Dict] = None
    status: Optional[str] = None          # "requested" | "running" | "completed" | "failed"
    error: Optional[str] = None
    requested_by: Optional[str] = None
    requested_at: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    published_at: Optional[str] = None
    parameters_schema_hash: Optional[str] = None
    warnings: Optional[List[Dict]] = None  # [{code: "no_live_worker" | "queue_deferred", message}]

    model_config = ConfigDict(from_attributes=True, extra='allow')


class ResourceSearchResult(BaseModel):
    """A single result from search_metadata() (GET /resources/metadata/search).

    Returned by client.datasets.search_metadata(), client.samples.search_metadata(), etc.
    Results are ranked by relevance and may span datasets, samples, and instruments.
    """

    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    name: Optional[str] = None
    owner_orcid: Optional[str] = None
    creation_time: Optional[str] = None
    modification_time: Optional[str] = None
    rank: Optional[float] = None
    scientific_metadata: Optional[Dict] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, extra='allow')


class DeletionAuditLog(BaseModel):
    '''Permanent record of a hard-deleted resource. Written before deletion; survives it.'''

    id: Optional[int] = None
    resource_id: Optional[str] = None
    resource_type: Optional[str] = None
    resource_name: Optional[str] = None
    project_id: Optional[str] = None
    project_mfid: Optional[str] = None
    requester_id: Optional[str] = None
    requester: Optional[Dict] = None
    reason: Optional[str] = None
    request_time: Optional[str] = None
    reviewer_id: Optional[str] = None
    reviewer: Optional[Dict] = None
    reviewer_notes: Optional[str] = None
    review_time: Optional[str] = None
    deleted_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, extra='allow')


Instrument.model_rebuild()
