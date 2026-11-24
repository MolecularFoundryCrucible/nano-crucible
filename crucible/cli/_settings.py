#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared CLI wiring for record settings (SettingsMixin.get_settings/update_settings).

Reused by project.py and instrument.py, each with its CrucibleClient attribute
name ('projects' or 'instruments').
"""

import json

from . import term
from .helpers import fail


def register_settings_command(subparsers, resource_ops_name, noun, id_metavar):
    parser = subparsers.add_parser(
        'settings',
        help=f"Show or change a {noun}'s settings",
        description=(
            f"Show a {noun}'s settings, or change them with --set, --unset, or --store. "
            f"Members can read settings; changing them requires admin on the {noun}. "
            "default_store_id is the store uploads to its datasets use when the upload "
            'names none (see "crucible stores").'
        ),
        formatter_class=term.ColorHelpFormatter,
        epilog=f"""
Examples:
    crucible {noun} settings {id_metavar}
    crucible {noun} settings {id_metavar} --store nersc
    crucible {noun} settings {id_metavar} --set default_store_id=nersc
    crucible {noun} settings {id_metavar} --unset default_store_id
""",
    )
    parser.add_argument('resource_id', metavar=id_metavar)
    parser.add_argument('--set', dest='set_values', action='append', default=[],
                        metavar='KEY=VALUE',
                        help='Set a setting; VALUE is read as JSON when it parses, else as text '
                             '(repeatable)')
    parser.add_argument('--unset', action='append', default=[], metavar='KEY',
                        help='Remove a setting (repeatable)')
    parser.add_argument('--store', metavar='STORE_ID', default=None,
                        help='Shortcut for --set default_store_id=STORE_ID')
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON object')
    parser.set_defaults(func=_execute_settings, _resource_ops_name=resource_ops_name,
                        _noun=noun)


def _parse_changes(args) -> dict:
    changes = {}
    for item in args.set_values:
        key, sep, value = item.partition('=')
        if not sep or not key:
            raise ValueError(f"--set expects KEY=VALUE, got '{item}'.")
        try:
            changes[key] = json.loads(value)
        except ValueError:
            changes[key] = value
    for key in args.unset:
        changes[key] = None
    if args.store is not None:
        changes['default_store_id'] = args.store
    return changes


def _execute_settings(args):
    from crucible.config import get_client
    try:
        changes = _parse_changes(args)
        operations = getattr(get_client(), args._resource_ops_name)
        if changes:
            result = operations.update_settings(args.resource_id, **changes)
        else:
            result = operations.get_settings(args.resource_id)
    except Exception as e:
        fail("updating settings" if args.set_values or args.unset or args.store else "", e, args)
        return

    if args.json:
        print(json.dumps(result, indent=2, default=str))
        return
    if changes:
        term.success(f"Updated settings of {args.resource_id}", args)
    settings = result.get('settings') or {}
    width = max([len(k) for k in settings] + [8]) + 2
    _p = term.field_printer(width)
    term.header(f"Settings · {args.resource_id}")
    if not settings:
        print(f"  {term.dim('No settings; the server defaults apply.')}")
    for key, value in settings.items():
        _p(key, value if isinstance(value, str) else json.dumps(value))
    if result.get('updated_at'):
        _p("Updated", term.fmt_ts(result['updated_at']))
