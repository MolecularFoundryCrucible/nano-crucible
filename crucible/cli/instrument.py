#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Instrument subcommand for Crucible CLI.

Provides instrument-related operations: list, get.
"""

import sys
import json
import logging

logger = logging.getLogger(__name__)

from . import term
from .helpers import RemovedOptionAction
from .helpers import add_limit_arguments, count_label, print_more_hint, resolve_limit, page_kwargs
from ..config import config as _config
from ..constants import INSTRUMENT_SORTS, SORT_DIRECTIONS

try:
    import argcomplete
    ARGCOMPLETE_AVAILABLE = True
except ImportError:
    ARGCOMPLETE_AVAILABLE = False


def register_subcommand(subparsers):
    """
    Register the instrument subcommand with the main parser.

    Args:
        subparsers: The subparsers object from argparse
    """
    parser = subparsers.add_parser(
        'instrument',
        help='Instrument operations (list, get, create)',
        description='Manage Crucible instruments',
    )

    # Instrument subcommands
    instrument_subparsers = parser.add_subparsers(
        title='instrument commands',
        dest='instrument_command',
        help='Available instrument operations'
    )

    # Register individual instrument commands
    _register_list(instrument_subparsers)
    _register_search(instrument_subparsers)
    _register_search_metadata(instrument_subparsers)
    _register_get(instrument_subparsers)
    _register_create(instrument_subparsers)
    _register_update(instrument_subparsers)
    _register_set_status(instrument_subparsers)
    _register_edit(instrument_subparsers)
    _register_transfer_ownership(instrument_subparsers)
    _register_list_service_accounts(instrument_subparsers)
    _register_bind_sa(instrument_subparsers)
    _register_unbind_sa(instrument_subparsers)
    _register_member_commands(instrument_subparsers)
    from ._access import register_access_commands
    register_access_commands(
        instrument_subparsers, 'instruments', id_metavar='INSTRUMENT',
        grants_moved_to="'crucible instrument add-user', 'update-user-role', or 'remove-user'")
    from ._settings import register_settings_command
    register_settings_command(instrument_subparsers, 'instruments', 'instrument', 'INSTRUMENT')


def _register_member_commands(subparsers):
    """Register list-users, add-user, remove-user, and update-user-role, named like the project commands."""
    from crucible.resources.instruments import INSTRUMENT_MEMBER_ROLES
    from .helpers import add_user_reference_argument

    roles = INSTRUMENT_MEMBER_ROLES
    note = "Every member reads the datasets assigned to the instrument."

    parser = subparsers.add_parser(
        'list-users', help='List the instrument members',
        description=f'List the instrument members, owner first. {note}')
    parser.add_argument('instrument', metavar='INSTRUMENT', help='Instrument MFID or instrument_id')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_list_users)

    parser = subparsers.add_parser(
        'add-user', help='Add a member to an instrument',
        description=f'Add a member (requires admin on the instrument; '
                    f'you cannot grant above your own role). {note}',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument add-user titan --user jdoe
    crucible instrument add-user titan --user jdoe --role editor
""")
    parser.add_argument('instrument', metavar='INSTRUMENT', help='Instrument MFID or instrument_id')
    add_user_reference_argument(parser)
    parser.add_argument('--role', choices=roles, default='viewer',
                        help='viewer reads datasets; editor also edits details; admin also '
                             'changes status, binds service accounts, and manages members '
                             '(default: viewer)')
    parser.set_defaults(func=_execute_add_user)

    parser = subparsers.add_parser(
        'remove-user', help='Remove a member from an instrument',
        description='Remove a member (requires admin on the instrument, except to remove yourself)')
    parser.add_argument('instrument', metavar='INSTRUMENT', help='Instrument MFID or instrument_id')
    add_user_reference_argument(parser)
    parser.set_defaults(func=_execute_remove_user)

    parser = subparsers.add_parser(
        'update-user-role', help="Change a member's role",
        description="Change a member's role (requires admin on the instrument)")
    parser.add_argument('instrument', metavar='INSTRUMENT', help='Instrument MFID or instrument_id')
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, or username')
    parser.add_argument('role', choices=roles, help='New role')
    parser.set_defaults(func=_execute_update_user_role)


