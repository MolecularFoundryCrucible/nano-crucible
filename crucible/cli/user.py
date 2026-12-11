#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
User subcommand for Crucible CLI.

Provides user-related operations: get, create.
"""

import sys
import logging
import json

logger = logging.getLogger(__name__)

from . import term
from .helpers import RemovedOptionAction
from .helpers import add_limit_arguments, count_label, print_more_hint, resolve_limit, page_kwargs
from ..constants import PROJECT_ACCESS_ROLES, PROJECT_SORTS, SORT_DIRECTIONS


def register_subcommand(subparsers):
    """
    Register the user subcommand with the main parser.

    Args:
        subparsers: The subparsers object from argparse
    """
    parser = subparsers.add_parser(
        'user',
        help='User operations (get, create, list)',
        description='Manage Crucible users (requires admin permissions)',
    )

    # User subcommands
    user_subparsers = parser.add_subparsers(
        title='user commands',
        dest='user_command',
        help='Available user operations'
    )

    # Register individual user commands
    _register_get(user_subparsers)
    _register_search(user_subparsers)
    _register_create(user_subparsers)
    _register_update(user_subparsers)
    _register_edit(user_subparsers)
    _register_list(user_subparsers)
    _register_set_role(user_subparsers)
    _register_list_keys(user_subparsers)
    _register_create_key(user_subparsers)
    _register_revoke_keys(user_subparsers)
    _register_approve(user_subparsers)
    _register_reject(user_subparsers)
    _register_list_datasets(user_subparsers)
    _register_check_access(user_subparsers)
    _register_list_access_groups(user_subparsers)
    from .helpers import add_removed_command
    add_removed_command(user_subparsers, 'add-access-group',
                        "'crucible project add-user PROJECT --user USER' or 'crucible instrument bind-sa'")
    add_removed_command(user_subparsers, 'remove-access-group',
                        "'crucible project remove-user PROJECT --user USER' or 'crucible instrument unbind-sa'")
    _register_list_projects(user_subparsers)


def _register_get(subparsers):
    """Register the 'user get' subcommand."""
    parser = subparsers.add_parser(
        'get',
        help='Get user by ORCID, MFID, username, or email',
        description=(
            'Retrieve the caller-authorized user profile. Email is disclosed '
            'only for self and platform-administrator lookups.'
        ),
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user get 0000-0002-1825-0097
    crucible user get 0tkvpezyz1zzf00076nahf85j4
    crucible user get fabrice
    crucible user get user@example.com
"""
    )

    parser.add_argument('user', metavar='USER', nargs='?', default=None,
                        help='ORCID, MFID, username, or email of the user')

    group = parser.add_mutually_exclusive_group()
    group.add_argument('--orcid', action=RemovedOptionAction, replacement='the USER argument', default=None)
    group.add_argument('-u', '--username', action=RemovedOptionAction, replacement='the USER argument', default=None)
    group.add_argument('--email', action=RemovedOptionAction, replacement='the USER argument', default=None)

    parser.add_argument('--json', action='store_true', default=False, help='Output as JSON')

    parser.set_defaults(func=_execute_get)


