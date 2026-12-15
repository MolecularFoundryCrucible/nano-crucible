#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared CLI helper utilities.

Functions here are used across multiple CLI modules (dataset, sample, get,
shell, keybindings, etc.) and don't belong in term.py (display-only) or
shell.py (which would create circular imports).
"""

import argparse
import json
import logging
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, NoReturn

from ..utils.identifiers import MFID_PATTERN, classify_user_reference

logger = logging.getLogger(__name__)

_MFID_RE = MFID_PATTERN
_NO_DEFAULT = object()


class RemovedOptionAction(argparse.Action):
    """An option removed in 4.0.0: using it fails with what to use instead.

    removed_options limits the failure to some spellings (the others store
    the value as usual); by default every spelling of the option is removed.
    """

    def __init__(self, option_strings, dest, removed_options=None, replacement=None,
                 reason=None, **kwargs):
        self.removed_options = set(removed_options or option_strings)
        self.replacement = replacement
        self.reason = reason
        kwargs.setdefault('help', argparse.SUPPRESS)
        super().__init__(option_strings, dest, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        if option_string in self.removed_options:
            instead = f"use {self.replacement} instead" if self.replacement else self.reason
            parser.error(f"{option_string} was removed in nano-crucible 4.0.0; {instead}.")
        setattr(namespace, self.dest, values)


class RenamedOptionAction(argparse.Action):
    """A renamed option: the old spelling still works, with a warning, and is hidden from help."""

    def __init__(self, option_strings, dest, replacement=None, **kwargs):
        self.replacement = replacement
        kwargs.setdefault('help', argparse.SUPPRESS)
        super().__init__(option_strings, dest, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        from . import term
        print(f"{term.yellow('Warning:', stream=sys.stderr)} {option_string} is deprecated; "
              f"use {self.replacement} instead.", file=sys.stderr)
        setattr(namespace, self.dest, values)


def deprecate_command(subparsers, name, replacement):
    """Keep a renamed command working with a warning, left out of help and completion."""
    parser = subparsers.choices[name]
    parser._deprecated = True
    subparsers._choices_actions = [action for action in subparsers._choices_actions
                                   if action.dest != name]
    run = parser.get_default('func')

    def warn_and_run(args):
        from . import term
        print(f"{term.yellow('Warning:', stream=sys.stderr)} '{parser.prog}' is deprecated; "
              f"use {replacement} instead.", file=sys.stderr)
        return run(args)
    parser.set_defaults(func=warn_and_run)


def add_removed_command(subparsers, name, replacement, aliases=()):
    """Keep a removed command name so it fails with what to run instead.

    It is left out of help and completion.
    """
    parser = subparsers.add_parser(name, aliases=list(aliases), add_help=False, prefix_chars='\x01')
    parser.add_argument('_removed_args', nargs='*', help=argparse.SUPPRESS)
    parser._removed = True
    subparsers._choices_actions = [action for action in subparsers._choices_actions
                                   if action.dest != name]

    def execute(args):
        from . import term
        print(f"{term.red('Error:', stream=sys.stderr)} '{parser.prog}' was removed in "
              f"nano-crucible 4.0.0; use {replacement} instead.", file=sys.stderr)
        sys.exit(2)

    parser.set_defaults(func=execute)
    return parser


def _error_details(error):
    response = getattr(error, 'response', None)
    if response is None:
        return None, None, []

    status = getattr(response, 'status_code', None)
    reason = getattr(response, 'reason', None)
    detail = None
    try:
        payload = response.json()
        if isinstance(payload, dict):
            detail = payload.get('detail') or payload.get('message') or payload.get('error')
        elif payload:
            detail = payload
    except (ValueError, AttributeError):
        text = getattr(response, 'text', '').strip()
        detail = text or None

    items = detail if isinstance(detail, list) else [detail] if detail is not None else []
    details = []
    for item in items:
        if isinstance(item, dict):
            location = item.get('loc') or []
            if isinstance(location, (str, int)):
                location = [location]
            location = [str(part) for part in location if part not in ('body', 'query', 'path')]
            entry = {'message': str(item.get('msg') or item.get('message') or item)}
            if location:
                entry['field'] = '.'.join(location)
            if item.get('type'):
                entry['type'] = str(item['type'])
            if item.get('code'):
                entry['code'] = str(item['code'])
            details.append(entry)
        else:
            details.append({'message': str(item)})
    return status, reason, details


def _error_hint(error_type, status, details):
    """A next step for common failures, or None."""
    from ..config import config

    if status == 401:
        return ("Your API key or sign-in was not accepted. Run `crucible login`, "
                "or set a new key with `crucible config init`.")
    if status == 403 and any(item.get('code') == 'browser_sign_in_required' for item in details):
        return ("A code-approved sign-in cannot do this. Run the command in a terminal on a computer "
                f"with a browser (`crucible login`), or do it in the Hub ({config.hub_url}).")
    if status == 403 and any(item.get('code') == 'hub_session_required' for item in details):
        return ("This needs a recent browser sign-in, not an API key. Run the command in a terminal "
                f"on a computer with a browser, which signs you in again, or do it in the Hub "
                f"({config.hub_url}). Server operators can change roles with "
                "`python -m app.cli admin set-role`.")
    if status == 403:
        return ("Your account is not allowed to do this. `crucible whoami` shows your role; "
                "administrators can retry with -E/--elevate.")
    if status == 404:
        return "Nothing was found for that identifier; check it, or try `crucible get ID`."
    messages = ' '.join(item.get('message', '') for item in details)
    if status == 409 and any(item.get('code') == 'storage_location_invalid' for item in details):
        return ("The server will not serve this file because its stored location is not "
                "valid. Ask a Crucible administrator to check the file record.")
    codes = {item.get('code') for item in details}
    if status == 412 and 'etag_mismatch' in codes:
        return "Someone changed the record since it was read; run the command again to start from the current version."
    if status == 503 and 'store_unavailable' in codes:
        return ("The file's metadata is intact, but its content cannot be served, replaced, or "
                "restored until a Crucible administrator configures its store on this server.")
    if status == 409 and 'replace_in_progress' in codes:
        return "Another upload is replacing this file; try again once it finishes."
    if status == 422 and ('unknown_store' in codes or 'unknown_store' in messages):
        return "`crucible stores` lists the stores this server has."
    if status == 422 and ('assigned by the upload API' in messages
                          or 'determined by the stored object' in messages):
        return ("For GCS files, the storage path, size, and checksum are set by the upload "
                "and cannot be edited; renaming and other fields still can.")
    if status == 422 and any(item.get('type') == 'extra_forbidden' for item in details):
        return (f"The server at {config.api_url} rejected an option it does not know; "
                "it may run an older API version than this client.")
    if error_type == 'timeout':
        return ("The server took too long to answer. Raise the limit with "
                "`crucible config set read_timeout 60`.")
    if error_type == 'connection_error':
        return (f"Could not reach {config.api_url}. Check the network or VPN, "
                "and `crucible config get api_url`.")
    return None


def format_cli_error(action: str, error: Exception) -> dict:
    import requests

    status, reason, details = _error_details(error)
    if status is not None:
        error_type = 'http_error'
    elif isinstance(error, requests.exceptions.Timeout):
        error_type = 'timeout'
        reason = 'Request timed out'
    elif isinstance(error, requests.exceptions.ConnectionError):
        error_type = 'connection_error'
        reason = 'Connection failed'
    else:
        error_type = type(error).__name__

    if not details and str(error):
        details = [{'message': str(error)}]

    result = {
        'type': error_type,
        'message': f"Failed while {action}." if action else 'Command failed.',
        'details': details,
    }
    if status is not None:
        result['status'] = status
    if reason:
        result['reason'] = str(reason)
    hint = _error_hint(error_type, status, details)
    if hint:
        result['hint'] = hint
    request_id = getattr(error, 'request_id', None)
    if request_id:
        result['request_id'] = request_id
    return result


def print_cli_error(data: dict, as_json: bool = False) -> None:
    from . import term

    if as_json:
        print(json.dumps({'error': data}, default=str), file=sys.stderr)
        return

    title = 'Error'
    if data.get('status') is not None:
        title += f" {data['status']}"
    if data.get('reason'):
        title += f" {data['reason']}"
    print(term.red(title, stream=sys.stderr), file=sys.stderr)
    print(data['message'], file=sys.stderr)

    details = data.get('details') or []
    if details:
        print(file=sys.stderr)
        field_width = max((len(item.get('field', '')) for item in details), default=0)
        for item in details:
            field = item.get('field')
            message = item.get('message', '')
            if field:
                label = term.bold(field.ljust(field_width), stream=sys.stderr)
                print(f"  {label}  {message}", file=sys.stderr)
            else:
                print(f"  {message}", file=sys.stderr)

    if data.get('hint'):
        print(file=sys.stderr)
        print(term.dim(data['hint'], stream=sys.stderr), file=sys.stderr)
    if data.get('request_id'):
        print(term.dim(f"Request ID: {data['request_id']} (quote it when reporting this)",
                       stream=sys.stderr), file=sys.stderr)


def show_warning(message) -> None:
    from . import term

    label = term.yellow('Warning:', stream=sys.stderr)
    print(f"{label} {message}", file=sys.stderr)


def add_relationship_type_filter(parser) -> None:
    """Add the --relationship-type filter to a parent/child listing command."""
    from ..constants import RELATIONSHIP_TYPES

    parser.add_argument(
        '--relationship-type',
        choices=RELATIONSHIP_TYPES,
        metavar='TYPE',
        help=f"Only show links of this kind ({', '.join(RELATIONSHIP_TYPES)}). "
             f"Untyped links are excluded when this is set."
    )


def add_scope_filters(parser, resource: str) -> None:
    """Add filters shared by '<resource> list' and '<resource> facets'.

    These narrow which records are considered, so both commands accept the
    same selection: project, visibility, ownership, time range, and the
    resource's own exact-match and empty-field filters.
    """
    from ..constants import PROJECT_SCOPES, VISIBILITIES

    project_group = parser.add_mutually_exclusive_group()
    project_group.add_argument(
        '--project-id', '-p', default=None, metavar='ID',
        help='Crucible project ID (uses the current project if one is set; '
             'otherwise every accessible project)'
    )
    project_group.add_argument(
        '--project-mfid', default=None, metavar='MFID',
        help='Canonical project MFID'
    )
    project_group.add_argument(
        '--all-projects', action='store_true', default=False,
        help='Ignore the current project and include every accessible project'
    )
    parser.add_argument(
        '-pid', action=RemovedOptionAction, removed_options={'-pid'},
        replacement='--project-id', dest='project_id', default=argparse.SUPPRESS,
        metavar='ID', help=argparse.SUPPRESS,
    )
    parser.add_argument(
        '--project-scope', choices=PROJECT_SCOPES, default=None, metavar='SCOPE',
        help=f"Project relationship to include: {', '.join(PROJECT_SCOPES)} "
             f"(default: assigned)"
    )
    parser.add_argument(
        '--visibility', choices=VISIBILITIES, default=None, metavar='LEVEL',
        help=f"Restrict results by visibility ({', '.join(VISIBILITIES)})"
    )
    parser.add_argument(
        '--mine', action='store_true', default=False,
        help=f'Only include {resource}s you own'
    )
    parser.add_argument(
        '--owner', default=None, dest='owner_ref', metavar='USER', action='append',
        help='Only include records owned by this user (username, ORCID, MFID, or email); '
             'repeat for any of up to 10 owners'
    )
    parser.add_argument(
        '--created-after', dest='creation_time_gte', default=None, metavar='WHEN',
        help='Created at or after this time (ISO 8601 or YYYY-MM-DD, UTC unless an offset is given)'
    )
    parser.add_argument(
        '--created-before', dest='creation_time_lte', default=None, metavar='WHEN',
        help='Created at or before this time (a bare date includes the whole day)'
    )
    parser.add_argument(
        '--modified-after', dest='modification_time_gte', default=None, metavar='WHEN',
        help='Modified at or after this time'
    )
    parser.add_argument(
        '--modified-before', dest='modification_time_lte', default=None, metavar='WHEN',
        help='Modified at or before this time (a bare date includes the whole day)'
    )
    for flags, dest, metavar, text in _RESOURCE_FILTERS[resource]:
        parser.add_argument(*flags, dest=dest, default=None, metavar=metavar,
                            help=text)
    empty_fields = _EMPTY_FIELDS[resource]
    parser.add_argument(
        '--missing', dest='missing', action='append', default=None,
        choices=empty_fields, metavar='FIELD',
        help=f"Only include records with no value for FIELD "
             f"({', '.join(empty_fields)}); repeatable"
    )


# (flags, dest, metavar, help) for each resource's exact-match filters, shared
# by list and facets. dest is the API query parameter.
_RESOURCE_FILTERS: dict[str, list[tuple[tuple[str, ...], str, str, str]]] = {
    'dataset': [
        (('-m', '--measurement'), 'measurement', 'TYPE',
         'Filter by measurement (exact match)'),
        (('--session',), 'session_name', 'NAME', 'Filter by session name (exact match)'),
        (('--data-format',), 'data_format', 'FORMAT', 'Filter by data format (exact match)'),
        (('--instrument-id',), 'instrument_id', 'ID',
         'Filter by instrument slug (any casing)'),
        (('--instrument-mfid',), 'instrument_mfid', 'MFID',
         'Filter by canonical instrument MFID'),
        (('--sample-mfid',), 'sample_mfid', 'MFID',
         'Only include datasets linked to this sample'),
    ],
    'sample': [
        (('--type',), 'sample_type', 'TYPE',
         'Filter by sample type (exact match, or use * / ? wildcards in list)'),
        (('--dataset-mfid',), 'dataset_mfid', 'MFID',
         'Only include samples linked to this dataset'),
    ],
}

# User-facing field name -> API *_is_null parameter.
_EMPTY_FIELDS = {
    'dataset': ('session', 'measurement', 'data_format', 'instrument',
                'project', 'owner'),
    'sample': ('sample_type', 'project', 'owner'),
}
_EMPTY_FIELD_PARAMS = {
    'session': 'session_name_is_null',
    'measurement': 'measurement_is_null',
    'data_format': 'data_format_is_null',
    'instrument': 'instrument_mfid_is_null',
    'project': 'project_mfid_is_null',
    'owner': 'owner_is_null',
    'sample_type': 'sample_type_is_null',
}


_INGESTOR_CACHE_SECONDS = 24 * 3600
_ingestor_names = None


def ingestor_names(client=None) -> list:
    """Ingestion classes the API offers, for --ingestor completion.

    Read from the API at most once a day per API URL and kept in the cache
    folder, since command-line completion starts a new process on every Tab.
    Falls back to the built-in list when the API cannot be reached.
    """
    import hashlib
    import time
    from ..config import config
    from ..constants import AVAILABLE_INGESTORS

    global _ingestor_names
    if _ingestor_names is not None:
        return _ingestor_names
    try:
        key = hashlib.sha256((config.api_url or '').encode()).hexdigest()[:12]
        cache = config.cache_dir / f'ingestors-{key}.json'
    except Exception:
        cache = None
    try:
        if cache is not None and time.time() - cache.stat().st_mtime < _INGESTOR_CACHE_SECONDS:
            _ingestor_names = json.loads(cache.read_text())
            return _ingestor_names
    except (OSError, ValueError):
        pass
    try:
        if client is None:
            from ..config import get_client
            client = get_client()
        names = sorted(client._request('get', '/ingestors', timeout=(3, 5)))
        if cache is not None:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(names))
        _ingestor_names = names
    except Exception:
        _ingestor_names = list(AVAILABLE_INGESTORS)
    return _ingestor_names


def complete_ingestors(**kwargs):
    """argcomplete completer for --ingestor."""
    return ingestor_names()


def add_upload_arguments(parser) -> None:
    """Add --replace and --no-ingest (and the removed --upload-protocol) to an upload command."""
    parser.add_argument(
        '--upload-protocol', default=None, metavar='MODE',
        action=RemovedOptionAction, reason='every upload uses signed multipart; drop it',
    )
    parser.add_argument(
        '--replace', action='store_true', default=False,
        help='Replace files the dataset already has under the same name with different '
             'content, keeping their MFIDs (on a terminal you are asked otherwise)'
    )
    parser.add_argument(
        '--no-ingest', dest='no_ingest', action='store_true', default=False,
        help='Upload without requesting ingestion; request it later with '
             '"crucible file request-ingestion FILE_MFID"'
    )
    parser.add_argument(
        '--store', metavar='STORE_ID', default=None,
        help='Store to upload new files to (see "crucible stores"); by default the '
             "project's, then the instrument's, then the server's default store"
    )


class upload_session:
    """Apply a command's upload options and progress line to the shared client.

    Restores the previous values afterwards, since the shell keeps one client.
    """

    def __init__(self, client, args):
        self.client = client
        self.values = {
            'upload_progress': UploadProgress(),
            'request_ingestion': not getattr(args, 'no_ingest', False),
            'replace_existing': getattr(args, 'replace', False),
            'upload_store': getattr(args, 'store', None),
        }

    _DEFAULTS = {'upload_progress': None, 'request_ingestion': True,
                 'replace_existing': False, 'upload_store': None}

    def __enter__(self):
        self.saved = {name: getattr(self.client, name, self._DEFAULTS[name])
                      for name in self.values}
        for name, value in self.values.items():
            setattr(self.client, name, value)
        return self.client

    def __exit__(self, *exc):
        for name, value in self.saved.items():
            setattr(self.client, name, value)
        return False


class UploadProgress:
    """One self-updating stderr line per uploading file: bar, percent, size, rate, time left.

    Silent unless stderr is a terminal. Safe to call from upload threads.
    """

    def __init__(self, stream=None, interval: float = 0.2):
        import threading

        self._stream = stream or sys.stderr
        self._enabled = hasattr(self._stream, 'isatty') and self._stream.isatty()
        self._interval = interval
        self._lock = threading.Lock()
        self._started: dict[str, float] = {}
        self._shown: dict[str, float | str] = {}

    def __call__(self, name: str, done: int, total: int) -> None:
        import time

        if not self._enabled or total <= 0:
            return
        with self._lock:
            now = time.monotonic()
            started = self._started.setdefault(name, now)
            finished = done >= total
            shown = self._shown.get(name, 0)
            if isinstance(shown, str):
                return
            if not finished and now - shown < self._interval:
                return
            self._shown[name] = 'done' if finished else now
            elapsed = max(now - started, 1e-6)
            rate = done / elapsed
            left = (total - done) / rate if rate and not finished else 0
            line = (f"{done / total:4.0%}  {_human_bytes(done)}/{_human_bytes(total)}  "
                    f"{_human_bytes(rate)}/s  {_clock(left)} left")
            import shutil
            width = shutil.get_terminal_size((80, 24)).columns
            bar_width = max(10, min(30, width - len(line) - len(name) - 10))
            filled = int(bar_width * done / total)
            label = name if len(name) <= 30 else name[:29] + chr(8230)
            text = f"  {label}  [{'#' * filled}{'.' * (bar_width - filled)}]  {line}"
            self._stream.write('\r' + text[:width - 1].ljust(width - 1))
            if finished:
                self._stream.write('\n')
            self._stream.flush()


def _human_bytes(count: float) -> str:
    for unit in ('B', 'KB', 'MB', 'GB'):
        if count < 1024:
            return f"{count:.0f} {unit}" if unit == 'B' else f"{count:.1f} {unit}"
        count /= 1024
    return f"{count:.1f} TB"


def _clock(seconds: float) -> str:
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def add_limit_arguments(parser, noun: str = 'results', short: bool = False) -> None:
    """Add --limit and --all, defaulting to the default_limit setting."""
    from ..config import config

    parser.add_argument(
        *(('--limit', '-l') if short else ('--limit',)), type=int, default=None, metavar='N',
        help=f'Maximum number of {noun} to show (default: {config.default_limit}, '
             f'from the default_limit setting)'
    )
    parser.add_argument(
        '--all', dest='all_results', action='store_true', default=False,
        help=f'Show every matching {noun}'
    )
    parser.set_defaults(pageable=True)


_PAGE: dict[str, Any] = {'start': 0, 'total': None, 'next': None}


def begin_page(start: int = 0, total=None) -> None:
    """Reset paging state before a list command.

    start is the first record's position; total carries the first page's
    match count, since continued cursor pages do not report it.
    """
    _PAGE.update(start=start, total=total, next=None)


def _known_total(records):
    total = getattr(records, 'total', None)
    return _PAGE['total'] if total is None else total


def next_page():
    """Where the last listing stopped, as {'cursor', 'offset', 'start'}, or None."""
    return _PAGE['next']


def page_kwargs(args) -> dict:
    """List-method keywords that resume the listing args.page points at."""
    page = getattr(args, 'page', None) or {}
    if page.get('cursor'):
        return {'cursor': page['cursor']}
    if page.get('offset'):
        return {'offset': page['offset']}
    return {}


def resolve_limit(args):
    """Return the record limit for a list command, or None for --all."""
    from ..config import config

    if getattr(args, 'all_results', False):
        return None
    limit = getattr(args, 'limit', None)
    return config.default_limit if limit is None else limit


def sort_like(records, key=None, reverse=False):
    """sorted() that keeps a list result's has_more and total."""
    from ..resources.base import ListResult

    return ListResult.like(records, sorted(records, key=key, reverse=reverse))