def _require_manage_access(client, instrument_ref):
    """Exit before a doomed request when the caller cannot manage access."""
    instrument = client.instruments.get(instrument_ref, include_owner=False)
    capabilities = instrument.get('capabilities') or {}
    if capabilities.get('can_manage_access') is False:
        print(term.red('Not permitted', stream=sys.stderr), file=sys.stderr)
        print("You need admin on this instrument to manage its members.",
              file=sys.stderr)
        sys.exit(1)
    return instrument['unique_id']


def _execute_list_users(args):
    from crucible.config import get_client
    from .helpers import fail
    try:
        members = get_client().instruments.list_users(args.instrument)
        if members is None:
            logger.error("Members are visible only to instrument members and "
                         "platform administrators.")
            sys.exit(1)
        if getattr(args, 'json', False):
            print(json.dumps([m.model_dump(mode='json') for m in members], indent=2, default=str))
            return
        term.header(f"Members · {args.instrument} ({len(members)})")
        _member_table(members)
    except Exception as e:
        fail("listing instrument members", e, args)


def _execute_add_user(args):
    from crucible.config import get_client
    from .helpers import fail
    try:
        client = get_client()
        mfid = _require_manage_access(client, args.instrument)
        client.instruments.add_user(mfid, args.user, args.role)
        term.success(f"{args.user} is now {args.role} on {args.instrument}", args)
    except Exception as e:
        fail("adding instrument member", e, args)


def _execute_remove_user(args):
    from crucible.config import get_client
    from .helpers import fail
    try:
        client = get_client()
        client.instruments.remove_user(args.instrument, args.user)
        term.success(f"Removed {args.user} from {args.instrument}", args)
    except Exception as e:
        fail("removing instrument member", e, args)


def _execute_update_user_role(args):
    from crucible.config import get_client
    from .helpers import fail
    try:
        client = get_client()
        mfid = _require_manage_access(client, args.instrument)
        client.instruments.update_user_role(mfid, args.user, args.role)
        term.success(f"{args.user} is now {args.role} on {args.instrument}", args)
    except Exception as e:
        fail("updating instrument member role", e, args)


def _register_list(subparsers):
    """Register the 'instrument list' subcommand."""
    parser = subparsers.add_parser(
        'list',
        help='List instruments',
        description='List instruments (active by default)'
    )

    add_limit_arguments(parser, 'instruments')

    parser.add_argument(
        '--include-metadata',
        action='store_true',
        dest='include_metadata',
        help='Include scientific metadata in results'
    )

    parser.add_argument(
        '--status',
        choices=['active', 'maintenance', 'decommissioned'],
        help='Filter by lifecycle status (default: active)'
    )
    parser.add_argument(
        '--mine', action='store_true', default=False,
        help='Only instruments you own or are a member of'
    )
    parser.add_argument(
        '--sort',
        choices=INSTRUMENT_SORTS,
        help='Sort by instrument_id, name, created, or updated'
    )
    parser.add_argument(
        '--direction',
        choices=SORT_DIRECTIONS,
        help='Sort direction (dates default desc, everything else asc); requires --sort'
    )
    for flag, dest, text in (
        ('--manufacturer', 'manufacturer', 'Filter by manufacturer (exact match)'),
        ('--model', 'model', 'Filter by model (exact match)'),
        ('--location', 'location', 'Filter by location (exact match)'),
        ('--type', 'instrument_type', 'Filter by instrument type (exact match)'),
    ):
        parser.add_argument(flag, dest=dest, default=None, metavar='VALUE', help=text)
    parser.add_argument('--owner', dest='owner_ref', default=None, metavar='USER', action='append',
                        help='Filter by owner (username, ORCID, MFID, or email); '
                             'repeat for any of up to 10 owners')

    parser.add_argument(
        '--json',
        action='store_true',
        default=False,
        help='Output as JSON array'
    )

    parser.set_defaults(func=_execute_list)


def _register_get(subparsers):
    """Register the 'instrument get' subcommand."""
    parser = subparsers.add_parser(
        'get',
        help='Get instrument by MFID or instrument slug',
        description='Retrieve an instrument by canonical MFID or exact instrument_id slug'
    )

    instrument_arg = parser.add_argument(
        'instrument',
        metavar='INSTRUMENT',
        help='Instrument MFID or instrument_id slug'
    )
    # Disable file completion for instrument name/ID
    if ARGCOMPLETE_AVAILABLE:
        instrument_arg.completer = argcomplete.completers.SuppressCompleter()

    parser.add_argument(
        '--by-id',
        action=RemovedOptionAction,
        nargs=0,
        default=False,
        reason='MFIDs and instrument IDs are told apart automatically, so drop it'
    )

    parser.add_argument(
        '--include-metadata',
        action='store_true',
        dest='include_metadata',
        help='Include scientific metadata in output'
    )
    parser.add_argument(
        '--include-members',
        action='store_true',
        dest='include_members',
        help='Include the members, owner first (shown only to members)'
    )

    parser.add_argument(
        '--json',
        action='store_true',
        default=False,
        help='Output as JSON'
    )

    parser.set_defaults(func=_execute_get)