def _register_search(subparsers):
    parser = subparsers.add_parser(
        'search',
        help='Search for users by name or username',
        description='Search users by name or username. Available to all authenticated users — '
                    'no admin required. Returns up to 50 results.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user search fabrice
    crucible user search ron
""",
    )
    parser.add_argument('query', metavar='TERM', help='Search term')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_search)


def _execute_search(args):
    """Execute 'user search'."""
    if len(args.query) < 3:
        from .helpers import fail
        fail("searching users", ValueError("Search term must be at least 3 characters."), args)
    from crucible.config import get_client
    try:
        users = get_client().users.search(args.query)

        if getattr(args, 'json', False):
            print(json.dumps(users, indent=2, default=str))
            return

        term.header(f"Users matching '{args.query}' ({len(users)})")
        if not users:
            print(f"  {term.dim('No users found.')}")
            return

        rows = []
        for u in users:
            username = u.get('username') or '-'
            name = term.user_link(
                term.fmt_name(u, default='-', fallback_username=False),
                u.get('unique_id'),
            )
            user_id = term.cyan(u.get('unique_id')) if u.get('unique_id') else '-'
            rows.append((username, name, user_id))
        term.table(
            rows,
            ['Username', 'Name', 'ID'],
            max_widths=[24, 25, 26],
            min_widths=[24, 4, 26],
        )

    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _register_create(subparsers):
    """Register the 'user create' subcommand."""
    parser = subparsers.add_parser(
        'create',
        help='Create a new user',
        description='Add a new user to Crucible (requires admin permissions)',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    # Interactive mode (prompts for input)
    crucible user create

    # Command-line mode (all arguments provided)
    crucible user create --orcid 0000-0002-1825-0097 \\
        --username jane-doe --first-name "Jane" --last-name "Doe" \\
        --email "jane@example.com" \\
        --projects project1,project2

    # Create a human user without an ORCID; the API assigns an MFID
    crucible user create --username test-user-one \\
        --first-name "Test" --last-name "User One"
"""
    )

    parser.add_argument('--orcid',                 metavar='ORCID',    help='Optional human ORCID; omit to let the API assign an MFID')
    parser.add_argument('-f', '--first-name',  dest='first_name', metavar='NAME',     help='First name. If not provided, will prompt interactively.')
    parser.add_argument('-l', '--last-name',   dest='last_name',  metavar='NAME',     help='Last name. If not provided, will prompt interactively.')
    parser.add_argument('--email',                 metavar='EMAIL',    help='Email address (optional)')
    parser.add_argument('-u', '--username', metavar='USERNAME', help='Username (required, 3-24 chars, starts with a letter; lowercase letters, digits, hyphens, and underscores)')
    parser.add_argument('-p', '--projects',         metavar='IDS',      help='Comma-separated project IDs (optional)')

    parser.set_defaults(func=_execute_create)


