#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Crucible CLI - Unified command-line interface for Crucible operations.

Available subcommands:
    config      Manage crucible configuration
    open        Open resources in the Crucible Hub
    link        Link resources (datasets, samples)
    completion  Install shell autocomplete
"""

import argparse
import os
import sys
import logging
from crucible import __version__

# Removed subcommand names: (resource, old_name) -> new_name
_DEPRECATED_SUBCOMMANDS = {
    ('dataset', 'update-metadata'): 'update',
    ('dataset', 'get-keywords'):    'list-keywords',
    ('user',    'get-access-groups'): 'list-access-groups',
    ('user',    'get-projects'):    'list-projects',
    ('project', 'get-users'):       'list-users',
    ('dataset', 'publish'):         'set-public',
    ('dataset', 'unpublish'):       'set-private',
    ('sample', 'publish'):          'set-public',
    ('sample', 'unpublish'):        'set-private',
    ('project', 'publish'):         'set-public',
    ('project', 'unpublish'):       'set-private',
    ('instrument', 'publish'):      'set-public',
    ('instrument', 'unpublish'):    'set-private',
}


def _remap_deprecated(argv):
    """Stop on a subcommand name removed in 4.0.0, naming the one to use."""
    args = list(argv)
    resource_idx = next((i for i, a in enumerate(args) if not a.startswith('-')), None)
    if resource_idx is None:
        return args
    resource = args[resource_idx]
    sub_idx = next((i for i, a in enumerate(args[resource_idx+1:], resource_idx+1)
                    if not a.startswith('-')), None)
    if sub_idx is None:
        return args
    key = (resource, args[sub_idx])
    if key in _DEPRECATED_SUBCOMMANDS:
        error = term.red('Error:', stream=sys.stderr)
        print(f"{error} 'crucible {resource} {args[sub_idx]}' was removed in nano-crucible 4.0.0; "
              f"use 'crucible {resource} {_DEPRECATED_SUBCOMMANDS[key]}' instead.", file=sys.stderr)
        sys.exit(2)
    return args

try:
    import argcomplete
    ARGCOMPLETE_AVAILABLE = True
except ImportError:
    ARGCOMPLETE_AVAILABLE = False


import re as _re
from . import term

_RETRY_TOTAL_RE  = _re.compile(r'Retry\(total=(\d+)')
_RETRY_REASON_RE = _re.compile(r"'(\w*Error)[:(]")

class _CleanRetryFilter(logging.Filter):
    """Reformat urllib3 retry warnings into a single readable line."""

    _REASONS = {
        'ReadTimeoutError':    'timed out',
        'ConnectTimeoutError': 'connection timed out',
        'NewConnectionError':  'could not connect',
        'ConnectionError':     'connection error',
        'ProtocolError':       'protocol error',
    }

    def filter(self, record):
        msg = record.getMessage()
        if 'Retrying' not in msg:
            return True
        m_total  = _RETRY_TOTAL_RE.search(msg)
        m_reason = _RETRY_REASON_RE.search(msg)
        remaining = m_total.group(1)  if m_total  else '?'
        reason    = self._REASONS.get(m_reason.group(1) if m_reason else '', 'error')
        record.msg  = f'  ↻  {reason.capitalize()} — retrying ({remaining} left)'
        record.args = ()
        return True


class _CliFormatter(logging.Formatter):
    def format(self, record):
        message = super().format(record)
        if record.levelno >= logging.ERROR:
            if message.startswith('Error:'):
                message = message[6:].lstrip()
            return f"{term.red('Error:', stream=sys.stderr)} {message}"
        if record.levelno >= logging.WARNING:
            if message.startswith('Warning:'):
                message = message[8:].lstrip()
            return f"{term.yellow('Warning:', stream=sys.stderr)} {message}"
        return message


def setup_logging(debug=False):
    """
    Configure logging for CLI usage.

    Args:
        debug (bool): If True (--debug flag), set level to DEBUG; otherwise INFO
    """
    level = logging.DEBUG if debug else logging.INFO
    root = logging.getLogger()

    if not root.handlers:
        # First call — set up the handler from scratch.
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_CliFormatter('%(message)s'))
        handler.addFilter(_CleanRetryFilter())
        root.addHandler(handler)

    # Root logger stays at INFO so third-party libraries (asyncio, urllib3, …)
    # don't flood output with their own DEBUG messages.
    # The handler is set to DEBUG so it doesn't filter crucible's debug records.
    root.setLevel(logging.INFO)
    for h in root.handlers:
        h.setLevel(logging.DEBUG)
        if not any(isinstance(f, _CleanRetryFilter) for f in h.filters):
            h.addFilter(_CleanRetryFilter())

    # Only the crucible logger switches between INFO and DEBUG.
    logging.getLogger('crucible').setLevel(level)


def _list_visible_commands_in_usage(parser):
    """Name only the commands shown in help in each usage line, not removed or deprecated ones."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            if action.metavar is None:
                action.metavar = '{' + ','.join(choice.dest for choice in action._choices_actions) + '}'
            for sub in action.choices.values():
                _list_visible_commands_in_usage(sub)