def _register_create(subparsers):
    """Register the 'instrument create' subcommand."""
    parser = subparsers.add_parser(
        'create',
        help='Create a new instrument',
        description='Register a new instrument as an authenticated human user',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    # Interactive mode (prompts for input)
    crucible instrument create

    # Command-line mode
    crucible instrument create -n "titan" --instrument-id titan --location "Building 67"
    crucible instrument create -n "titan" --instrument-id titan --owner roncofaber --location "Building 67" \\
        --manufacturer "FEI" --model "Titan 80-300" --type "TEM"
"""
    )

    parser.add_argument(
        '-n', '--name',
        dest='instrument_name',
        metavar='NAME',
        help='Instrument name. If not provided, will prompt interactively.'
    )
    parser.add_argument(
        '--instrument-id',
        dest='instrument_id',
        metavar='ID',
        help='Unique instrument slug (required). If not provided, will prompt interactively.'
    )
    parser.add_argument(
        '--owner',
        metavar='OWNER',
        help='ORCID, MFID, username, or email of owner (default: authenticated identity)'
    )
    parser.add_argument(
        '--location',
        metavar='LOCATION',
        help='Instrument location. If not provided, will prompt interactively.'
    )
    parser.add_argument(
        '--manufacturer',
        metavar='MANUFACTURER',
        help='Instrument manufacturer (optional)'
    )
    parser.add_argument(
        '--model',
        metavar='MODEL',
        help='Instrument model (optional)'
    )
    parser.add_argument(
        '--type',
        dest='instrument_type',
        metavar='TYPE',
        help='Instrument type (optional)'
    )
    parser.add_argument(
        '--description',
        metavar='TEXT',
        help='Instrument description (optional)'
    )
    parser.add_argument(
        '--metadata',
        dest='metadata',
        metavar='JSON',
        help='Scientific metadata as JSON string or path to JSON file'
    )
    parser.set_defaults(func=_execute_create)


def _execute_create(args):
    """Execute the 'instrument create' subcommand."""
    from crucible.config import get_client
    from .helpers import (prompt_optional, prompt_required, require_capability,
                          validate_user_reference)
    from ..utils.identifiers import validate_slug

    require_capability(get_client(), 'can_register_instrument',
                       'register instruments')

    instrument_name = args.instrument_name
    instrument_id = args.instrument_id
    owner = args.owner
    location = args.location

    interactive = instrument_name is None or instrument_id is None or location is None
    if interactive:
        term.header("Create Instrument")
        print("")

    if instrument_name is None:
        instrument_name = prompt_required("Instrument name", option='--name')

    if instrument_id is None:
        instrument_id = prompt_required(
            "Instrument ID",
            validator=lambda value: validate_slug(value, 'instrument'),
            option='--instrument-id',
        )

    if location is None:
        location = prompt_required("Location", option='--location')

    manufacturer = args.manufacturer
    model = args.model
    instrument_type = args.instrument_type
    description = args.description

    if interactive:
        if manufacturer is None:
            manufacturer = prompt_optional("Manufacturer")
        if model is None:
            model = prompt_optional("Model")
        if instrument_type is None:
            instrument_type = prompt_optional("Type")
        if description is None:
            description = prompt_optional("Description")

    metadata_dict = None
    if getattr(args, 'metadata', None):
        from .helpers import load_metadata
        try:
            metadata_dict = load_metadata(args.metadata)
        except ValueError as e:
            logger.error(str(e))
            sys.exit(1)

    try:
        from crucible.models import Instrument
        if owner is not None:
            owner = validate_user_reference(owner)
        client = get_client()

        instrument = Instrument(
            instrument_name=instrument_name,
            instrument_id=instrument_id,
            owner=owner,
            location=location,
            manufacturer=manufacturer,
            model=model,
            instrument_type=instrument_type,
            description=description,
        )

        result = client.instruments.create(instrument, scientific_metadata=metadata_dict)

        term.success("Instrument created", args)
        _show_instrument(result)

    except Exception as e:
        from .helpers import fail
        fail("creating instrument", e, args)


def _execute_list(args):
    """Execute the 'instrument list' subcommand."""
    from crucible.config import get_client
    try:
        from .helpers import resolve_user_id
        client = get_client()
        filters = {name: getattr(args, name, None)
                   for name in ('manufacturer', 'model', 'location', 'instrument_type')}
        filters = {k: v for k, v in filters.items() if v is not None}
        if getattr(args, 'owner_ref', None):
            filters['owner_ref'] = [resolve_user_id(client, owner) for owner in args.owner_ref]
        if getattr(args, 'mine', False):
            filters['affiliation'] = ['owner', 'member']
        instruments = client.instruments.list(
            limit=resolve_limit(args), **page_kwargs(args),
            include_metadata=getattr(args, 'include_metadata', False) or _config.include_metadata,
            include_owner=True,
            status=getattr(args, 'status', None),
            sort=getattr(args, 'sort', None),
            direction=getattr(args, 'direction', None),
            **filters,
        )

        if getattr(args, 'json', False):
            print_more_hint(instruments, resolve_limit(args), args)
            print(json.dumps(instruments, indent=2, default=str))
            return

        scope = ' · mine' if getattr(args, 'mine', False) else ''
        term.header(f"Instruments{scope} ({count_label(instruments)})")
        if not instruments:
            print(f"  {term.dim('No instruments found.')}")
        else:
            from .helpers import instrument_explorer_url
            def _instrument_row(instrument):
                uid = instrument.get('unique_id')
                instrument_id = instrument.get('instrument_id') or '-'
                url = instrument_explorer_url(uid)
                first = term.navigation_link(instrument.get('instrument_name'), url)
                if first is None and instrument_id != '-':
                    first = term.navigation_link(instrument_id, url)
                return (
                    first or '-',
                    instrument_id,
                    term.fmt_owner(instrument) or '-',
                    term.status_label(instrument.get('status')),
                    term.role_label(instrument.get('role'), owner_label='owner'),
                )
            rows = [_instrument_row(instrument) for instrument in instruments]
            term.table(rows, ['Name', 'Instrument ID', 'Owner', 'Status', 'My role'],
                       max_widths=[24, 25, 25, 12, 13],
                       min_widths=[4, 25, 5, 6, 4])
            print_more_hint(instruments, resolve_limit(args), args)

    except Exception as e:
        from .helpers import fail
        fail("listing instruments", e, args)


def _show_instrument(instrument, include_metadata=False, include_members=False):
    """Display instrument fields."""
    _p = term.field_printer(14)

    from .helpers import instrument_explorer_url

    term.header("Instrument")
    uid = instrument.get('unique_id')
    instrument_url = instrument_explorer_url(uid)
    name = instrument.get('instrument_name')
    _p("Name",          term.bold(name) if name else term.dim('-'))
    _p("Instrument ID", instrument.get('instrument_id'))
    _p("MFID",          term.mfid_link(uid, instrument_url))
    _p("Type",         instrument.get('instrument_type'))
    _p("Manufacturer", instrument.get('manufacturer'))
    _p("Model",        instrument.get('model'))
    _p("Location",     instrument.get('location'))
    _p("Description",  instrument.get('description'))
    if instrument.get('other_id'):
        _p("Other ID",     f"{instrument['other_id']}  ({instrument.get('other_id_source', '')})")

    term.subheader("Access")
    _p("Owner",  term.fmt_owner(instrument))
    _p("Status", term.status_label(instrument.get('status')))
    _p("My role", term.role_label(instrument.get('role'), owner_label='owner'))

    if include_members:
        members = instrument.get('members')
        if members is None:
            _p("Members", term.dim('(visible only to members)'))
        else:
            term.subheader(f"Members ({len(members)})")
            _member_table(members)

    timing = (
        ("Created", instrument.get('creation_time')),
        ("Modified", instrument.get('modification_time')),
    )
    if any(value for _, value in timing):
        term.subheader("Timing")
        for label, value in timing:
            if value:
                _p(label, term.fmt_ts(value))

    if include_metadata:
        from .helpers import show_scientific_metadata
        show_scientific_metadata(instrument.get('scientific_metadata'))


def _member_table(members):
    """Print the instrument members as a table, owner first."""
    from crucible.models import ProjectMember

    if not members:
        print(f"  {term.dim('No members with a role on this instrument.')}")
        return
    rows = []
    for member in members:
        m = member if isinstance(member, ProjectMember) else ProjectMember.model_validate(member)
        name = term.user_link(term.fmt_name(m.model_dump(), default='-', fallback_username=False),
                              m.unique_id)
        rows.append((m.username or m.unique_id or '-', name,
                     term.role_label(m.role, owner_label='owner')))
    term.table(rows, ['Username', 'Name', 'Role'], max_widths=[25, 25, 12])


def _execute_get(args):
    """Execute the 'instrument get' subcommand."""
    from crucible.config import get_client
    include_metadata = getattr(args, 'include_metadata', False) or _config.include_metadata
    try:
        client = get_client()

        instrument = client.instruments.get(
            args.instrument,
            include_metadata=include_metadata,
            include_members=getattr(args, 'include_members', False),
        )

        if instrument is None:
            logger.error(f"Instrument not found: {args.instrument}")
            sys.exit(1)

        if getattr(args, 'json', False):
            import json
            print(json.dumps(instrument, indent=2, default=str))
        else:
            _show_instrument(instrument, include_metadata=include_metadata,
                             include_members=getattr(args, 'include_members', False))

    except Exception as e:
        from .helpers import fail
        fail("retrieving instrument", e, args)


def _register_update(subparsers):
    """Register the 'instrument update' subcommand."""
    parser = subparsers.add_parser(
        'update',
        help='Update an instrument record or scientific metadata',
        description='Partially update an instrument record (requires editor permission)',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument update MFID001 --location "Building 67, Room 101"
    crucible instrument update MFID001 --model "Titan 80-300"
    crucible instrument update MFID001 --instrument-id new-instrument-id
    crucible instrument update MFID001 --metadata '{"voltage_kv": 300, "cs_mm": 1.2}'
    crucible instrument update MFID001 --metadata metadata.json
    crucible instrument update MFID001 --metadata metadata.json --overwrite
"""
    )
    uid_arg = parser.add_argument(
        'unique_id', metavar='INSTRUMENT', help='Instrument MFID or instrument_id'
    )
    if ARGCOMPLETE_AVAILABLE:
        uid_arg.completer = argcomplete.completers.SuppressCompleter()
    parser.add_argument('--name',         dest='instrument_name',  metavar='NAME',  help='Instrument name')
    parser.add_argument('--instrument-id', dest='instrument_id',   metavar='ID',
                        help='Rename the instrument to a new instrument ID')
    parser.add_argument('--location',     dest='location',         metavar='LOC',   help='Instrument location')
    parser.add_argument('--manufacturer', dest='manufacturer',     metavar='MFR',   help='Manufacturer')
    parser.add_argument('--model',        dest='model',            metavar='MODEL', help='Model')
    parser.add_argument('--type',         dest='instrument_type',  metavar='TYPE',  help='Instrument type')
    parser.add_argument('--description',  dest='description',      metavar='TEXT',  help='Description')
    parser.add_argument('--metadata',     dest='metadata',         metavar='JSON',
                        help='Scientific metadata as JSON string or path to JSON file')
    parser.add_argument('--overwrite',    action='store_true',
                        help='Replace all existing scientific metadata instead of merging (only with --metadata)')
    parser.set_defaults(func=_execute_update)