def _register_list(subparsers):
    """Register the 'user list' subcommand."""
    from crucible.constants import PLATFORM_ROLES

    parser = subparsers.add_parser(
        'list',
        help='List visible users',
        description='List public-safe users visible to the authenticated caller. '
                    'Platform administrators see the full directory with email '
                    'and platform roles.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user list
    crucible user list --limit 50
    crucible user list --q fabrice
    crucible user list --sort username --direction desc
    crucible user list --pending
"""
    )

    add_limit_arguments(parser, 'users')

    parser.add_argument('-u', '--username', metavar='USERNAME', default=None,
                        help='Filter by exact username')

    parser.add_argument('--q', metavar='QUERY', default=None,
                        help='Substring search across names, usernames, and IDs')

    parser.add_argument('--first-name', dest='first_name', metavar='NAME', default=None,
                        help='Filter by first name (substring unless --exact)')
    parser.add_argument('--last-name', dest='last_name', metavar='NAME', default=None,
                        help='Filter by last name (substring unless --exact)')
    parser.add_argument('--email', metavar='EMAIL', default=None,
                        help='Filter by exact email')

    parser.add_argument('--platform-role', dest='platform_role', metavar='ROLE',
                        choices=PLATFORM_ROLES, default=None,
                        help=f'Filter by platform role ({", ".join(PLATFORM_ROLES)}); admin only')

    group = parser.add_mutually_exclusive_group()
    group.add_argument('--service-account', dest='service_account',
                       action='store_const', const=True, default=None,
                       help='Only service accounts')
    group.add_argument('--human', dest='service_account',
                       action='store_const', const=False,
                       help='Only human users')

    parser.add_argument('--sort', choices=('name', 'username', 'unique_id', 'email'),
                        default=None, help='Sort order (default: last name, first name)')
    parser.add_argument('--direction', choices=('asc', 'desc'), default=None,
                        help='Sort direction (default: asc)')
    parser.add_argument('--exact', action='store_true', default=False,
                        help='Match --first-name and --last-name exactly instead of by substring')
    parser.add_argument('--pending', action='store_true', default=False,
                        help='Only accounts waiting for approval; admin only')

    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')

    parser.set_defaults(func=_execute_list)


def _show_user(user):
    """Display user fields."""
    _p = term.field_printer(16)

    full_name = term.fmt_name(user, fallback_username=False)

    term.header("User")
    _p("Username", user.get('username') or term.dim('(not set)'))
    _p("Name",     full_name)
    term.print_user_ids(_p, user)
    if 'email' in user:
        email = term.dim('(not set)') if user['email'] is None else user['email']
        _p("Email", email)
    if user.get('is_service_account'):
        _p("Type", "service account")
    if user.get('pending_at'):
        _p("Status", term.yellow(f"waiting for approval since {term.fmt_date(user['pending_at'])}"))
    if user.get('sign_in_methods'):
        _p("Signs in with", ', '.join(user['sign_in_methods']))
    caps = user.get('user_capabilities') or {}
    role = user.get('platform_role')
    status = user.get('api_key_status')
    can_view_private = caps.get('can_view_private') or (role and role != 'none') or bool(status)
    can_manage_api_key = caps.get('can_manage_api_key') or bool(status)
    if can_view_private or can_manage_api_key:
        term.subheader("Authorization")
        if can_view_private:
            _p("Platform role", term.platform_role_label(role))
        if status:
            valid = status.get('valid')
            _p("API key", term.green('valid') if valid else term.red('invalid'))
            _p("Issued", term.fmt_date(status.get('created_at')))
            _p("Expires", term.fmt_date(status['expires_at']) if status.get('expires_at') else 'never')
        elif can_manage_api_key:
            _p("API key", term.dim('none issued'))


def _execute_get(args):
    """Execute the 'user get' subcommand."""
    from crucible.config import get_client
    from .helpers import parse_user_ref
    user_ref = getattr(args, 'user', None)

    if user_ref:
        ref_kwargs = parse_user_ref(user_ref)
        identifier = user_ref
    else:
        logger.error("Provide a user identifier: crucible user get USER")
        sys.exit(1)

    try:
        client = get_client()
        user = client.users.get(**ref_kwargs)

        if user is None:
            logger.error(f"User not found: {identifier}")
            sys.exit(1)

        if getattr(args, 'json', False):
            import json
            print(json.dumps(user, indent=2, default=str))
        else:
            _show_user(user)

    except Exception as e:
        from .helpers import fail
        fail("retrieving user", e, args)


def _execute_create(args):
    """Execute the 'user create' subcommand."""
    from crucible.config import get_client
    from .helpers import (
        prompt_optional,
        prompt_required,
        prompt_username,
        validate_email,
        validate_orcid,
        validate_project_ids,
    )
    # Interactive mode if required arguments are missing
    orcid = args.orcid
    first_name = args.first_name
    last_name = args.last_name
    username = args.username
    email = args.email
    projects = args.projects

    interactive = first_name is None or last_name is None or username is None
    if interactive:
        term.header("Create User")
        print("")

    if first_name is None:
        first_name = prompt_required("First name", option='--first-name')

    if last_name is None:
        last_name = prompt_required("Last name", option='--last-name')

    if username is None:
        username = prompt_username()

    if interactive:
        if orcid is None:
            orcid = prompt_optional(
                "ORCID",
                validator=validate_orcid,
                hint="Enter to generate an MFID",
            )

        if email is None:
            email = prompt_optional("Email", validator=validate_email)

        if projects is None:
            projects = prompt_optional(
                "Project IDs",
                validator=validate_project_ids,
                hint="comma-separated",
            )

    try:
        from crucible.models import User
        from ..utils.identifiers import validate_username

        username = validate_username(username)
        if email is not None:
            email = validate_email(email)
        if projects is not None:
            projects = validate_project_ids(projects)
        client = get_client()

        user = User(
            unique_id=orcid,
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=email or None,
        )
        project_ids = [p.strip() for p in projects.split(',')] if projects else []
        result = client.users.create(user, project_ids=project_ids)

        term.success("User created", args)
        _show_user(result)

    except Exception as e:
        from .helpers import fail
        fail("creating user", e, args)


def _register_update(subparsers):
    """Register the 'user update' subcommand."""
    parser = subparsers.add_parser(
        'update',
        help='Update a user record',
        description='Partially update a user record (requires admin permissions)',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user update 0000-0002-1825-0097 --first-name Jane
    crucible user update fabrice --email jane@example.com --last-name Smith
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user to update')
    parser.add_argument('-f', '--first-name',  dest='first_name',    metavar='NAME',     help='First name')
    parser.add_argument('-l', '--last-name',   dest='last_name',     metavar='NAME',     help='Last name')
    parser.add_argument('--email',             dest='email',          metavar='EMAIL',    help='Email address')
    parser.add_argument('-u', '--username',    dest='username',       metavar='USERNAME', help='Username')
    parser.add_argument('--clear-username',    dest='clear_username', action='store_true',
                        help='Remove the username (set to null)')
    parser.set_defaults(func=_execute_update)


def _execute_update(args):
    """Execute the 'user update' subcommand."""
    from crucible.config import get_client
    from .helpers import resolve_user_id

    fields = {k: v for k, v in {
        'first_name':         args.first_name,
        'last_name':          args.last_name,
        'email':              args.email,
        'username':           args.username,
    }.items() if v is not None}

    if getattr(args, 'clear_username', False):
        fields['username'] = None

    if not fields:
        logger.error("No fields to update. Provide at least one of: --first-name, --last-name, --email, --username, --clear-username")
        sys.exit(1)

    try:
        client = get_client()
        user_id = resolve_user_id(client, args.user)
        result = client.users.update(user_id, **fields)
        term.success("User updated", args)
        _show_user(result)
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        logger.error(f"Error updating user: {e}")
        sys.exit(1)




def _register_edit(subparsers):
    parser = subparsers.add_parser(
        'edit',
        help='Edit a user record in your editor',
        description='Open a user record in your editor and apply changes on save (requires admin permissions)',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user edit 0000-0002-1825-0097
    crucible user edit fabrice
    crucible user edit user@lbl.gov
""",
    )
    parser.add_argument('user', metavar='USER', nargs='?', default=None,
                        help='ORCID, MFID, username, or email of the user')

    group = parser.add_mutually_exclusive_group()
    group.add_argument('--orcid', '-o', action=RemovedOptionAction, replacement='the USER argument', default=None)
    group.add_argument('--username', '-u', action=RemovedOptionAction, replacement='the USER argument', default=None)
    group.add_argument('--email', '-e', action=RemovedOptionAction, replacement='the USER argument', default=None)
    parser.set_defaults(func=_execute_edit)