def count_label(records, shown=None) -> str:
    """Header count such as "50 of 1,234", "51-100 of 1,234", "50+", or "50"."""
    shown = len(records) if shown is None else shown
    total = _known_total(records)
    start = _PAGE['start']
    if start:
        position = f"{start + 1:,}-{start + shown:,}"
        return f"{position} of {total:,}" if total is not None else position
    if total is not None and total > shown:
        return f"{shown:,} of {total:,}"
    if getattr(records, 'has_more', False):
        return f"{shown:,}+"
    return f"{shown:,}"


def print_more_hint(records, limit, args=None, hint=None, allow_all=True) -> None:
    """Say when a listing stopped short of every match, and how to see more.

    A list result that reports has_more is trusted; a plain list is assumed
    truncated when it reached the limit. Script output (--json or a pipe)
    gets the note on stderr so stdout stays pure data.
    """
    from . import term

    has_more = getattr(records, 'has_more', None)
    truncated = has_more if has_more is not None else (
        limit is not None and len(records) >= limit)
    if not truncated:
        return
    start = _PAGE['start']
    next_cursor = getattr(records, 'next_cursor', None)
    next_offset = getattr(records, 'next_offset', None)
    can_continue = bool(next_cursor) or next_offset is not None
    total = _known_total(records)
    if can_continue:
        _PAGE['next'] = {'cursor': next_cursor, 'offset': next_offset,
                         'start': start + len(records), 'total': total}
    remaining = None if total is None else total - start - len(records)
    if remaining is not None and remaining > 0:
        lead = f"{remaining:,} more not shown"
    elif has_more is None:
        lead = f"Showing the first {len(records):,}; there may be more"
    else:
        lead = "More results not shown"
    tips = ([hint] if hint else []) + ['raise --limit N'] + (['use --all'] if allow_all else [])
    if can_continue and hasattr(args, '_shell_state'):
        tips.insert(0, "type 'more' for the next page")
    if len(tips) == 1:
        tips.insert(0, 'refine the query')
    message = f"{lead}. To see them, {', '.join(tips[:-1])}, or {tips[-1]}."
    if getattr(args, 'json', False) or not sys.stdout.isatty():
        print(message, file=sys.stderr)
    else:
        print(f"  {term.dim(chr(8230) + ' ' + message)}")


