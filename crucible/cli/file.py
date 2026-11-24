#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
File subcommand for Crucible CLI - file-ID-scoped operations.

Operations that take a dataset ID (list-files, add-file, bulk download)
live under 'crucible dataset'. Operations that take a file MFID live here.
"""

import sys
import json
import logging
from . import term
from .helpers import add_limit_arguments, count_label, print_more_hint, resolve_limit, page_kwargs
from ..utils.io import storage_display_name

logger = logging.getLogger(__name__)


def _bare_name(file_record: dict) -> str:
    """Extract display filename from a file record."""
    return storage_display_name(file_record) or file_record.get('mfid', '')


def _status_label(file_record: dict) -> str:
    """Short colored status for a file record: ingested / pending / a non-gcs backend name."""
    backend = file_record.get('storage_backend') or 'gcs'
    if backend != 'gcs':
        return backend
    return term.green('ingested') if file_record.get('storage_path') else term.yellow('pending')


def register_subcommand(subparsers):
    """Register the top-level 'file' subcommand."""
    parser = subparsers.add_parser(
        'file',
        help='File operations by file MFID',
        description='Inspect and download individual files using their MFID.',
    )
    file_subparsers = parser.add_subparsers(dest='file_command', metavar='COMMAND')
    file_subparsers.required = True

    _register_list(file_subparsers)
    _register_get(file_subparsers)
    _register_download(file_subparsers)
    _register_ingestion(file_subparsers)
    _register_request_ingestion(file_subparsers)
    _register_replace(file_subparsers)
    _register_delete(file_subparsers)
    _register_deleted(file_subparsers)
    _register_restore(file_subparsers)
    _register_purge(file_subparsers)


def _register_list(subparsers):
    parser = subparsers.add_parser(
        'list',
        help='List files (all or scoped to a dataset)',
        description='List files across all datasets, or scoped to a specific dataset.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file list
    crucible file list --dataset DSID
    crucible file list --limit 50
    crucible file list --sha256 abc123...
""",
    )
    parser.add_argument(
        '--dataset', '-d', metavar='DSID', default=None,
        help='Scope to a specific dataset (faster than global list)',
    )
    add_limit_arguments(parser, 'files')
    parser.add_argument(
        '--sha256', metavar='HASH',
        help='Filter by SHA-256 hex digest',
    )
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_list)


def _execute_list(args):
    """Execute 'crucible file list'."""
    from crucible.config import get_client
    try:
        client = get_client()
        dsid = getattr(args, 'dataset', None)
        limit = None if dsid else resolve_limit(args)
        if dsid:
            files = client.datasets.list_files(dsid)
        else:
            files = client.files.list(limit=limit, sha256_hash=args.sha256, **page_kwargs(args))
        fetched = files

        sha256_filter = getattr(args, 'sha256', None)
        if sha256_filter and dsid:
            files = [f for f in files if f.get('sha256_hash', '').startswith(sha256_filter)]

        if getattr(args, 'json', False):
            print_more_hint(fetched, limit, args)
            print(json.dumps(files, indent=2, default=str))
            return

        count = count_label(fetched, len(files))
        header = f"Files · {dsid} ({count})" if dsid else f"Files ({count})"
        term.header(header)
        if not files:
            print(f"  {term.dim('No files found.')}")
            return

        rows = []
        for f in files:
            name         = _bare_name(f)
            size         = term.fmt_size(f.get('size')) if f.get('size') is not None else '-'
            mfid         = f.get('mfid', '')
            dataset_mfid = f.get('dataset_mfid', '')
            status       = _status_label(f)
            rows.append((name, size, term.cyan(mfid), term.cyan(dataset_mfid), status))

        term.table(
            rows,
            ['File', 'Size', 'MFID', 'Dataset', 'Status'],
            max_widths=[40, 10, 26, 26, 10],
            min_widths=[4, 4, 26, 26, 6],
        )
        print_more_hint(fetched, limit, args)

    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _register_get(subparsers):
    parser = subparsers.add_parser(
        'get',
        help='Show file metadata and download link',
        description='Display metadata for a file by its MFID. '
                    'Includes a signed download link if the file has been ingested.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file get mf_abc123
""",
    )
    parser.add_argument('file_id', metavar='FILE_ID', help='File MFID')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON object')
    parser.set_defaults(func=_execute_get)


def _execute_get(args):
    """Execute 'crucible file get'."""
    from crucible.config import get_client
    try:
        client = get_client()
        f = client.files.get(args.file_id)

        if getattr(args, 'json', False):
            print(json.dumps(f, indent=2, default=str))
            return

        _p = term.field_printer(12)
        term.header("File")
        _p("MFID",    term.cyan(f.get('mfid')) if f.get('mfid') else None)
        _p("Dataset", term.cyan(f.get('dataset_mfid')) if f.get('dataset_mfid') else None)
        _p("Name",    _bare_name(f))
        _p("Size",    term.fmt_size(f.get('size')))
        _p("SHA256",  f.get('sha256_hash'))
        if f.get('store_id'):
            _p("Store", f['store_id'])

        backend = f.get('storage_backend') or 'gcs'
        if backend != 'gcs':
            _p("Status",   f"Cataloged ({backend})")
            _p("Location", f.get('storage_path') or term.dim("(not set)"))
            if f.get('access_note'):
                _p("Access note", f['access_note'])
        elif f.get('storage_path'):
            _p("Status", term.green("Ingested"))
            try:
                url = client.files.get_download_link(args.file_id)
                _p("Download", term.navigation_link(_bare_name(f), url))
            except Exception as e:
                reason = ("its store is not configured on this server"
                          if getattr(e, 'code', None) == 'store_unavailable' else None)
                _p("Download", term.dim(f"unavailable ({reason})" if reason else "unavailable"))
        else:
            _p("Status", term.yellow("Pending ingestion"))

    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _register_download(subparsers):
    parser = subparsers.add_parser(
        'download',
        help='Download a single file by MFID',
        description='Download a file to a local directory using its MFID.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file download mf_abc123
    crucible file download mf_abc123 -o my_data/
""",
    )
    parser.add_argument('file_id', metavar='FILE_ID', help='File MFID')
    parser.add_argument(
        '-o', '--output-dir',
        dest='output_dir',
        default='.',
        metavar='DIR',
        help='Directory to save the file (default: current directory)',
    )
    parser.set_defaults(func=_execute_download)