def _execute_update(args):
    """Execute the 'instrument update' subcommand."""
    from crucible.config import get_client

    fields = {k: v for k, v in {
        'instrument_name': args.instrument_name,
        'instrument_id':   getattr(args, 'instrument_id', None),
        'location':        args.location,
        'manufacturer':    args.manufacturer,
        'model':           args.model,
        'instrument_type': args.instrument_type,
        'description':     args.description,
    }.items() if v is not None}

    has_metadata = bool(getattr(args, 'metadata', None))

    if not fields and not has_metadata:
        logger.error("No fields to update. Provide at least one of: --name, --instrument-id, --location, --manufacturer, --model, --type, --description, --metadata")
        sys.exit(1)

    metadata_dict = None
    if has_metadata:
        from .helpers import load_metadata
        try:
            metadata_dict = load_metadata(args.metadata)
        except ValueError as e:
            logger.error(f"Error: {e}")
            sys.exit(1)

    try:
        client = get_client()
        target = args.unique_id

        if fields:
            result = client.instruments.update(args.unique_id, **fields)
            term.success("Instrument updated", args)
            _show_instrument(result)
            target = result.get('unique_id') or target

        if metadata_dict is not None:
            overwrite = getattr(args, 'overwrite', False)
            client.instruments.update_scientific_metadata(target, metadata_dict, overwrite=overwrite)
            action = "replaced" if overwrite else "updated"
            term.success(f"Scientific metadata {action} for instrument {args.unique_id}", args)

    except Exception as e:
        from .helpers import fail
        fail("updating instrument", e, args)


