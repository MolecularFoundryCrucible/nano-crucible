#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Stores subcommand: list the stores the server can keep uploaded files in.
"""

import json

from . import term


def register_subcommand(subparsers):
    parser = subparsers.add_parser(
        'stores',
        help='List the stores uploaded files can be kept in',
        description=(
            'List the stores this server can keep uploaded files in. Choose one per upload '
            'with --store, or per project or instrument with '
            '"crucible project settings PROJECT_ID --store STORE_ID".'
        ),
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    crucible stores
    crucible dataset add-file DATASET_MFID -i data.h5 --store nersc
""",
    )
    parser.add_argument('--json', action='store_true', default=False,
                        help='Output as JSON array')
    parser.set_defaults(func=execute)


def execute(args):
    from crucible.config import get_client
    from .helpers import fail
    try:
        stores = get_client().storage.stores()
    except Exception as e:
        fail("listing stores", e, args)
        return
    if args.json:
        print(json.dumps(stores, indent=2, default=str))
        return
    term.header(f"Stores ({len(stores)})")
    if not stores:
        print(f"  {term.dim('This server stores no files.')}")
        return
    rows = [(s['id'] + (term.green('  default') if s.get('default') else ''),
             s.get('display_name') or '-', s.get('description') or '-')
            for s in stores]
    term.table(rows, ['ID', 'Name', 'Description'], max_widths=[30, 30, 50])