def add_listing_filters(parser) -> None:
    """Add the list-only ordering options."""
    from ..constants import RESOURCE_SORTS, SORT_DIRECTIONS

    parser.add_argument(
        '--sort',
        choices=RESOURCE_SORTS,
        default=None,
        metavar='FIELD',
        help=f"Order results by {', '.join(RESOURCE_SORTS)} (default: created, newest first)"
    )
    parser.add_argument(
        '--direction',
        choices=SORT_DIRECTIONS,
        default=None,
        metavar='DIR',
        help=f"Sort direction ({', '.join(SORT_DIRECTIONS)}, default: desc for created and updated, asc for name). Requires --sort."
    )


def resolve_list_project(args):
    """Return (project_id, project_mfid) for a list or facets command.

    An explicit --project-id or --project-mfid wins, --all-projects disables
    the current project, and otherwise the current project applies if one is
    set. An instrument filter also skips the current project, because
    instruments are shared across projects, and so does --missing project. Returning (None, None) means
    every accessible project.
    """
    project_id = getattr(args, 'project_id', None)
    project_mfid = getattr(args, 'project_mfid', None)
    if project_id or project_mfid or getattr(args, 'all_projects', False):
        return project_id, project_mfid
    if ((getattr(args, 'instrument_mfid', None) or getattr(args, 'instrument_id', None)
            or 'project' in (getattr(args, 'missing', None) or []))
            and not getattr(args, 'project_scope', None)):
        return None, None
    project_id, _ = resolve_project_context(args)
    return project_id, None