def _register_transfer_ownership(subparsers):
    """Register the 'instrument transfer-ownership' subcommand."""
    parser = subparsers.add_parser(
        'transfer-ownership',
        help='Transfer ownership of an instrument',
        description='Preview or execute an ownership transfer (requires --confirm to execute)',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument transfer-ownership titan newowner@example.com
    crucible instrument transfer-ownership titan newowner@example.com --confirm
"""
    )
    parser.add_argument('instrument_mfid', metavar='INSTRUMENT', help='Instrument MFID or instrument_id')
    parser.add_argument(
        'new_owner', metavar='NEW_OWNER',
        help='ORCID, MFID, username, or email of the new owner',
    )
    parser.add_argument(
        '--confirm', action='store_true',
        help='Execute the transfer (default: preview only)',
    )
    parser.set_defaults(func=_execute_transfer_ownership)


def _execute_transfer_ownership(args):
    """Execute the 'instrument transfer-ownership' subcommand."""
    from crucible.config import get_client
    from .helpers import fail, show_transfer_ownership

    try:
        client = get_client()
        result = client.instruments.transfer_ownership(
            args.instrument_mfid, args.new_owner, confirm=args.confirm,
        )
        show_transfer_ownership(result, args.confirm)
    except Exception as e:
        fail("transferring instrument ownership", e, args)


def _register_set_status(subparsers):
    parser = subparsers.add_parser(
        'set-status',
        help='Change an instrument lifecycle status',
        description='Set an instrument to active, maintenance, or decommissioned',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument set-status titan maintenance
""",
    )
    parser.add_argument('instrument_mfid', metavar='INSTRUMENT', help='Instrument MFID or instrument_id')
    parser.add_argument(
        'status',
        choices=['active', 'maintenance', 'decommissioned'],
        help='New lifecycle status',
    )
    parser.set_defaults(func=_execute_set_status)


