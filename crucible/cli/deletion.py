#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Deletion subcommand for Crucible CLI.

Provides the soft-deletion workflow: users submit deletion requests,
admins approve or reject them.
"""

import sys
import json
import logging

logger = logging.getLogger(__name__)

from . import term
from .helpers import add_limit_arguments, count_label, print_more_hint, resolve_limit, page_kwargs


def register_subcommand(subparsers):
    """Register the deletion subcommand with the main parser."""
    parser = subparsers.add_parser(
        'deletion',
        help='Deletion request workflow (request, approve, reject)',
        description='Manage soft-deletion requests. Users submit requests; admins approve or reject.',
    )

    deletion_subparsers = parser.add_subparsers(
        title='deletion commands',
        dest='deletion_command',
        help='Available deletion operations',
    )

    _register_request(deletion_subparsers)
    _register_list(deletion_subparsers)
    _register_get(deletion_subparsers)
    _register_approve(deletion_subparsers)
    _register_reject(deletion_subparsers)
    _register_delete(deletion_subparsers)
    _register_list_deleted(deletion_subparsers)
    _register_get_deleted(deletion_subparsers)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _show_deletion_request(record, client=None):
    """Print a DeletionRequest record."""
    from .helpers import resolve_usernames
    names = resolve_usernames(client, [record.get('requester_id'), record.get('reviewer_id')])

    _p = term.field_printer(16)
    term.header("Deletion Request")
    _p("Request ID",    record.get('id'))

    rid   = record.get('resource_mfid') or ''
    rtype = record.get('resource_type')
    url   = None
    project_id = record.get('project_id')
    if rid and project_id:
        from .helpers import explorer_url
        url = explorer_url(rid, project_id, rtype)
    _p("Resource ID",   term.mfid_link(rid, url))
    _p("Resource Type", rtype)
    _p("Name",          record.get('resource_name'))
    _p("Status",        term.status_label(record.get('status')))
    _p("Reason",        record.get('reason'))
    _p("Requested",     term.fmt_ts(record.get('request_time')))
    requester_id = record.get('requester_id')
    _p("Requester",     term.user_link(names.get(requester_id, requester_id), requester_id))
    if record.get('reviewer_notes') or record.get('review_time'):
        _p("Review Time",  term.fmt_ts(record.get('review_time')))
        reviewer_id = record.get('reviewer_id')
        _p("Reviewer",     term.user_link(names.get(reviewer_id, reviewer_id), reviewer_id))
        _p("Review Notes", record.get('reviewer_notes'))
    capabilities = record.get('capabilities') or {}
    if capabilities.get('can_review') is not None:
        _p("Can Review", "yes" if capabilities['can_review'] else "no")


# ── Subcommand registration ───────────────────────────────────────────────────

def _register_request(subparsers):
    """Register the 'deletion request' subcommand."""
    parser = subparsers.add_parser(
        'request',
        help='Submit a deletion request for a dataset or sample',
        description=(
            'Submit a soft-deletion request for a dataset or sample. '
            'The resource is immediately hidden from list results until an admin reviews the request.'
        ),
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible deletion request mf-abc123
    crucible deletion request mf-abc123 -m "Duplicate upload"
""",
    )
    parser.add_argument('resource_id', metavar='RESOURCE_ID',
                        help='MFID of the dataset or sample to delete')
    parser.add_argument('-m', '--message', metavar='TEXT', default=None,
                        dest='reason',
                        help='Optional reason for the deletion request')
    parser.set_defaults(func=_execute_request)