def _drop_removed_commands(parser):
    """Leave removed and deprecated commands out of shell completion; only done in a completion run, which exits."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in list(action.choices.items()):
                if getattr(sub, '_removed', False) or getattr(sub, '_deprecated', False):
                    del action.choices[name]
                else:
                    _drop_removed_commands(sub)


def main():
    """Main entry point for the unified Crucible CLI."""
    from .parser import SuggestingArgumentParser
    parser = SuggestingArgumentParser(
        prog='crucible',
        description='Crucible API command-line interface',
        formatter_class=term.ColorHelpFormatter,
        epilog="""
Examples:
    # Configuration
    crucible config init

    # Dataset operations
    crucible dataset list --project-id my-project
    crucible dataset get <dataset-id>
    crucible dataset create -i data.csv --project-id my-project
    crucible dataset update <dataset-id> --set measurement=XRD
    crucible dataset update <dataset-id> --metadata '{"temperature": 300}'

    # Sample operations
    crucible sample list --project-id my-project
    crucible sample create -n "My Sample" --project-id my-project
    crucible sample update <sample-id> --set sample_type=substrate

    # Project / instrument / user operations
    crucible project list
    crucible instrument list
    crucible user get <orcid>

    # Debug mode (place before subcommand)
    crucible --debug dataset list

    # Platform-administrator elevation (place before subcommand)
    crucible --elevate deletion list
    crucible -E deletion list