def _execute_download(args):
    """Execute 'crucible file download'."""
    import requests as _requests
    from crucible.config import get_client
    try:
        client = get_client()
        try:
            output_path = client.files.download(args.file_id, output_dir=args.output_dir)
        except RuntimeError as e:
            logger.error(str(e))
            sys.exit(1)
        except _requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                logger.error(f"File {args.file_id} is not yet available for download")
                sys.exit(1)
            from .helpers import fail
            fail("downloading file", e, args)

        term.success(f"Downloaded {output_path}", args)

    except SystemExit:
        raise
    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _register_replace(subparsers):
    parser = subparsers.add_parser(
        'replace',
        help="Replace a file's content, keeping its MFID and filename",
        description="Upload new content for an existing file. The file keeps its MFID, "
                    "filename, and metadata. The previous content is no longer served and "
                    "stays in storage for at least 7 days.",
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file replace FILE_MFID -i results_v2.dat
    crucible file replace FILE_MFID -i results_v2.dat --no-ingest --yes
""",
    )
    parser.add_argument('file_id', metavar='FILE_MFID', help='File MFID')
    input_arg = parser.add_argument('-i', '--input', required=True, metavar='PATH',
                                    help='Local file with the new content')
    ingestor_arg = parser.add_argument(
        '--ingestor', default=None, metavar='CLASS',
        help='Ingestion class to use (default: auto-detected from file format)')
    parser.add_argument('--no-ingest', dest='no_ingest', action='store_true', default=False,
                        help='Replace without requesting ingestion')
    parser.add_argument('--wait', action='store_true',
                        help='Wait for ingestion to complete before returning')
    parser.add_argument('--store', metavar='STORE_ID', default=None,
                        help="Store to upload the new content to (see \"crucible stores\"); "
                             "by default the file's current store")
    parser.add_argument('-y', '--yes', action='store_true', default=False,
                        help='Skip the confirmation prompt')
    from .helpers import complete_ingestors
    ingestor_arg.completer = complete_ingestors
    try:
        from argcomplete.completers import FilesCompleter
        input_arg.completer = FilesCompleter()
    except ImportError:
        pass
    parser.set_defaults(func=_execute_replace)


def _execute_replace(args):
    """Execute 'crucible file replace'."""
    from pathlib import Path
    from crucible.config import get_client
    from .helpers import fail, prompt_confirm, upload_session

    path = Path(args.input)
    if not path.is_file():
        logger.error(f"File not found: {path}")
        sys.exit(1)
    if args.no_ingest and (args.wait or args.ingestor):
        logger.error("--no-ingest cannot be combined with --wait or --ingestor.")
        sys.exit(1)
    try:
        client = get_client()
        record = client.files.get(args.file_id)
        name = record.get('filename') or args.file_id
        if not args.yes and not prompt_confirm(
                f"Replace the content of {name} ({args.file_id}) with {path.name}?",
                option='--yes'):
            logger.info("Aborted.")
            return
        with upload_session(client, args):
            result = client.files.replace(
                args.file_id, str(path), etag=record.get('etag'),
                ingestion_class=args.ingestor, wait_for_ingestion_response=args.wait,
                skip_ingestion=args.no_ingest, store_id=args.store)
        updated = result['associated_file']
        term.success(f"Replaced {updated.get('filename') or name}", args)
        _p = term.field_printer(10)
        _p("MFID", updated.get('mfid'))
        _p("Size", term.fmt_size(updated.get('size')))
        request = result.get('ingestion_request')
        _p("Ingestion", term.status_label(request.get('status')) if request else 'not requested')
    except Exception as e:
        fail("replacing file", e, args)


def _register_delete(subparsers):
    parser = subparsers.add_parser(
        'delete',
        help='Delete a file by MFID',
        description=(
            "Delete a file. Its stored content is kept for the server's grace period, during "
            'which a dataset admin can bring it back with "crucible file restore". '
            'Prompts for confirmation unless -y is given.'
        ),
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file delete mf_abc123
    crucible file delete mf_abc123 --yes
""",
    )
    parser.add_argument('file_id', metavar='FILE_MFID', help='File MFID')
    parser.add_argument(
        '-y', '--yes', action='store_true',
        help='Confirm deletion without prompting',
    )
    parser.set_defaults(func=_execute_delete)