def _execute_set_status(args):
    from crucible.config import get_client
    from .helpers import fail

    try:
        instrument = get_client().instruments.set_status(
            args.instrument_mfid, args.status)
        term.success(
            f"Instrument {args.instrument_mfid} status changed to {args.status}", args)
        _show_instrument(instrument)
    except Exception as e:
        fail("changing instrument status", e, args)


def _register_list_service_accounts(subparsers):
    parser = subparsers.add_parser(
        'list-service-accounts',
        help='List service accounts bound to an instrument',
        description='List the instrument operator service accounts',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument list-service-accounts titan
""",
    )
    parser.add_argument('instrument_mfid', metavar='INSTRUMENT', help='Instrument MFID or instrument_id')
    parser.set_defaults(func=_execute_list_service_accounts)


def _service_account_rows(members):
    return [
        (
            member.username or '-',
            term.fmt_name(member.model_dump(), default='-', fallback_username=False),
            term.cyan(member.unique_id) if member.unique_id else '-',
            term.role_label(member.role, owner_label='owner'),
        )
        for member in members
    ]


def _execute_list_service_accounts(args):
    from crucible.config import get_client
    from .helpers import fail, sort_members

    try:
        members = sort_members(
            get_client().instruments.list_service_accounts(args.instrument_mfid))
        term.header(f"Instrument Service Accounts ({len(members)})")
        if not members:
            print(f"  {term.dim('No service accounts found.')}")
            return
        rows = _service_account_rows(members)
        term.table(
            rows,
            ['Username', 'Name', 'MFID', 'Role'],
            max_widths=[25, 25, 26, 12],
            min_widths=[24, 4, 26, 6],
        )
    except Exception as e:
        fail("listing instrument service accounts", e, args)


def _register_bind_sa(subparsers):
    """Register the 'instrument bind-sa' subcommand."""
    parser = subparsers.add_parser(
        'bind-sa',
        help='Bind a service account as an instrument operator',
        description='Grant a service account operator standing on an instrument',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument bind-sa MFID001 sa-unique-id
"""
    )
    uid_arg = parser.add_argument(
        'instrument_mfid', metavar='INSTRUMENT', help='Instrument MFID or instrument_id'
    )
    if ARGCOMPLETE_AVAILABLE:
        uid_arg.completer = argcomplete.completers.SuppressCompleter()
    parser.add_argument('sa_id', metavar='SA_ID', help='Service account unique ID')
    parser.set_defaults(func=_execute_bind_sa)