"""
    )

    parser.add_argument(
        '--version',
        action='version',
        version=f'%(prog)s {__version__}'
    )

    parser.add_argument(
        '--debug',
        action='store_true',
        default=False,
        help='Enable debug logging (HTTP calls, raw API responses, tracebacks)'
    )

    parser.add_argument(
        '-E', '--elevate',
        dest='elevated',
        action='store_true',
        default=False,
        help='Run this command with platform-administrator elevation'
    )

    parser.add_argument(
        '--no-pager',
        action='store_true',
        default=False,
        help='Print long listings directly even when the pager setting is auto'
    )

    parser.add_argument(
        '--no-color',
        action='store_true',
        default=False,
        help='Disable ANSI colors while retaining interactive terminal hyperlinks'
    )

    # Subcommand parsers
    subparsers = parser.add_subparsers(
        title='commands',
        dest='command',
        help='Available commands'
    )

    # Import subcommands
    from . import (
        dataset, sample, project, instrument, user, file as file_cmd, ingestion,  # Resource commands
        service_account, access_group,
        upload, completion, config as config_cmd, open as open_cmd, link, unlink, whoami, login, account, cache, download, get, edit, status, deletion, tree, cast, qr, printer, stores  # Utility commands
    )

    # Register resource commands (new structure)
    dataset.register_subcommand(subparsers)
    sample.register_subcommand(subparsers)
    project.register_subcommand(subparsers)
    instrument.register_subcommand(subparsers)
    user.register_subcommand(subparsers)
    file_cmd.register_subcommand(subparsers)
    ingestion.register_subcommand(subparsers)
    service_account.register_subcommand(subparsers)
    access_group.register_subcommand(subparsers)

    # Register utility commands (backward compatibility)
    upload.register_subcommand(subparsers)
    completion.register_subcommand(subparsers)
    config_cmd.register_subcommand(subparsers)
    open_cmd.register_subcommand(subparsers)
    link.register_subcommand(subparsers)
    unlink.register_subcommand(subparsers)
    whoami.register_subcommand(subparsers)
    login.register_subcommand(subparsers)
    account.register_subcommand(subparsers)
    cache.register_subcommand(subparsers)
    download.register_subcommand(subparsers)
    get.register_subcommand(subparsers)
    edit.register_subcommand(subparsers)
    status.register_subcommand(subparsers)
    deletion.register_subcommand(subparsers)
    tree.register_subcommand(subparsers)
    cast.register_subcommand(subparsers)
    qr.register_subcommand(subparsers)
    printer.register_subcommand(subparsers)
    stores.register_subcommand(subparsers)
    _list_visible_commands_in_usage(parser)

    # Enable shell completion if argcomplete is available
    if ARGCOMPLETE_AVAILABLE:
        if '_ARGCOMPLETE' in os.environ:
            _drop_removed_commands(parser)
        argcomplete.autocomplete(parser)

    # Remap deprecated subcommand names before parsing
    raw_argv = sys.argv[1:]
    term.configure_color('--no-color' not in raw_argv)
    from .helpers import install_warning_formatter
    install_warning_formatter()
    argv = _remap_deprecated(raw_argv)

    # Parse arguments
    args = parser.parse_args(argv)

    import os as _os
    if _os.environ.get('CRUCIBLE_CURRENT_PROJECT') is not None:
        from ..config.config import Config as _Config
        print(f"{term.red('Error:', stream=sys.stderr)} CRUCIBLE_CURRENT_PROJECT was removed in "
              f"nano-crucible 4.0.0: {_Config.REMOVED_ENVIRONMENT['CRUCIBLE_CURRENT_PROJECT']}. "
              "Unset it to continue.", file=sys.stderr)
        sys.exit(2)

    # Configure logging once for the entire CLI
    setup_logging(debug=getattr(args, 'debug', False))

    # Every client built during this invocation reads the mode from the config
    # singleton, so setting it once here covers all of them without writing the
    # config file. Admin-only operations request elevation per call, so this
    # only governs ordinary reads and writes.
    from ..config import config as _config
    try:
        configured_mode = _config.privilege_mode
    except ValueError as exc:
        if args.command != 'config':
            if _config.source('privilege_mode') == 'environment':
                hint = "Unset CRUCIBLE_PRIVILEGE_MODE"
            else:
                hint = "Run `crucible config unset privilege_mode`"
            print(f"{exc} {hint} or set a valid value.", file=sys.stderr)
            sys.exit(1)
        configured_mode = None
    if getattr(args, 'elevated', False):
        _config._data['privilege_mode'] = 'elevated'
    elif args.command is not None and configured_mode == 'elevated':
        # Elevation from the config file or the environment leaves no trace on
        # the command line, so say so rather than silently widening access.
        print(term.yellow(
            "Elevated privilege is active from "
            f"{_config.source('privilege_mode') or 'configuration'}."),
            file=sys.stderr)

    # If no command specified, start interactive shell
    if args.command is None:
        try:
            from .shell import run as _run_shell
        except ModuleNotFoundError as exc:
            if not (exc.name or '').startswith('prompt_toolkit'):
                raise
            print("The interactive shell needs prompt_toolkit, which is missing. "
                  "Reinstall nano-crucible to restore it.", file=sys.stderr)
            sys.exit(1)
        _run_shell(parser)
        return

    # Execute the command
    # Each subcommand module should have added a 'func' attribute via set_defaults()
    try:
        if hasattr(args, 'func'):
            from .pager import paged
            from .stepup import install_for
            install_for(args)
            with paged(args):
                args.func(args)
        else:
            parser.print_help()
            sys.exit(1)
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(130)


if __name__ == '__main__':
    main()