def _register_list(subparsers):
    """Register the 'deletion list' subcommand."""
    parser = subparsers.add_parser(
        'list',
        help='List deletion requests (admin)',
        description='List deletion requests. Shows pending by default. Requires admin.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible deletion list                    # pending only (default)
    crucible deletion list --status approved
    crucible deletion list --status all
    crucible deletion list --scope reviewable
    crucible deletion list --sort resource_name --direction asc
""",
    )
    from ..constants import (DELETION_REQUEST_SCOPES, DELETION_REQUEST_SORTS,
                             SORT_DIRECTIONS)
    parser.add_argument('--status', choices=['pending', 'approved', 'rejected', 'all'],
                        default='pending', help='Filter by status (default: pending)')
    parser.add_argument('--scope', choices=list(DELETION_REQUEST_SCOPES), default=None,
                        help='Requests to select (default: reviewable for administrators listing pending requests, otherwise accessible)')
    parser.add_argument('--project-mfid', metavar='MFID', dest='project_mfid', default=None,
                        help='Limit to resources in this project MFID')
    parser.add_argument('--sort', choices=list(DELETION_REQUEST_SORTS), default=None,
                        help='Field to order by')
    parser.add_argument('--direction', choices=list(SORT_DIRECTIONS), default=None,
                        help='Sort direction')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_list)


def _register_get(subparsers):
    """Register the 'deletion get' subcommand."""
    parser = subparsers.add_parser(
        'get',
        help='Get a deletion request by ID (admin)',
        description='Fetch a single deletion request record. Requires admin.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible deletion get 42
""",
    )
    parser.add_argument('request_id', metavar='REQUEST_ID', type=int,
                        help='Integer ID of the deletion request')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON object')
    parser.set_defaults(func=_execute_get)


def _register_approve(subparsers):
    """Register the 'deletion approve' subcommand."""
    parser = subparsers.add_parser(
        'approve',
        help='Approve a pending deletion request (admin)',
        description='Approve a pending deletion request. The resource remains hidden. Requires admin.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible deletion approve 42
    crucible deletion approve 42 43 44 -m "Confirmed duplicate"
""",
    )
    parser.add_argument('request_id', metavar='REQUEST_ID', nargs='+', type=int,
                        help='Integer ID(s) of deletion requests to approve')
    parser.add_argument('-m', '--message', metavar='TEXT', default=None,
                        dest='notes',
                        help='Optional reviewer notes')
    parser.set_defaults(func=_execute_approve)


def _register_reject(subparsers):
    """Register the 'deletion reject' subcommand."""
    parser = subparsers.add_parser(
        'reject',
        help='Reject a pending deletion request (admin)',
        description='Reject a pending deletion request. The resource is restored to active. Requires admin.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible deletion reject 42
    crucible deletion reject 42 43 44 -m "Still referenced by active project"
""",
    )
    parser.add_argument('request_id', metavar='REQUEST_ID', nargs='+', type=int,
                        help='Integer ID(s) of deletion requests to reject')
    parser.add_argument('-m', '--message', metavar='TEXT', default=None,
                        dest='notes',
                        help='Optional reviewer notes')
    parser.set_defaults(func=_execute_reject)


def _register_delete(subparsers):
    parser = subparsers.add_parser(
        'delete',
        help='Permanently delete a resource (admin)',
        description='Hard-delete a resource. By default requires an approved deletion request. '
                    'Use --force to bypass the workflow entirely. Admin only.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible deletion delete mf-abc123
    crucible deletion delete mf-abc123 --force --yes
""",
    )
    parser.add_argument('resource_id', metavar='RESOURCE_ID',
                        help='MFID of the resource to permanently delete')
    parser.add_argument('--force', action='store_true',
                        help='Skip the deletion request workflow and delete immediately')
    parser.add_argument('-y', '--yes', action='store_true', default=False,
                        help='Skip the confirmation prompt')
    parser.set_defaults(func=_execute_delete)


def _register_list_deleted(subparsers):
    parser = subparsers.add_parser(
        'list-deleted',
        help='List permanently deleted resources (admin)',
        description='Show the audit trail of hard-deleted resources. Admin only.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible deletion list-deleted
    crucible deletion list-deleted --resource mf-abc123
    crucible deletion list-deleted --requester 0000-0002-1825-0097
    crucible deletion list-deleted --scope submitted
""",
    )
    from ..constants import DELETION_AUDIT_SCOPES, SORT_DIRECTIONS
    parser.add_argument('--resource',  metavar='MFID',  dest='resource_id',  default=None,
                        help='Filter by resource MFID')
    parser.add_argument('--requester', metavar='ORCID', dest='requester_id', default=None,
                        help='Filter by requester ORCID')
    parser.add_argument('--reviewer',  metavar='ORCID', dest='reviewer_id',  default=None,
                        help='Filter by reviewer ORCID')
    parser.add_argument('--scope', choices=list(DELETION_AUDIT_SCOPES), default=None,
                        help='Entries to select (default: all for administrators, otherwise submitted)')
    parser.add_argument('--project-id', metavar='ID', dest='project_id', default=None,
                        help='Filter by project slug captured at deletion time')
    parser.add_argument('--project-mfid', metavar='MFID', dest='project_mfid', default=None,
                        help='Filter by project MFID captured at deletion time')
    parser.add_argument('--direction', choices=list(SORT_DIRECTIONS), default=None,
                        help='Sort direction on deletion time')
    add_limit_arguments(parser)
    parser.add_argument('--json', action='store_true', default=False, help='Output as JSON array')
    parser.set_defaults(func=_execute_list_deleted)