def scope_filter_kwargs(args, client=None) -> dict:
    """Collect the shared selection filters into list() or facets() keywords.

    Includes the resolved project context. A --owner value that is not
    already a canonical ORCID or MFID is resolved through the API, so the
    request always carries the stable identifier.
    """
    kwargs = {}
    project_id, project_mfid = resolve_list_project(args)
    if project_id is not None:
        kwargs['project_id'] = project_id
    if project_mfid is not None:
        kwargs['project_mfid'] = project_mfid
    project_scope = getattr(args, 'project_scope', None)
    if project_scope is not None:
        if project_id is None and project_mfid is None:
            raise ValueError("--project-scope requires a project")
        kwargs['project_scope'] = project_scope
    names = ['visibility', 'creation_time_gte', 'creation_time_lte',
             'modification_time_gte', 'modification_time_lte']
    for filters in _RESOURCE_FILTERS.values():
        names.extend(dest for _, dest, _, _ in filters)
    for name in names:
        value = getattr(args, name, None)
        if value is not None:
            kwargs[name] = value
    owners = getattr(args, 'owner_ref', None)
    if owners:
        if client is None:
            from ..config import get_client
            client = get_client()
        kwargs['owner_ref'] = [resolve_user_id(client, owner) for owner in owners]
    if getattr(args, 'mine', False):
        kwargs['affiliation'] = 'owner'
    for field in getattr(args, 'missing', None) or []:
        kwargs[_EMPTY_FIELD_PARAMS[field]] = True
    return kwargs