def _execute_delete(args):
    """Execute 'crucible file delete'."""
    from crucible.config import get_client
    from .helpers import prompt_confirm
    confirmed = args.yes or prompt_confirm(
        f"Delete file {args.file_id}?",
        option='--yes',
    )
    if not confirmed:
        print("Aborted.")
        return
    try:
        client = get_client()
        client.files.delete(args.file_id)
        term.success(f"Deleted {args.file_id}", args)
    except Exception as e:
        from .helpers import fail
        fail("deleting file", e, args)



def _add_dataset_argument(parser):
    parser.add_argument('--dataset', '-d', metavar='DATASET_MFID', required=True,
                        help='MFID of the dataset the file was deleted from')


def _register_deleted(subparsers):
    parser = subparsers.add_parser(
        'deleted',
        help="List a dataset's deleted files that can still be restored",
        description="List a dataset's deleted files whose content is still kept, newest first, "
                    "with the time until which each can be restored. Requires admin on the dataset.",
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file deleted --dataset DATASET_MFID
    crucible file deleted -d DATASET_MFID --json
""",
    )
    _add_dataset_argument(parser)
    add_limit_arguments(parser, 'deleted files')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_deleted)


def _execute_deleted(args):
    """Execute 'crucible file deleted'."""
    from crucible.config import get_client
    from .helpers import fail
    try:
        limit = resolve_limit(args)
        files = get_client().files.list_deleted(args.dataset, limit=limit, **page_kwargs(args))
    except Exception as e:
        fail("listing deleted files", e, args)
        return
    if args.json:
        print_more_hint(files, limit, args)
        print(json.dumps(files, indent=2, default=str))
        return
    term.header(f"Deleted files · {args.dataset} ({count_label(files)})")
    if not files:
        print(f"  {term.dim('No deleted files can be restored.')}")
        return
    rows = [(f.get('filename') or '-',
             term.fmt_size(f.get('size')) if f.get('size') is not None else '-',
             term.cyan(f.get('file_mfid', '')),
             term.fmt_date(f.get('deleted_at')),
             term.fmt_date(f.get('restorable_until')))
            for f in files]
    term.table(rows, ['File', 'Size', 'MFID', 'Deleted', 'Restorable until'],
               max_widths=[40, 10, 26, 20, 20], min_widths=[4, 4, 26, 7, 7])
    print_more_hint(files, limit, args)


def _register_restore(subparsers):
    parser = subparsers.add_parser(
        'restore',
        help='Restore a deleted file',
        description="Bring back a deleted file with its MFID, filename, content, and ingestion "
                    'requests, while its content is still kept (see "crucible file deleted"). '
                    "Requires admin on the dataset.",
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file restore FILE_MFID --dataset DATASET_MFID
""",
    )
    parser.add_argument('file_id', metavar='FILE_MFID', help='MFID of the deleted file')
    _add_dataset_argument(parser)
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output the restored file as JSON')
    parser.set_defaults(func=_execute_restore)