def _execute_bind_sa(args):
    """Execute the 'instrument bind-sa' subcommand."""
    from crucible.config import get_client
    from .helpers import fail, sort_members

    try:
        client = get_client()
        members = sort_members(client.instruments.bind_service_account(args.instrument_mfid, args.sa_id))
        term.success(f"Service account {args.sa_id} bound to instrument {args.instrument_mfid}", args)
        rows = _service_account_rows(members)
        term.table(rows, ['Username', 'Name', 'ID', 'Role'], max_widths=[25, 25, 30, 12])
    except Exception as e:
        fail("binding service account", e, args)


def _register_unbind_sa(subparsers):
    """Register the 'instrument unbind-sa' subcommand."""
    parser = subparsers.add_parser(
        'unbind-sa',
        help='Remove a service account as an instrument operator',
        description='Revoke a service account operator standing on an instrument',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument unbind-sa MFID001 sa-unique-id
"""
    )
    uid_arg = parser.add_argument(
        'instrument_mfid', metavar='INSTRUMENT', help='Instrument MFID or instrument_id'
    )
    if ARGCOMPLETE_AVAILABLE:
        uid_arg.completer = argcomplete.completers.SuppressCompleter()
    parser.add_argument('sa_id', metavar='SA_ID', help='Service account unique ID')
    parser.set_defaults(func=_execute_unbind_sa)


def _execute_unbind_sa(args):
    """Execute the 'instrument unbind-sa' subcommand."""
    from crucible.config import get_client
    from .helpers import fail, sort_members

    try:
        client = get_client()
        members = sort_members(client.instruments.unbind_service_account(args.instrument_mfid, args.sa_id))
        term.success(f"Service account {args.sa_id} unbound from instrument {args.instrument_mfid}", args)
        rows = _service_account_rows(members)
        term.table(rows, ['Username', 'Name', 'ID', 'Role'], max_widths=[25, 25, 30, 12])
    except Exception as e:
        fail("unbinding service account", e, args)


def _instrument_updatable_fields():
    """Return ordered list of fields that can be updated on an instrument."""
    from .schema import INSTRUMENT_FIELDS, editable_keys
    return editable_keys(INSTRUMENT_FIELDS)


def _register_edit(subparsers):
    """Register the 'instrument edit' subcommand."""
    parser = subparsers.add_parser(
        'edit',
        help='Edit instrument fields interactively',
        description='Open instrument fields in $EDITOR and update on save',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument edit MFID001
    EDITOR=vim crucible instrument edit MFID001
"""
    )
    uid_arg = parser.add_argument(
        'unique_id',
        metavar='INSTRUMENT',
        help='Instrument MFID or instrument_id'
    )
    if ARGCOMPLETE_AVAILABLE:
        uid_arg.completer = argcomplete.completers.SuppressCompleter()
    parser.set_defaults(func=_execute_edit)


def _edit_instrument(uid, client, debug=False):
    """Core edit logic for an instrument - shared with top-level 'crucible edit' command."""
    instrument = client.instruments.get(uid)
    if instrument is None:
        logger.error(f"Instrument not found: {uid}")
        sys.exit(1)

    from .schema import INSTRUMENT_FIELDS, ordered_dict
    valid_fields = set(_instrument_updatable_fields())
    original_fields = ordered_dict(INSTRUMENT_FIELDS, instrument, verbose=True, editable_only=True)
    stored_meta = client.instruments.get_scientific_metadata(instrument['unique_id'])
    original_meta = stored_meta.get('scientific_metadata') or {}

    original = dict(original_fields)
    original['scientific_metadata'] = original_meta

    try:
        edited = term.open_editor_json(original)
    except (RuntimeError, ValueError) as e:
        logger.error(str(e))
        sys.exit(1)

    if edited is None:
        logger.info("No changes.")
        return

    field_changes = {k: v for k, v in edited.items() if k in valid_fields and v != original_fields.get(k)}
    edited_meta = edited.get('scientific_metadata')
    meta_changed = isinstance(edited_meta, dict) and edited_meta != original_meta

    if not field_changes and not meta_changed:
        logger.info("No changes.")
        return

    try:
        uid = instrument['unique_id']
        if field_changes:
            client.instruments.update(uid, **field_changes)
        if meta_changed:
            client.instruments.update_scientific_metadata(uid, edited_meta, overwrite=True,
                                                          etag=stored_meta.get('etag'))

        diff_updated = dict(field_changes)
        if meta_changed:
            diff_updated['scientific_metadata'] = edited_meta
        term.header("Changes")
        term.diff(original, diff_updated)
    except Exception as e:
        from .helpers import fail
        fail("updating instrument", e, debug)