def listing_filter_kwargs(args) -> dict:
    """Collect the list-only ordering options into list() keywords.

    Without --sort, request newest-created first explicitly: the server's
    own default orders by MFID, which is not chronological for legacy
    records whose MFIDs predate the time-ordered scheme.
    """
    sort = getattr(args, 'sort', None)
    if sort is None:
        return {'sort': 'created', 'direction': 'desc'}
    kwargs = {'sort': sort}
    direction = getattr(args, 'direction', None)
    if direction is not None:
        kwargs['direction'] = direction
    return kwargs


def display_order(records: list, sort: str | None = None,
                  direction: str | None = None) -> list:
    """Order fetched records for a terminal table.

    The server returns the most relevant records first, newest by default,
    so --limit keeps the newest N. Reversing puts the newest row last, next
    to the prompt. An ascending sort, including the server's default for
    name, is already in reading order.
    """
    if direction is None and sort is not None:
        direction = 'desc' if sort in ('created', 'updated') else 'asc'
    if direction == 'asc':
        return list(records)
    return list(reversed(records))


def group_records(records: list, field) -> list:
    """Split display-ordered records into (value, records) groups.

    field is a record key, or a function returning the group value.

    Groups keep the records' order and are themselves ordered by the
    position of their last record, so the group holding the newest record
    is printed last.
    """
    groups: dict[Any, list] = {}
    last_seen: dict[Any, int] = {}
    for index, record in enumerate(records):
        key = (field(record) if callable(field) else record.get(field)) or None
        groups.setdefault(key, []).append(record)
        last_seen[key] = index
    return [(key, groups[key]) for key in sorted(groups, key=last_seen.__getitem__)]


def register_facets_command(subparsers, resource: str, fields, examples: str):
    """Register a '<resource> facets FIELD' subcommand."""
    from . import term
    from ..constants import FACET_SORTS, SORT_DIRECTIONS

    parser = subparsers.add_parser(
        'facets',
        help=f'Count {resource}s grouped by a field',
        description=f'Group {resource}s into value buckets with counts, '
                    f'without fetching the records themselves',
        formatter_class=term.ColorHelpFormatter,
        epilog=examples,
    )
    parser.add_argument(
        'field',
        metavar='FIELD',
        choices=fields,
        help=f"Field to group by: {', '.join(fields)}"
    )
    parser.add_argument(
        '--sort', choices=FACET_SORTS, default=None, metavar='BY',
        help=f"Order buckets by {', '.join(FACET_SORTS)} (default: value)"
    )
    parser.add_argument(
        '--direction', choices=SORT_DIRECTIONS, default=None, metavar='DIR',
        help=f"Bucket ordering direction ({', '.join(SORT_DIRECTIONS)})"
    )
    parser.add_argument(
        '--limit', '-l', type=int, default=100, metavar='N',
        help='Maximum number of buckets to return (default: 100)'
    )
    add_scope_filters(parser, resource)
    parser.add_argument(
        '--json', action='store_true', default=False,
        help='Output as JSON'
    )
    return parser


def execute_facets_command(args, resource: str):
    """Execute a '<resource> facets FIELD' subcommand."""
    import json
    from . import term
    from ..config import get_client

    try:
        client = get_client()
        filters = scope_filter_kwargs(args, client)

        operations = getattr(client, f'{resource}s')
        response = operations.facets(
            args.field, limit=args.limit, sort=args.sort,
            direction=args.direction, **filters)

        if args.json:
            print(json.dumps(response, indent=2, default=str))
            return

        buckets = response.get('items') or []
        scope = filters.get('project_id') or filters.get('project_mfid')
        scope_label = f" · {scope}" if scope else ''
        term.header(f"{args.field}{scope_label} · {len(buckets)} values")
        if not buckets:
            print(f"  {term.dim(f'No {resource}s matched.')}")
            return

        rows = []
        for bucket in buckets:
            value, label = bucket.get('value'), bucket.get('label')
            if value is None:
                rows.append((term.dim('(none)'), '', bucket.get('count')))
            elif not str(value).strip():
                rows.append((term.dim('(empty)'), '', bucket.get('count')))
            else:
                rows.append((label or value,
                             value if label and label != value else '',
                             bucket.get('count')))
        if any(row[1] for row in rows):
            term.table(rows, ['VALUE', 'ID', 'COUNT'])
        else:
            term.table([(row[0], row[2]) for row in rows], ['VALUE', 'COUNT'])
        if response.get('next_cursor'):
            print(f"\n  {term.dim('More values available; raise --limit to see them.')}")

    except Exception as e:
        fail(f"retrieving {resource} facets", e, args)


def format_relationship_type(link) -> str:
    """Render a link's relationship_type as a dim trailing annotation.

    Links created before typing existed carry no type, so show a dim dash
    rather than dropping the column and making the rows ragged.
    """
    from . import term

    return term.dim(link.get('relationship_type') or '—')


def _interactive_stdin() -> bool:
    return hasattr(sys.stdin, 'isatty') and sys.stdin.isatty()


def _prompt_unavailable(label: str, option: str | None = None) -> NoReturn:
    from . import term

    message = f"Cannot prompt for {label.lower()} because stdin is not interactive."
    if option:
        message += f" Provide {option}."
    print(term.red('Error', stream=sys.stderr), file=sys.stderr)
    print(message, file=sys.stderr)
    raise SystemExit(2)