def _execute_restore(args):
    """Execute 'crucible file restore'."""
    from crucible.config import get_client
    from .helpers import fail
    try:
        record = get_client().files.restore(args.file_id, args.dataset)
    except Exception as e:
        fail("restoring file", e, args)
        return
    if args.json:
        print(json.dumps(record, indent=2, default=str))
        return
    term.success(f"Restored {_bare_name(record) or args.file_id}", args)


def _register_purge(subparsers):
    parser = subparsers.add_parser(
        'purge',
        help='Remove a deleted file for good',
        description="End a deleted file's grace period now: it can no longer be restored, and "
                    "the server's next storage cleanup removes its content. Requires admin on the "
                    "dataset. Prompts for confirmation unless -y is given.",
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file purge FILE_MFID --dataset DATASET_MFID
    crucible file purge FILE_MFID -d DATASET_MFID --yes
""",
    )
    parser.add_argument('file_id', metavar='FILE_MFID', help='MFID of the deleted file')
    _add_dataset_argument(parser)
    parser.add_argument('-y', '--yes', action='store_true',
                        help='Confirm without prompting')
    parser.set_defaults(func=_execute_purge)


def _execute_purge(args):
    """Execute 'crucible file purge'."""
    from crucible.config import get_client
    from .helpers import fail, prompt_confirm
    if not (args.yes or prompt_confirm(
            f"Purge deleted file {args.file_id}? It can no longer be restored.", option='--yes')):
        print("Aborted.")
        return
    try:
        get_client().files.purge(args.file_id, args.dataset)
    except Exception as e:
        fail("purging file", e, args)
        return
    term.success(f"Purged {args.file_id}; storage cleanup removes its content", args)

def _register_ingestion(subparsers):
    parser = subparsers.add_parser(
        'ingestion',
        help='Show ingestion requests for a file',
        description='List ingestion requests for a file by its MFID.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file ingestion mf_abc123
""",
    )
    parser.add_argument('file_id', metavar='FILE_ID', help='File MFID')
    parser.add_argument('--json', action='store_true', default=False, help='Output as JSON array')
    parser.set_defaults(func=_execute_ingestion)


def _execute_ingestion(args):
    """Execute 'crucible file ingestion'."""
    from crucible.config import get_client
    try:
        client = get_client()
        reqs = client.ingestions.list(file_mfid=args.file_id)
        if getattr(args, 'json', False):
            print(json.dumps(reqs, indent=2, default=str))
            return

        term.header(f"Ingestion Requests · {args.file_id} ({len(reqs)})")
        if not reqs:
            print(f"  {term.dim('No ingestion requests found.')}")
            return

        rows = []
        for r in reqs:
            rows.append((
                str(r.get('id', '-')),
                term.status_label(r.get('status')),
                r.get('ingestion_class') or '-',
                term.fmt_ts(r.get('time_created')) or '-',
            ))
        term.table(rows, ['ID', 'Status', 'Class', 'Created'], max_widths=[8, 12, 25, 20])

    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _register_request_ingestion(subparsers):
    parser = subparsers.add_parser(
        'request-ingestion',
        help='(Re)request ingestion for a cataloged file',
        description="Request ingestion for a file that hasn't been ingested yet, e.g. one "
                    "cataloged without upload via 'dataset create --no-upload'.",
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible file request-ingestion mf_abc123
    crucible file request-ingestion mf_abc123 --ingestor lammps
    crucible file request-ingestion mf_abc123 --wait
""",
    )
    parser.add_argument('file_id', metavar='FILE_ID', help='File MFID')
    ingestor_arg = parser.add_argument(
        '--ingestor',
        default=None,
        metavar='CLASS',
        help='Ingestion class to use (default: auto-detected from file format). '
             'Run "crucible dataset ingestors" to see them.'
    )
    parser.add_argument(
        '--wait',
        action='store_true',
        help='Wait for ingestion to complete before returning'
    )
    from .helpers import complete_ingestors
    ingestor_arg.completer = complete_ingestors
    parser.set_defaults(func=_execute_request_ingestion)


def _execute_request_ingestion(args):
    """Execute 'crucible file request-ingestion'."""
    from crucible.config import get_client
    try:
        client = get_client()
        req = client.files.request_ingestion(
            args.file_id,
            ingestion_class=getattr(args, 'ingestor', None),
            wait_for_response=getattr(args, 'wait', False),
        )

        term.header(f"Ingestion Requested · {args.file_id}")
        _p = term.field_printer(8)
        _p("ID",     req.get('id'))
        _p("Status", term.status_label(req.get('status')))
        _p("Class",  req.get('ingestion_class') or '-')

    except Exception as e:
        from .helpers import fail
        fail("", e, args)