def _execute_edit(args):
    """Execute the 'instrument edit' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()
    except Exception as e:
        from .helpers import fail
        fail("connecting", e)
    _edit_instrument(args.unique_id, client, debug=getattr(args, 'debug', False))


def _register_search(subparsers):
    parser = subparsers.add_parser(
        'search',
        help='Fuzzy search instruments by name, type, or manufacturer',
        description='Fuzzy search across instruments.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible instrument search titan
    crucible instrument search "electron microscope"
    crucible instrument search XRD --limit 10
""",
    )
    parser.add_argument('query', metavar='QUERY', help='Search term (min 3 chars)')
    parser.add_argument('--limit', '-l', type=int, default=20, metavar='N',
                        help='Maximum results (default: 20, max: 50)')
    parser.add_argument(
        '--status',
        choices=['active', 'maintenance', 'decommissioned'],
        help='Filter by lifecycle status',
    )
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_search)


def _execute_search(args):
    if len(args.query) < 3:
        from .helpers import fail
        fail("searching instruments", ValueError("Search term must be at least 3 characters."), args)
    from crucible.config import get_client
    try:
        client  = get_client()
        results = client.instruments.search(
            args.query, limit=args.limit, status=getattr(args, 'status', None))
        if getattr(args, 'json', False):
            print_more_hint(results, args.limit, args, allow_all=False)
            print(json.dumps(results, indent=2, default=str))
            return
        term.header(f"Instruments matching '{args.query}' ({count_label(results)})")
        if not results:
            print(f"  {term.dim('No results found.')}")
            return
        from .helpers import instrument_explorer_url
        def _instrument_row(instrument):
            uid = instrument.get('unique_id')
            name = instrument.get('instrument_name')
            url = instrument_explorer_url(uid)
            return (
                term.navigation_link(name, url) if name else '-',
                instrument.get('instrument_id') or '-',
                instrument.get('instrument_type') or '-',
                term.mfid_link(uid, url if not name else None) or '-',
            )
        rows = [_instrument_row(instrument) for instrument in results]
        term.table(rows, ['Name', 'Instrument ID', 'Type', 'MFID'],
                   max_widths=[25, 25, 20, 26],
                   min_widths=[4, 25, 4, 26])
        print_more_hint(results, args.limit, args, allow_all=False)
    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _register_search_metadata(subparsers):
    for name in ('search-metadata', 'search-md'):
        parser = subparsers.add_parser(
            name,
            help='Search instruments by scientific metadata' if name == 'search-metadata' else None,
            description='Full-text search across scientific metadata of all accessible instruments.',
            formatter_class=term.ColorHelpFormatter,
        )
        parser.add_argument('query', metavar='QUERY', help='Search query string')
        parser.add_argument('--limit', '-l', type=int, default=50, metavar='N',
                            help='Maximum results (default: 50)')
        parser.add_argument('--json', action='store_true', default=False,
                            help='Output as JSON array')
        parser.set_defaults(func=_execute_search_metadata)


def _execute_search_metadata(args):
    from crucible.config import get_client
    try:
        client  = get_client()
        results = client.instruments.search_metadata(args.query, limit=args.limit)
        if getattr(args, 'json', False):
            print(json.dumps(results, indent=2, default=str))
            return
        term.header(f"Metadata search: {args.query} ({len(results)})")
        if not results:
            print(f"  {term.dim('No results found.')}")
            return
        for r in results:
            print(f"  {term.cyan(r.get('unique_id', '-'))}")
    except Exception as e:
        from .helpers import fail
        fail("", e, args)