def _prompt_value(label: str, *, optional: bool = False, default=_NO_DEFAULT,
                  validator=None, option: str | None = None, secret: bool = False,
                  hint: str | None = None):
    from . import term

    if not _interactive_stdin():
        if default is not _NO_DEFAULT:
            value = str(default)
            try:
                return validator(value) if validator else value
            except ValueError as invalid:
                print(term.red('Invalid value', stream=sys.stderr), file=sys.stderr)
                print(str(invalid), file=sys.stderr)
                if option:
                    print(f"Provide {option} to override the configured default.", file=sys.stderr)
                raise SystemExit(2)
        if optional:
            return None
        _prompt_unavailable(label, option)

    if default is not _NO_DEFAULT:
        suffix = term.dim(f" [{default}]")
    elif optional:
        detail = f"optional; {hint}" if hint else "optional"
        suffix = term.dim(f" ({detail})")
    else:
        suffix = term.dim(" (required)")
    if hint and not optional:
        suffix += term.dim(f" ({hint})")
    prompt = f"{term.bold(label)}{suffix}: "

    reader: Callable[[str], str] = input
    if secret:
        import getpass
        reader = getpass.getpass

    while True:
        try:
            value = reader(prompt).strip()
        except EOFError:
            _prompt_unavailable(label, option)
        if not value:
            if default is not _NO_DEFAULT:
                value = str(default)
            if optional:
                return None
            elif default is _NO_DEFAULT:
                error = ValueError(f"{label} is required.")
                print(term.red('Invalid value', stream=sys.stderr), file=sys.stderr)
                print(str(error), file=sys.stderr)
                continue
        if value:
            try:
                return validator(value) if validator else value
            except ValueError as validation_error:
                error = validation_error

        print(term.red('Invalid value', stream=sys.stderr), file=sys.stderr)
        print(str(error), file=sys.stderr)


def prompt_required(label: str, validator=None, option: str | None = None):
    return _prompt_value(label, validator=validator, option=option)


def prompt_optional(label: str, validator=None, default=_NO_DEFAULT,
                    option: str | None = None, hint: str | None = None):
    return _prompt_value(
        label,
        optional=default is _NO_DEFAULT,
        default=default,
        validator=validator,
        option=option,
        hint=hint,
    )


def prompt_secret(label: str, option: str | None = None) -> str:
    return _prompt_value(label, option=option, secret=True)


def prompt_choice(label: str, choices, default=_NO_DEFAULT, option: str | None = None) -> str:
    allowed = tuple(choices)

    def validate(value):
        normalized = value.lower()
        if normalized not in allowed:
            raise ValueError(f"{label} must be one of: {', '.join(allowed)}.")
        return normalized

    return _prompt_value(
        label,
        default=default,
        validator=validate,
        option=option,
        hint='/'.join(allowed),
    )


def prompt_confirm(message: str, *, default: bool = False, option: str | None = None) -> bool:
    from . import term

    if not _interactive_stdin():
        _prompt_unavailable('confirmation', option)

    hint = '[Y/n]' if default else '[y/N]'
    prompt = f"{term.yellow(message)} {term.dim(hint)} "
    while True:
        try:
            response = input(prompt).strip().lower()
        except EOFError:
            _prompt_unavailable('confirmation', option)
        if not response:
            return default
        if response in ('y', 'yes'):
            return True
        if response in ('n', 'no'):
            return False
        print(term.red('Invalid response', stream=sys.stderr), file=sys.stderr)
        print("Enter 'yes' or 'no'.", file=sys.stderr)


def prompt_username(label: str = 'Username') -> str:
    from ..utils.identifiers import validate_username

    return prompt_required(label, validator=validate_username, option='--username')