def _execute_edit(args):
    """Execute the 'user edit' subcommand."""
    from crucible.config import get_client
    from .helpers import parse_user_ref
    user_ref = getattr(args, 'user', None)

    if user_ref:
        ref_kwargs = parse_user_ref(user_ref)
    else:
        logger.error("Provide a user identifier: crucible user edit USER")
        sys.exit(1)

    try:
        client = get_client()
        user = client.users.get(**ref_kwargs)
        if user is None:
            logger.error("User not found")
            sys.exit(1)

        user_id = user.get('unique_id')
        if not user_id:
            logger.error("Could not determine canonical user ID")
            sys.exit(1)

        _EDITABLE = ('first_name', 'last_name', 'email', 'username')
        original = {k: user.get(k) for k in _EDITABLE}

        try:
            edited = term.open_editor_json(original)
        except (RuntimeError, ValueError) as e:
            logger.error(str(e))
            sys.exit(1)

        if edited is None:
            logger.info("No changes.")
            return

        changes = {k: v for k, v in edited.items() if k in _EDITABLE and v != original.get(k)}
        if not changes:
            logger.info("No changes.")
            return

        result = client.users.update(user_id, **changes)
        term.header("Changes")
        term.diff(original, {k: result.get(k) for k in changes})

    except Exception as e:
        from .helpers import fail
        fail("", e, args)