def _register_get_deleted(subparsers):
    parser = subparsers.add_parser(
        'get-deleted',
        help='Get a single deletion audit entry (admin)',
        description='Fetch a single hard-deletion audit record by ID. Admin only.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible deletion get-deleted 42
""",
    )
    parser.add_argument('audit_id', metavar='ID', type=int,
                        help='Integer ID of the audit log entry')
    parser.add_argument('--json', action='store_true', default=False, help='Output as JSON object')
    parser.set_defaults(func=_execute_get_deleted)


# ── Execute functions ─────────────────────────────────────────────────────────

def _execute_list_deleted(args):
    """Execute 'crucible deletion list-deleted'."""
    from crucible.config import get_client
    try:
        client = get_client()
        records = client.deletions.list_deleted(
            resource_mfid=args.resource_id,
            requester_id=args.requester_id,
            reviewer_id=args.reviewer_id,
            limit=resolve_limit(args), **page_kwargs(args),
            scope=args.scope,
            project_id=args.project_id,
            project_mfid=args.project_mfid,
            direction=args.direction,
        )
        if getattr(args, 'json', False):
            print_more_hint(records, resolve_limit(args), args)
            print(json.dumps(records, indent=2, default=str))
            return

        term.header(f"Deleted Resources ({count_label(records)})")
        if not records:
            print(f"  {term.dim('No deleted resources found.')}")
            return

        from .helpers import explorer_url, resolve_usernames
        names = resolve_usernames(client, [r.get('requester_id') for r in records])
        rows = [
            (
                str(r.get('id', '-')),
                term.mfid_link(r.get('resource_id') or '',
                               explorer_url(r.get('resource_id'), r.get('project_id'), r.get('resource_type'))),
                r.get('resource_type') or '-',
                r.get('resource_name') or '-',
                term.fmt_date(r.get('deleted_at')),
                term.user_link(
                    names.get(r.get('requester_id'), r.get('requester_id')),
                    r.get('requester_id'),
                ) or '-',
            )
            for r in records
        ]
        term.table(rows, ['ID', 'Resource ID', 'Type', 'Name', 'Deleted At', 'Requester'],
                   max_widths=[6, 26, 10, 20, 12, 25])
        print_more_hint(records, resolve_limit(args), args)

    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _execute_get_deleted(args):
    """Execute 'crucible deletion get-deleted'."""
    from crucible.config import get_client
    try:
        client = get_client()
        record = client.deletions.get_deleted(args.audit_id)
        if getattr(args, 'json', False):
            print(json.dumps(record, indent=2, default=str))
            return
        _p = term.field_printer(16)
        from .helpers import explorer_url, project_explorer_url
        rid  = record.get('resource_id') or ''
        proj = record.get('project_id')
        rtype = record.get('resource_type')
        term.header(f"Deleted Resource · #{record.get('id')}")
        _p("Resource ID",    term.mfid_link(rid, explorer_url(rid, proj, rtype)))
        _p("Resource Type",  rtype)
        _p("Resource Name",  record.get('resource_name'))
        _p("Project",        term.project_link(proj, project_explorer_url(proj)))
        _p("Deleted At",     term.fmt_ts(record.get('deleted_at')))
        _p("Requester",      term.user_id_link(record.get('requester_id')))
        _p("Reviewer",       term.user_id_link(record.get('reviewer_id')))
        _p("Reason",         record.get('reason'))
        _p("Reviewer Notes", record.get('reviewer_notes'))

    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _execute_request(args):
    """Execute the 'deletion request' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()
        record = client.deletions.request(args.resource_id, reason=args.reason)
        term.success(f"Deletion request submitted (ID: {record.get('id')})", args)
        print()
        _show_deletion_request(record, client=client)
    except Exception as e:
        from .helpers import fail
        fail("submitting deletion request", e, args)


def _execute_list(args):
    """Execute the 'deletion list' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()

        status = None if args.status == 'all' else args.status
        scope = args.scope
        # The server only counts pending requests as reviewable.
        if scope is None and status == 'pending' and client.can_elevate:
            scope = 'reviewable'
        records = client.deletions.list(
            status=status,
            scope=scope,
            project_mfid=args.project_mfid,
            sort=args.sort,
            direction=args.direction,
        )
        if args.sort is None and args.direction is None:
            records = sorted(records, key=lambda r: r.get('id') or 0)

        if getattr(args, 'json', False):
            print(json.dumps(records, indent=2, default=str))
            return

        term.header(f"Deletion Requests — {args.status} ({len(records)})")

        if not records:
            print(f"  {term.dim('No deletion requests found.')}")
            return

        from .helpers import explorer_url, resolve_usernames

        def _resource_link(record):
            rid   = record.get('resource_mfid') or ''
            rtype = record.get('resource_type')
            proj  = record.get('project_id')
            return term.mfid_link(rid, explorer_url(rid, proj, rtype)) if rid else '-'

        names = resolve_usernames(client, [r.get('requester_id') for r in records])

        rows = [
            (
                record.get('id'),
                _resource_link(record),
                record.get('resource_type') or '-',
                record.get('resource_name') or '-',
                term.status_label(record.get('status') or ''),
                term.user_link(
                    names.get(record.get('requester_id'), record.get('requester_id')),
                    record.get('requester_id'),
                ) or '-',
                term.fmt_date(record.get('request_time')),
            )
            for record in records
        ]
        term.table(rows,
                   ['ID', 'Resource ID', 'Type', 'Name', 'Status', 'Requester', 'Requested'],
                   max_widths=[6, 26, 10, 15, 10, 25, 10])
    except Exception as e:
        from .helpers import fail
        fail("listing deletion requests", e, args)


def _execute_get(args):
    """Execute the 'deletion get' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()
        record = client.deletions.get(args.request_id)
        if getattr(args, 'json', False):
            print(json.dumps(record, indent=2, default=str))
            return
        _show_deletion_request(record, client=client)
    except Exception as e:
        from .helpers import fail
        fail("fetching deletion request", e, args)


def _execute_approve(args):
    """Execute the 'deletion approve' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()
    except Exception as e:
        from .helpers import fail
        fail("connecting", e)

    had_error = False
    for rid in args.request_id:
        try:
            record = client.deletions.approve(rid, reviewer_notes=args.notes)
            term.success(f"Deletion request {rid} approved", args)
            print()
            _show_deletion_request(record, client=client)
        except Exception as e:
            had_error = True
            logger.error(f"Error approving deletion request {rid}: {e}")
            if getattr(args, 'debug', False):
                import traceback
                traceback.print_exc()

    if had_error:
        sys.exit(1)


def _execute_delete(args):
    """Execute the 'deletion delete' subcommand."""
    import requests as _req
    from crucible.config import get_client
    from .helpers import prompt_confirm
    question = f"Permanently delete {args.resource_id}? This cannot be undone."
    if not (getattr(args, 'yes', False) or prompt_confirm(question, option='--yes')):
        logger.info("Aborted.")
        return
    try:
        client = get_client()
        result = client.deletions.delete(args.resource_id, force=args.force)
        term.success(result.get('detail', f"Resource {args.resource_id} permanently deleted"), args)
    except _req.exceptions.HTTPError as e:
        if e.response is not None and e.response.status_code == 409:
            logger.error(f"No approved deletion request for '{args.resource_id}' - "
                         f"use --force to bypass, or approve a deletion request first")
        elif e.response is not None and e.response.status_code == 404:
            logger.error(f"Resource not found: {args.resource_id}")
        else:
            logger.error(f"Error: {e}")
        if getattr(args, 'debug', False):
            import traceback
            traceback.print_exc()
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _execute_reject(args):
    """Execute the 'deletion reject' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()
    except Exception as e:
        from .helpers import fail
        fail("connecting", e)

    had_error = False
    for rid in args.request_id:
        try:
            record = client.deletions.reject(rid, reviewer_notes=args.notes)
            term.success(f"Deletion request {rid} rejected", args)
            print()
            _show_deletion_request(record, client=client)
        except Exception as e:
            had_error = True
            logger.error(f"Error rejecting deletion request {rid}: {e}")
            if getattr(args, 'debug', False):
                import traceback
                traceback.print_exc()

    if had_error:
        sys.exit(1)