def validate_email(value: str) -> str:
    email = value.strip().lower()
    if not re.fullmatch(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', email):
        raise ValueError("Email must be a valid address such as user@example.org.")
    return email


def validate_user_reference(value: str) -> str:
    _, normalized = classify_user_reference(value)
    return normalized


def validate_mfid(value: str) -> str:
    from ..utils.identifiers import validate_mfid as validate

    return validate(value)


def validate_orcid(value: str) -> str:
    from ..utils.identifiers import is_orcid

    if not is_orcid(value):
        raise ValueError("ORCID must use the canonical 0000-0000-0000-000X format.")
    return value


def validate_project_ids(value: str) -> str:
    from ..utils.identifiers import validate_slug

    project_ids = [item.strip() for item in value.split(',') if item.strip()]
    if not project_ids:
        raise ValueError("Provide at least one project ID.")
    for project_id in project_ids:
        validate_slug(project_id, 'project')
    return ','.join(project_ids)


def validate_http_url(value: str) -> str:
    from urllib.parse import urlparse

    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise ValueError("URL must be an absolute HTTP or HTTPS URL.")
    return value.rstrip('/')


def install_warning_formatter() -> None:
    import warnings

    def showwarning(message, category, filename, lineno, file=None, line=None):
        show_warning(message)

    warnings.showwarning = showwarning


def fail(action: str, error: Exception, args=None) -> None:
    """Display a structured CLI error and exit with status 1."""
    data = format_cli_error(action, error)
    as_json = not isinstance(args, bool) and getattr(args, 'json', False)
    print_cli_error(data, as_json=as_json)
    debug = args if isinstance(args, bool) else getattr(args, 'debug', False)
    if debug:
        import traceback
        traceback.print_exc()
    sys.exit(1)


def require_capability(client, capability: str, action: str) -> None:
    """Exit early when the caller's account cannot perform an action.

    Checked before interactive prompts so the user is not asked to fill in a
    form the server will reject. An unreadable profile leaves capabilities
    empty, in which case the attempt proceeds and the API decides.
    """
    capabilities = getattr(client, 'capabilities', None)
    if getattr(capabilities, capability, None) is False:
        _not_permitted(action)


def require_elevation(client, action: str) -> None:
    """Exit early when the caller cannot run an always-elevated operation.

    Administrator-only operations request elevation per call, so the
    current privilege mode and its capabilities do not apply; only whether
    the caller may elevate at all does. An unreadable profile lets the API
    decide.
    """
    authorization = getattr(client, 'authorization', None)
    if authorization is None or getattr(authorization, 'platform_role', None) is None:
        return
    if not authorization.can_elevate:
        _not_permitted(action)


def _not_permitted(action: str) -> None:
    from . import term

    print(term.red('Not permitted', stream=sys.stderr), file=sys.stderr)
    print(f"Your account is not permitted to {action}.", file=sys.stderr)
    sys.exit(1)


def parse_user_ref(value: str) -> dict:
    """Sniff a user identifier's format and return a kwargs dict for users.get().

    Canonical person and service-account identifiers come back as ``user_unique_id``.
    """
    reference_kind, normalized = classify_user_reference(value)
    if reference_kind in ('unique_id', 'reference'):
        return {'user_unique_id': normalized}
    return {reference_kind: normalized}


def parse_sa_ref(value: str) -> dict:
    """Sniff a service account identifier's format for service_accounts.get().

    Matches the MFID pattern (26-char Crockford base32) -> unique_id. Otherwise -> username.
    """
    if _MFID_RE.match(value):
        return {'unique_id': value}
    return {'username': value}


def add_user_reference_argument(parser) -> None:
    """Add the --user/-u option shared by member-management commands."""
    parser.add_argument('--user', '-u', metavar='USER', required=True,
                        help='ORCID, MFID, username, or email of the user')


def resolve_user_id(client, value: str) -> str:
    """Resolve a user reference to its unique_id.

    Returns an ORCID- or MFID-shaped value unchanged without an API call.
    Raises ValueError if the identifier doesn't resolve to a user.
    """
    reference_kind, normalized = classify_user_reference(value)
    if reference_kind == 'unique_id':
        return normalized
    user = client.users.get(normalized)
    return user.get('unique_id')


def resolve_sa_id(client, value: str) -> str:
    """Resolve a service account identifier (MFID or username) to its MFID.

    A username could coincidentally match the MFID shape (usernames allow the
    same charset), so an MFID-shaped value that isn't found is retried as a
    username before giving up.
    Raises ValueError if the identifier doesn't resolve to a service account.
    """
    ref = parse_sa_ref(value)
    sa = client.service_accounts.get(**ref)
    if sa is None and 'unique_id' in ref:
        sa = client.service_accounts.get(username=value)
    if sa is None:
        raise ValueError(f"Service account not found: {value}")
    return sa.get('unique_id')


def fetch_projects(client):
    """Return [(project_id, title), ...] for all accessible projects."""
    try:
        return [(p.get('project_id', ''), p.get('title') or '-')
                for p in client.projects.list() if p.get('project_id')]
    except Exception:
        return []


def fetch_deletions(client):
    """Return pending deletion requests, or None if the user lacks permission."""
    try:
        return client.deletions.list(status='pending', scope='reviewable')
    except Exception:
        return None


def fetch_join_requests(client):
    """Return pending join requests the user may review, or None on failure."""
    try:
        return client.access_groups.list_join_requests(
            status='pending', scope='reviewable')
    except Exception:
        return None


def fetch_service_accounts(client):
    """Return all service accounts with their platform roles, or None if the
    user lacks permission."""
    try:
        return client.service_accounts.list_admin()
    except Exception:
        return None


def resolve_usernames(client, orcids):
    """Batch-resolve ORCIDs to usernames. Returns {orcid: username_or_orcid}."""
    orcids = sorted({o for o in orcids if o})
    if not orcids or client is None:
        return {}
    try:
        resolved = client.users.resolve(user_unique_ids=orcids)
    except Exception:
        return {}
    return {orcid: (info.get('username') or orcid) if info else orcid
            for orcid, info in resolved.items()}


def fetch_user_label(client, whoami_info=None):
    """Return a display name for the authenticated user.

    Pass whoami_info to skip a redundant API call when the caller already
    has the result of client.whoami().
    """
    from . import term
    try:
        info = whoami_info if whoami_info is not None else client.whoami()
        user = info.get('user_info', {})
        return term.fmt_name(user, default=info.get('user_unique_id') or '?')
    except Exception:
        return '?'


def fetch_current_project():
    """Return the current project ID from config."""
    try:
        from crucible.config import config
        return config.current_project or None
    except Exception:
        return None


def fetch_project_context():
    """Return the configured project ID and its source."""
    try:
        from crucible.config import config
        project_id = config.current_project or None
        return project_id, config.source('current_project') if project_id else None
    except Exception:
        return None, None


def resolve_project_context(args=None, project_id=None):
    """Return the effective CLI project ID and its source."""
    if project_id:
        return project_id, 'argument'
    shell_state = getattr(args, '_shell_state', None) if args is not None else None
    if shell_state is not None:
        shell_project = shell_state.get('project')
        if shell_project:
            return shell_project, shell_state.get('project_source') or 'config file'
    return fetch_project_context()


def api_environment(api_url):
    """A short name for an API URL: production, staging, or where it points."""
    from urllib.parse import urlparse
    from crucible.config.config import Config
    url = (api_url or '').rstrip('/')
    if url == Config.DEFAULT_API_URL.rstrip('/'):
        return 'production'
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split('/') if p]
    if parsed.hostname == urlparse(Config.DEFAULT_API_URL).hostname:
        if any('staging' in part for part in parts):
            return 'staging'
        return parts[0] if parts else parsed.netloc
    return parsed.netloc or '?'


def fetch_api_label():
    """Return the configured API's short name, for the shell toolbar."""
    try:
        from crucible.config import config
        return api_environment(config.api_url)
    except Exception:
        return '?'


def api_version_note(api_version, client_version):
    """The API version when it deserves a glance, else None.

    That is a pre-release server, or one older than the client's major
    version, which lacks the routes this client relies on.
    """
    if not api_version:
        return None
    version = str(api_version)
    if not re.fullmatch(r'\d+(\.\d+)*', version):
        return version
    try:
        if int(version.split('.')[0]) < int(str(client_version).split('.')[0]):
            return version
    except ValueError:
        return None
    return None


def auth_label(client):
    """'signed in', 'key', or 'key [env]', for the shell toolbar."""
    source = getattr(client, 'credential_source', None)
    if source in ('sign-in', 'this session'):
        return 'signed in'
    if source == 'CRUCIBLE_API_KEY':
        return 'key [env]'
    return 'key' if source else None


def fetch_api_attention():
    """Return whether the configured API differs from the package default."""
    try:
        from crucible.config import config
        from crucible.config.config import Config
        return config.api_url.rstrip('/') != Config.DEFAULT_API_URL.rstrip('/')
    except Exception:
        return False


def explorer_url(resource_id: str, project_id: str, resource_type: str) -> str | None:
    """Build the Crucible Hub URL for a dataset or sample.

    project_id is accepted for older callers and unused: Hub pages are keyed
    by MFID alone. Returns None if hub_url is unset or resource_id is missing.
    """
    base = _hub_base()
    if not base or not resource_id:
        return None
    dtype = 'samples' if resource_type == 'sample' else 'datasets'
    return f"{base}/{dtype}/{resource_id}"


def _hub_base():
    try:
        from crucible.config import config
        return (config.hub_url or '').rstrip('/') or None
    except Exception:
        return None


def project_explorer_url(project_ref: str) -> str | None:
    """Build the Crucible Hub URL for a project, by MFID (preferred) or project ID."""
    base = _hub_base()
    if not base or not project_ref:
        return None
    return f"{base}/projects/{project_ref}"