def _execute_list(args):
    """Execute the 'user list' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()
        kwargs = {
            'q': getattr(args, 'q', None),
            'first_name': getattr(args, 'first_name', None),
            'last_name': getattr(args, 'last_name', None),
            'username': getattr(args, 'username', None),
            'email': getattr(args, 'email', None),
            'platform_role': getattr(args, 'platform_role', None),
            'is_service_account': getattr(args, 'service_account', None),
            'sort': getattr(args, 'sort', None),
            'direction': getattr(args, 'direction', None),
        }
        if getattr(args, 'exact', False):
            kwargs['permissive'] = False
        kwargs = {k: v for k, v in kwargs.items() if v is not None}
        pending = getattr(args, 'pending', False)
        if pending:
            from .helpers import require_elevation
            require_elevation(client, 'list accounts waiting for approval')
            kwargs['pending'] = True
        users = client.users.list(limit=resolve_limit(args), **page_kwargs(args), **kwargs)

        if getattr(args, 'json', False):
            print_more_hint(users, resolve_limit(args), args)
            print(json.dumps(users, indent=2, default=str))
            return

        if pending:
            _print_pending(users, args)
            return

        term.header(f"Users ({count_label(users)})")

        if not users:
            print(f"  {term.dim('No users found.')}")
            return

        show_emails = any(u.get('email') for u in users)
        show_roles = any(u.get('platform_role') for u in users)
        rows = []
        for user in users:
            name = term.user_link(
                term.fmt_name(user, default='-', fallback_username=False),
                user.get('unique_id'),
            )
            user_id  = term.cyan(user.get('unique_id')) if user.get('unique_id') else '-'
            username = user.get('username') or '-'
            row = [username, name, user_id]
            if show_emails:
                row.append(user.get('email') or '-')
            if show_roles:
                row.append(term.platform_role_label(user.get('platform_role')))
            rows.append(tuple(row))
        headers = ['Username', 'Name', 'ID']
        max_widths = [24, 25, 26]
        min_widths = [24, 4, 26]
        if show_emails:
            headers.append('Email')
            max_widths.append(28)
            min_widths.append(6)
        if show_roles:
            headers.append('Platform role')
            max_widths.append(13)
            min_widths.append(13)
        term.table(rows, headers, max_widths=max_widths, min_widths=min_widths)
        print_more_hint(users, resolve_limit(args), args)

    except Exception as e:
        from .helpers import fail
        fail("listing users", e, args)


def _print_pending(users, args):
    term.header(f"Accounts waiting for approval ({count_label(users)})")
    if not users:
        print(f"  {term.dim('No accounts are waiting.')}")
        return
    rows = [(
        user.get('username') or '-',
        term.fmt_name(user, default='-', fallback_username=False),
        term.cyan(user.get('unique_id')) if user.get('unique_id') else '-',
        user.get('email') or '-',
        ', '.join(user.get('sign_in_methods') or []) or '-',
        term.fmt_date(user.get('pending_at')),
    ) for user in users]
    term.table(rows, ['Username', 'Name', 'ID', 'Email', 'Signs in with', 'Waiting since'],
               max_widths=[24, 25, 26, 28, 16, 16], min_widths=[8, 4, 26, 6, 6, 13])
    print_more_hint(users, resolve_limit(args), args)
    print(term.dim("  Decide with 'crucible user approve USER' or 'crucible user reject USER'."))


def _register_approve(subparsers):
    parser = subparsers.add_parser(
        'approve',
        help='Let in an account waiting for approval (admin only)',
        description='Approve an account waiting for approval, listed by '
                    '`crucible user list --pending`.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user list --pending
    crucible user approve jdoe
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, or username of the waiting account')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON object')
    parser.set_defaults(func=_execute_approve)


def _execute_approve(args):
    from crucible.config import get_client
    from .helpers import require_elevation
    try:
        client = get_client()
        require_elevation(client, 'approve accounts')
        user = client.users.approve(args.user)
        if getattr(args, 'json', False):
            print(json.dumps(user, indent=2, default=str))
            return
        term.success(f"Approved {user.get('username') or args.user}", args)
        _show_user(user)
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("approving the account", e, args)


def _register_reject(subparsers):
    parser = subparsers.add_parser(
        'reject',
        help='Delete an account waiting for approval (admin only)',
        description='Reject an account waiting for approval: the account is deleted and '
                    'its username and login are freed. Approved accounts are never deleted.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user reject jdoe
    crucible user reject jdoe --yes
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, or username of the waiting account')
    parser.add_argument('-y', '--yes', action='store_true', default=False,
                        help='Skip the confirmation prompt')
    parser.set_defaults(func=_execute_reject)


def _execute_reject(args):
    from crucible.config import get_client
    from .helpers import prompt_confirm, require_elevation
    try:
        client = get_client()
        require_elevation(client, 'reject accounts')
        question = f"Reject and delete the waiting account {args.user}?"
        if not (args.yes or prompt_confirm(question, option='--yes')):
            logger.info("Aborted.")
            return
        client.users.reject(args.user)
        term.success(f"Rejected {args.user}; the account is deleted", args)
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("rejecting the account", e, args)


def _register_set_role(subparsers):
    from crucible.constants import PLATFORM_ROLES

    parser = subparsers.add_parser(
        'set-role',
        help="Set a user's platform role (human platform admins only)",
        description='Change the platform-wide role granted to a human user. '
                    'Service accounts are managed through service-account set-role.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user set-role 0000-0002-1825-0097 contributor
    crucible user set-role fabrice admin
    crucible user set-role jane none
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user')
    parser.add_argument('platform_role', metavar='ROLE', choices=PLATFORM_ROLES,
                        help=f"Platform role: {', '.join(PLATFORM_ROLES)}")
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON object')
    parser.set_defaults(func=_execute_set_role)


def _execute_set_role(args):
    from crucible.config import get_client
    from .helpers import require_elevation, resolve_user_id
    try:
        client = get_client()
        require_elevation(client, 'change user platform roles')
        user_id = resolve_user_id(client, args.user)
        user = client.users.set_platform_role(user_id, args.platform_role)
        if getattr(args, 'json', False):
            print(json.dumps(user, indent=2, default=str))
            return
        term.success(
            f"Set {user.get('username') or args.user} role to {args.platform_role}",
            args)
        _show_user(user)
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _register_list_keys(subparsers):
    from .helpers import add_limit_arguments
    parser = subparsers.add_parser(
        'list-keys',
        help='List a user\'s API keys (admin only)',
        description='List the API keys of a human user or service account, never the keys themselves.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user list-keys fabrice
    crucible user list-keys 0000-0002-1825-0097 --inactive
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user')
    parser.add_argument('--inactive', action='store_true', default=False,
                        help='List expired and revoked keys instead of active ones')
    add_limit_arguments(parser, 'keys')
    parser.add_argument('--json', action='store_true', default=False, help='Output as JSON')
    parser.set_defaults(func=_execute_list_keys)


def _execute_list_keys(args):
    from crucible.config import get_client
    from .account import print_key_list
    from .helpers import page_kwargs, require_elevation, resolve_limit, resolve_user_id
    try:
        client = get_client()
        require_elevation(client, 'list user API keys')
        user_id = resolve_user_id(client, args.user)
        keys = client.users.list_api_keys(
            user_id, state='inactive' if args.inactive else 'active',
            limit=resolve_limit(args), **page_kwargs(args))
        print_key_list(keys, f"API Keys of {args.user}", args)
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("listing API keys", e, args)


def _register_create_key(subparsers):
    from .account import add_expiry_arguments
    parser = subparsers.add_parser(
        'create-key',
        help='Create an API key for a user (admin only)',
        description='Create an API key for a human user or service account and show it once. '
                    'Their other keys keep working. Needs a recent browser sign-in.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user create-key ingest-bot rotation-2027
    crucible user create-key ingest-bot pipeline --never-expires
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user')
    parser.add_argument('name', metavar='NAME', help='What the key is for, such as a machine or script')
    add_expiry_arguments(parser)
    parser.add_argument('--json', action='store_true', default=False, help='Output as JSON')
    parser.set_defaults(func=_execute_create_key)


def _execute_create_key(args):
    from crucible.config import get_client
    from .account import expiry_kwargs, print_created_key
    from .helpers import require_elevation, resolve_user_id
    try:
        client = get_client()
        require_elevation(client, 'create user API keys')
        user_id = resolve_user_id(client, args.user)
        key = client.users.create_api_key(user_id, args.name, **expiry_kwargs(args))
        print_created_key(key, args)
        if not getattr(args, 'json', False):
            print(f"  {term.dim(f'Give it to {args.user} now: it is not shown again.')}")
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("creating an API key", e, args)


def _register_revoke_keys(subparsers):
    parser = subparsers.add_parser(
        'revoke-keys',
        help='Revoke a user\'s API keys, all or one (admin only)',
        description='Revoke all API keys held by a human user or service account, or one '
                    'with --key. Revoked keys stop authenticating within the API cache TTL.',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user revoke-keys 0000-0002-1825-0097
    crucible user revoke-keys fabrice --yes
    crucible user revoke-keys fabrice --key 12
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user')
    parser.add_argument('--key', dest='key_id', type=int, default=None, metavar='ID',
                        help='Revoke only this key, from `crucible user list-keys`')
    parser.add_argument('-y', '--yes', action='store_true', default=False,
                        help='Skip the confirmation prompt')
    parser.set_defaults(func=_execute_revoke_keys)


def _execute_revoke_keys(args):
    from crucible.config import get_client
    from .helpers import prompt_confirm, require_elevation, resolve_user_id
    try:
        client = get_client()
        require_elevation(client, 'revoke user API keys')
        user_id = resolve_user_id(client, args.user)
        key_id = getattr(args, 'key_id', None)
        question = (f"Revoke API key {key_id} of {args.user}?" if key_id is not None
                    else f"Revoke every API key held by {args.user}?")
        confirmed = args.yes or prompt_confirm(question, option='--yes')
        if not confirmed:
            logger.info("Aborted.")
            return
        if key_id is not None:
            client.users.revoke_api_key(user_id, key_id)
            term.success(f"Revoked API key {key_id} of {args.user}", args)
            return
        client.users.revoke_api_keys(user_id)
        term.success(f"Revoked every API key held by {args.user}", args)
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("", e, args)


def _register_list_datasets(subparsers):
    """Register the 'user list-datasets' subcommand."""
    parser = subparsers.add_parser(
        'list-datasets',
        help='List datasets accessible to a user',
        description=(
            'List dataset MFIDs accessible to a user. Inspecting another user '
            'requires platform-administrator permissions.'
        ),
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user list-datasets 0000-0002-1825-0097
    crucible user list-datasets fabrice
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user')
    add_limit_arguments(parser, 'datasets')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_list_datasets)


def _register_check_access(subparsers):
    """Register the 'user check-access' subcommand."""
    parser = subparsers.add_parser(
        'check-access',
        help='Check user access to a dataset',
        description='Show a user\'s effective access role on a dataset',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user check-access 0000-0002-1825-0097 0tcbwt4cp9x1z000bazhkv5gkg
    crucible user check-access fabrice 0tcbwt4cp9x1z000bazhkv5gkg
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user')
    parser.add_argument('dataset_id', metavar='DATASET_MFID', help='Dataset MFID')
    parser.set_defaults(func=_execute_check_access)


def _register_list_access_groups(subparsers):
    """Register the 'user list-access-groups' subcommand."""
    parser = subparsers.add_parser(
        'list-access-groups',
        help='List access groups for a user',
        description="List the access groups a user belongs to",
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user list-access-groups 0000-0002-1825-0097
    crucible user list-access-groups fabrice
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_list_access_groups)


def _register_list_projects(subparsers):
    """Register the 'user list-projects' subcommand."""
    parser = subparsers.add_parser(
        'list-projects',
        help='List projects for a user',
        description='List projects a user is associated with',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible user list-projects 0000-0002-1825-0097
    crucible user list-projects fabrice --role owner --role admin
    crucible user list-projects fabrice --sort updated
"""
    )
    parser.add_argument('user', metavar='USER', help='ORCID, MFID, username, or email of the user')
    parser.add_argument('--role', action='append', choices=PROJECT_ACCESS_ROLES, default=None,
                        help="Only projects where the user holds this role (repeatable)")
    parser.add_argument('--sort', choices=PROJECT_SORTS, default=None,
                        help='Sort by project_id, title, created, or updated (default: project ID)')
    parser.add_argument('--direction', choices=SORT_DIRECTIONS, default=None,
                        help='Sort direction (dates default desc, everything else asc); requires --sort')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=_execute_list_projects)


def _execute_list_datasets(args):
    """Execute the 'user list-datasets' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()
        limit = resolve_limit(args)
        datasets = client.datasets.list(
            accessible_to_user=args.user,
            limit=limit, **page_kwargs(args),
        )
        if getattr(args, 'json', False):
            print_more_hint(datasets, limit, args)
            print(json.dumps(datasets, indent=2, default=str))
            return
        dataset_ids = [dataset['unique_id'] for dataset in datasets]

        term.header(f"Datasets · {args.user} ({count_label(datasets)})")
        if not dataset_ids:
            print(f"  {term.dim('No datasets found.')}")
            return
        for dsid in dataset_ids:
            print(f"  {term.cyan(dsid)}")
        print_more_hint(datasets, limit, args)

    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("listing user datasets", e, args)


def _execute_check_access(args):
    """Execute the 'user check-access' subcommand."""
    from crucible.config import get_client
    try:
        client = get_client()
        access = client.users.check_dataset_access(args.user, args.dataset_id)

        _p = term.field_printer(14)

        term.header(f"Access · {args.dataset_id}")
        _p("User", access.user_id)
        _p("Effective", access.effective_access)

    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("checking access", e, args)


def _execute_list_access_groups(args):
    """Execute the 'user list-access-groups' subcommand."""
    from crucible.config import get_client
    from .helpers import resolve_user_id
    try:
        client = get_client()
        user_id = resolve_user_id(client, args.user)
        groups = client.users.list_access_groups(user_id)

        if getattr(args, 'json', False):
            print(json.dumps(groups, indent=2, default=str))
            return

        term.header(f"Access Groups · {args.user} ({len(groups)})")
        if not groups:
            print(f"  {term.dim('No access groups found.')}")
            return
        for g in groups:
            print(f"  {g}")

    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("retrieving access groups", e, args)


def _execute_list_projects(args):
    """Execute the 'user list-projects' subcommand."""
    from crucible.config import get_client
    from .helpers import resolve_user_id
    try:
        client = get_client()
        user_id = resolve_user_id(client, args.user)
        sort = getattr(args, 'sort', None)
        projects = client.users.list_projects(
            user_id, limit=None, role=getattr(args, 'role', None),
            sort=sort, direction=getattr(args, 'direction', None))
        if sort is None:
            projects = sorted(projects, key=lambda p: (p.get('project_id') or '').lower())

        if getattr(args, 'json', False):
            print(json.dumps(projects, indent=2, default=str))
            return

        term.header(f"Projects · {args.user} ({len(projects)})")
        if not projects:
            print(f"  {term.dim('No projects found.')}")
            return

        from .helpers import project_explorer_url
        def _project_row(project):
            project_id = project.get('project_id')
            title = project.get('title')
            url = project_explorer_url(project_id)
            return (
                project_id if title else term.project_link(project_id, url),
                term.navigation_link(title, url) if title else '-',
                project.get('organization') or '-',
                term.role_label(project.get('role')),
            )
        rows = [_project_row(project) for project in projects]
        term.table(
            rows,
            ['Project ID', 'Title', 'Organization', 'Role'],
            max_widths=[25, 30, 20, 13],
            min_widths=[25, 5, 12, 4],
        )

    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception as e:
        from .helpers import fail
        fail("retrieving user projects", e, args)