def instrument_explorer_url(instrument_mfid: str) -> str | None:
    """Build the Crucible Hub URL for an instrument."""
    base = _hub_base()
    if not base or not instrument_mfid:
        return None
    return f"{base}/instruments/{instrument_mfid}"


def user_explorer_url(user_unique_id: str | None) -> str | None:
    """Build the Crucible Hub URL for a user or service account."""
    base = _hub_base()
    if not base or not user_unique_id:
        return None
    return f"{base}/users/{user_unique_id}"


def project_reference(resource):
    """Return the display title, project ID, and Hub URL for a resource."""
    reference = resource.get('project') or {}
    project_id = reference.get('project_id') or resource.get('project_id')
    project_mfid = reference.get('unique_id') or resource.get('project_mfid')
    return (
        reference.get('title'),
        project_id,
        project_explorer_url(project_mfid or project_id),
    )


def instrument_reference(resource):
    """Return the display name, instrument ID, and Hub URL for a dataset."""
    reference = resource.get('instrument') or {}
    instrument_mfid = reference.get('unique_id')
    return (
        reference.get('instrument_name') or resource.get('instrument_name'),
        reference.get('instrument_id') or resource.get('instrument_id'),
        instrument_explorer_url(instrument_mfid),
    )


def cast_value(value: str):
    """Auto-cast a string value to int, float, bool, or string."""
    if value.lower() == 'true':
        return True
    if value.lower() == 'false':
        return False
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    return value


def load_metadata(value: str) -> dict:
    """Parse a metadata arg: JSON string or path to a JSON file.

    Args:
        value: Raw string from --metadata CLI argument.

    Returns:
        dict: Parsed metadata.

    Raises:
        ValueError: If the string is not valid JSON and no such file exists.
    """
    import json
    from pathlib import Path
    p = Path(value)
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in file {p}: {e}") from e
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        raise ValueError(f"'{value}' is not valid JSON and no such file exists.")


def show_scientific_metadata(sci_md):
    """Display scientific metadata dict under a subheader."""
    from . import term
    term.subheader(f"Scientific Metadata ({len(sci_md) if sci_md else 0} fields)")
    if not sci_md:
        print(f"  {term.dim('(none)')}")
        return
    max_key = max(len(k) for k in sci_md)
    for k, v in sorted(sci_md.items()):
        if isinstance(v, dict):
            print(f"  {k}:")
            for kk, vv in sorted(v.items()):
                print(f"    {kk}: {vv}")
        elif isinstance(v, list) and len(v) > 8:
            print(f"  {k:<{max_key}}  <list with {len(v)} items>")
        else:
            print(f"  {k:<{max_key}}  {v}")


def cache_resource(shell_state, client, data, rtype, resource_id, **flags):
    """Cache a fetched resource in the shell state and start background prefetches.

    For datasets, prefetches links, keywords, associated files, and download
    links in parallel so Alt+V / Alt+G can re-render without extra API calls.
    For samples, only links are prefetched.

    Args:
        shell_state: The shell's mutable state dict (args._shell_state), or
                     None when running outside the interactive shell.
        client:      CrucibleClient instance.
        data:        The fetched resource dict.
        rtype:       Resource type string, 'dataset' or 'sample'.
        resource_id: MFID of the resource.
        **flags:     Additional keys stored in last_resource (verbose, graph,
                     include_metadata, etc.).
    """
    if shell_state is None:
        return

    # Track recently visited MFIDs for shell tab completion.
    recent = shell_state.get('recent_mfids')
    if recent is not None:
        name_key = {'dataset': 'dataset_name', 'sample': 'sample_name',
                    'instrument': 'instrument_name'}.get(rtype, 'name')
        name = data.get(name_key) or ''
        for i, (uid, _, _) in enumerate(recent):
            if uid == resource_id:
                del recent[i]
                break
        recent.appendleft((resource_id, name, rtype))

    if rtype == 'dataset':
        pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='prefetch')
        futures = {
            '_keywords_future': pool.submit(client.datasets.list_keywords, resource_id),
            '_files_future':    pool.submit(client.datasets.list_files, resource_id),
            '_dl_links_future': pool.submit(client.datasets.get_download_links, resource_id),
        }
        if not data.get('links'):
            futures['_links_future'] = pool.submit(client.get_links, resource_id)
    elif rtype == 'sample':
        futures = {}
        if not data.get('links'):
            pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='prefetch')
            futures['_links_future'] = pool.submit(client.get_links, resource_id)
    else:
        futures = {}

    if futures:
        pool.shutdown(wait=False)
    shell_state['last_resource'] = {
        'data': data, 'type': rtype, **futures, **flags
    }


def show_transfer_ownership(result, confirm: bool) -> None:
    """Print the preview or outcome of a BaseResource.transfer_ownership() call."""
    from . import term
    prev = result.previous_owner
    prev_name = term.fmt_name(prev.model_dump(), default=prev.unique_id) if prev else '-'
    new_name = term.fmt_name(result.new_owner.model_dump(), default=result.new_owner.unique_id)
    if confirm:
        term.success(f"Ownership of {result.resource_mfid} transferred: {prev_name} -> {new_name}")
    else:
        logger.info(f"Preview: ownership of {result.resource_mfid} would transfer from {prev_name} to {new_name}")
        logger.info("Re-run with --confirm to execute.")


_ROLE_RANK = {'owner': 5, 'admin': 4, 'editor': 3, 'contributor': 2, 'viewer': 1}


def sort_members(members) -> list:
    """Sort a list of ProjectMember objects (or user/role dicts) by role rank
    (owner first, per the VIEWER < CONTRIBUTOR < EDITOR < ADMIN < OWNER
    hierarchy), then alphabetically by name/username. Unrecognized roles sort last.
    """
    from . import term

    def key(m):
        d = m.model_dump() if hasattr(m, 'model_dump') else m
        rank = _ROLE_RANK.get((d.get('role') or '').lower(), 0)
        name = term.fmt_name(d, default='') or ''
        return (-rank, name.lower())

    return sort_like(members, key=key)


def show_reassign_project(result, confirm: bool) -> None:
    """Print the preview or outcome of a BaseResource.reassign_project() call."""
    prev = result.previous_project_id or '-'
    if confirm:
        from . import term
        term.success(f"{result.resource_id} moved from project '{prev}' to '{result.new_project_id}'")
    else:
        logger.info(f"Preview: {result.resource_id} would move from project '{prev}' to '{result.new_project_id}'")
        logger.info("Re-run with --confirm to execute.")
