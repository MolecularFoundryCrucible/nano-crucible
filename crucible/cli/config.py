#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Config subcommand for managing crucible configuration.

Manages API keys, URLs, cache directories, and ORCID IDs.
"""

import sys
import os
import logging
import subprocess

from . import term
from ..constants import PRIVILEGE_MODES

logger = logging.getLogger(__name__)


def _mask_secret(value: str) -> str:
    """Render a secret as eight asterisks and its last four characters."""
    return f"{'*' * 8}\u2026{value[-4:]}"

def get_default_editor():
    """Get the configured editor, or the best available platform default."""
    from .editor import configured_editor, default_editor
    return configured_editor() or default_editor()


def register_subcommand(subparsers):
    """Register the config subcommand."""
    parser = subparsers.add_parser(
        'config',
        help='Manage crucible configuration',
        description='View and modify crucible configuration settings',
        formatter_class=lambda prog: term.ColorHelpFormatter(prog, max_help_position=35),
        epilog="""
Examples:
    # Interactive setup wizard
    crucible config init

    # Show all configuration
    crucible config show

    # Get a specific value
    crucible config get api_url

    # Set a value
    crucible config set api_key YOUR_API_KEY
    crucible config set read_timeout 120

    # Remove an override and return to its default
    crucible config unset api_url

    # Show config file location
    crucible config path

    # Edit config file directly
    crucible config edit

Configuration keys (by section):
  [crucible]  -- API connection
    api_key             Crucible API authentication key (required)
    api_url             Crucible API endpoint URL
    hub_url             Crucible Hub URL, for signing in and API keys (optional)
    auth_store          Where `crucible login` keeps tokens: auto, keyring, file, memory
    elevation_timeout   Idle minutes before the shell switches elevation off (default 15, 0 never)
    current_project     Current project ID (optional)

  [cache]
    cache_dir           Directory for caching downloaded data

  [display]  -- UI preferences
    editor              Preferred editor for interactive edit commands
    sample_group_by     Default group-by for 'sample list' (type, project)
    dataset_group_by    Default group-by for 'dataset list' (measurement, session, format, instrument)

  [network]  -- timeouts and pagination
    connect_timeout     TCP connect timeout in seconds (default 5)
    read_timeout        HTTP read timeout per request in seconds (default 30)
    default_limit       Maximum results for list/search commands (default 100)

Priority order (highest to lowest):
    1. Environment variables (CRUCIBLE_API_KEY, CRUCIBLE_READ_TIMEOUT, etc.)
    2. Config file (~/.config/nano-crucible/config.ini)
    3. Defaults

Settings removed in 4.0.0 (graph_explorer_url, current_session, upload_protocol,
upload_chunk_size_mb) are ignored; `config show` lists any left in your file and
`config unset KEY` removes them. CRUCIBLE_CURRENT_PROJECT was removed too: use
--project-id, or the shell's 'use PROJECT_ID' command.
"""
    )

    subparsers_config = parser.add_subparsers(
        title='config commands',
        dest='config_command',
        help='Configuration operations'
    )

    # init - Interactive setup
    init_parser = subparsers_config.add_parser(
        'init',
        help='Interactive configuration setup'
    )
    init_parser.set_defaults(func=cmd_init)

    # show - Display all config
    show_parser = subparsers_config.add_parser(
        'show',
        help='Show current configuration'
    )
    show_parser.add_argument(
        '--secrets',
        action='store_true',
        help='Show API key (hidden by default)'
    )
    show_parser.set_defaults(func=cmd_show)

    # get - Get specific value
    get_parser = subparsers_config.add_parser(
        'get',
        help='Get a configuration value'
    )
    get_parser.add_argument(
        'key',
        choices=['api_key', 'api_url', 'hub_url', 'current_project',
                 'privilege_mode', 'elevation_timeout', 'auth_store', 'cache_dir',
                 'editor', 'sample_group_by', 'dataset_group_by',
                 'include_metadata', 'include_links', 'pager', 'update_check',
                 'connect_timeout', 'read_timeout', 'default_limit',
                 'upload_max_workers'],
        help='Configuration key to retrieve'
    )
    get_parser.set_defaults(func=cmd_get)

    # set - Set a value
    set_parser = subparsers_config.add_parser(
        'set',
        help='Set a configuration value'
    )
    set_parser.add_argument(
        'key',
        choices=['api_key', 'api_url', 'hub_url', 'current_project',
                 'privilege_mode', 'elevation_timeout', 'auth_store', 'cache_dir',
                 'editor', 'sample_group_by', 'dataset_group_by',
                 'include_metadata', 'include_links', 'pager', 'update_check',
                 'connect_timeout', 'read_timeout', 'default_limit',
                 'upload_max_workers'],
        help='Configuration key to set'
    )
    set_parser.add_argument(
        'value',
        help='Value to set'
    )
    set_parser.set_defaults(func=cmd_set)

    unset_parser = subparsers_config.add_parser(
        'unset',
        help='Remove a configuration override'
    )
    unset_parser.add_argument(
        'key',
        choices=['api_key', 'api_url', 'hub_url', 'current_project',
                 'privilege_mode', 'elevation_timeout', 'auth_store', 'cache_dir',
                 'editor', 'sample_group_by', 'dataset_group_by',
                 'include_metadata', 'include_links', 'pager', 'update_check',
                 'connect_timeout', 'read_timeout', 'default_limit',
                 'upload_max_workers',
                 'graph_explorer_url', 'current_session', 'upload_protocol', 'upload_chunk_size_mb'],
        help='Configuration key to remove from the config file'
    )
    unset_parser.set_defaults(func=cmd_unset)

    # path - Show config file location
    path_parser = subparsers_config.add_parser(
        'path',
        help='Show configuration file path'
    )
    path_parser.set_defaults(func=cmd_path)

    # edit - Open config file in editor
    edit_parser = subparsers_config.add_parser(
        'edit',
        help='Edit configuration file'
    )
    edit_parser.set_defaults(func=cmd_edit)

    # If no subcommand provided, show help
    parser.set_defaults(func=lambda args: parser.print_help())


def credential_settings() -> dict:
    """The settings that decide which credential the client uses, for apply_credential_change()."""
    from crucible.config import config
    return {'api_url': config.api_url.rstrip('/'), 'api_key': config._data.get('api_key'),
            'key_from_env': config.source('api_key') == 'environment'}


def apply_credential_change(before: dict, args=None) -> None:
    """Bring the stored sign-in in line with a config change to api_url or api_key.

    A sign-in outranks an API key from the config file, so a changed or removed
    key ends the sign-in for the configured API. Sign-ins are kept per API URL,
    so pointing at another API leaves the old one's sign-in for when you switch
    back, except that a sign-in moves with an API that moved to a new address.
    """
    from crucible.config import config
    from ..auth.session import carry_sign_in, sign_out
    from ..auth.store import signed_in, store_for
    from .helpers import show_warning

    after = credential_settings()
    url = after['api_url']
    key_changed = before['api_key'] != after['api_key'] and not after['key_from_env']
    if before['api_url'] != url:
        carried = carry_sign_in(before['api_url'], url)
        if carried:
            term.success(f"Your sign-in moved with the API to {url}.", args)
        elif after['api_key'] and not key_changed and not after['key_from_env']:
            show_warning(f"An API key is still configured and will be sent to {url}; "
                         f"unset it with `crucible config unset api_key` if it belongs to "
                         f"{before['api_url']}.")
    if key_changed:
        entry = signed_in(url)
        if entry is not None:
            sign_out(url, store_for(entry))
            config._client = None
            then = 'commands now use the new API key' if after['api_key'] else 'you are signed out'
            term.success(f"Ended the sign-in to {url}; {then}.", args)


def cmd_init(args):
    """Interactive configuration wizard."""
    from crucible.config import create_config_file, config
    from .helpers import (
        prompt_confirm,
        prompt_optional,
        prompt_secret,
        show_warning,
        validate_http_url,
    )
    from ..utils.identifiers import validate_slug

    term.header("Crucible Configuration Setup")
    print("")
    print("  This wizard will help you configure nano-crucible.\n")

    active_overrides = [
        name for name in (
            'CRUCIBLE_API_KEY',
            'CRUCIBLE_API_URL',
            'CRUCIBLE_CACHE_DIR',
            'CRUCIBLE_HUB_URL',
        )
        if os.environ.get(name) is not None
    ]
    if active_overrides:
        show_warning(
            "Environment variables override values saved by this wizard: "
            + ', '.join(active_overrides)
        )

    # Check if config exists
    config_file = config.config_file_path
    if config_file.exists():
        print(f"Configuration file already exists: {config_file}")
        if not prompt_confirm("Overwrite the existing configuration?"):
            print("Cancelled.")
            return

    from crucible.config.config import Config as _Cfg
    print("\n1. Crucible API URL (optional)")
    print(f"   Press Enter to use the built-in default ({_Cfg.DEFAULT_API_URL})")
    api_url = prompt_optional("API URL", validator=validate_http_url)

    print("\n2. Crucible API Key (required)")
    api_key = _offer_browser_key(api_url or os.environ.get('CRUCIBLE_API_URL') or _Cfg.DEFAULT_API_URL)
    if api_key is None:
        print(f"   Paste a key from the Crucible Hub ({config.hub_url}/account#api-keys), or from "
              "`crucible account keys create NAME` on a computer with a browser.")
        api_key = prompt_secret("API Key", option='CRUCIBLE_API_KEY')

    # Get cache directory
    print("\n3. Cache Directory (optional)")
    print(f"   Press Enter to use default: {config.cache_dir}")
    cache_dir = prompt_optional("Cache directory")

    print("\n4. Crucible Hub URL (optional)")
    print(f"   Press Enter to use default: {_Cfg.DEFAULT_HUB_URL}")
    hub_url = prompt_optional("Hub URL", validator=validate_http_url)

    # Get current project
    print("\n5. Current Project ID (optional)")
    print("   Project ID to use when --project-id is not specified")
    current_project = prompt_optional(
        "Project ID", validator=lambda value: validate_slug(value, 'project'))

    # Create config file
    before = credential_settings()
    try:
        created_path = create_config_file(
            api_key=api_key,
            api_url=api_url,
            cache_dir=cache_dir,
            hub_url=hub_url,
            current_project=current_project
        )
        print()
        term.success(f"Configuration saved to: {created_path}", args)
        apply_credential_change(before, args)
        print("\nYou can now use crucible commands!")
        print("Example: crucible dataset create -i input.lmp -t lammps --project-id my-project")
    except Exception as e:
        logger.error(f"Error creating configuration: {e}")
        sys.exit(1)


def _offer_browser_key(api_url):
    """Sign in with this computer's browser and create a key, or None to paste one."""
    import socket

    import requests

    from ..auth import oauth
    from ..auth.errors import SignInError
    from ..auth.loopback import browser_available
    from ..auth.session import SessionCredential, sign_in
    from ..auth.store import TokenStore
    from ..client import CrucibleClient
    from .code_prompt import TerminalCodePrompt
    from .helpers import prompt_confirm, prompt_optional, show_warning

    if not browser_available():
        print("   Creating a key here needs a browser on this computer.")
        return None
    if not prompt_confirm("Sign in with your browser now and create a key?", default=True):
        return None
    name = prompt_optional("Key name", default=f"nano-crucible on {socket.gethostname()}"[:100])

    def notify(message, url):
        print(f"   {message}\n   {url}")

    try:
        tokens = sign_in(api_url, 'browser', notify=notify, code_prompt=TerminalCodePrompt())
    except (SignInError, requests.RequestException) as exc:
        show_warning(f"Sign-in did not finish: {exc}")
        return None
    try:
        client = CrucibleClient(api_url=api_url, api_key='unused')
        client._credential = SessionCredential(tokens, TokenStore())
        client.api_key = None
        key = client.account.create_api_key(name)
    except (ValueError, requests.RequestException) as exc:
        show_warning(f"Could not create the key: {exc}")
        return None
    finally:
        oauth.revoke(tokens)
    print(f"   Created API key {key.get('name')!r} (ID {key.get('id')}), "
          f"expires {term.fmt_ts(key.get('expires_at'))}; it is saved below.")
    return key['api_key']


def cmd_show(args):
    """Show current configuration."""
    from crucible.config import config

    _p = term.field_printer(22)

    term.header("Configuration")

    cfg_path = config.config_file_path
    exists = cfg_path.exists()
    _p("Config file", cfg_path)
    _p("Exists",      "Yes" if exists else "No")

    # [crucible] — API connection
    term.subheader("[crucible]  API connection")
    try:
        api_key = config.api_key
        masked = api_key if args.secrets else _mask_secret(api_key)
        _p("api_key",           masked)
    except ValueError:
        _p("api_key",           None)
    _p("api_url",              config.api_url)
    _p("hub_url",              config.hub_url)
    _p("current_project",      config._data.get('current_project'))
    _p("elevation_timeout",    config.elevation_timeout)
    _p("project source",       config.source('current_project'))

    # [cache]
    term.subheader("[cache]")
    _p("cache_dir",            config.cache_dir)

    # [display] — UI preferences
    term.subheader("[display]  UI preferences")
    _p("editor",               config.editor)
    _p("sample_group_by",      config.sample_group_by)
    _p("dataset_group_by",     config.dataset_group_by)
    _p("pager",                config.pager)
    _p("update_check",         config.update_check)

    # [network] — timeouts and pagination
    term.subheader("[network]  timeouts / pagination")
    _p("connect_timeout",      config.connect_timeout)
    _p("read_timeout",         config.read_timeout)
    _p("default_limit",        config.default_limit)

    # [upload] — multipart upload tuning
    term.subheader("[upload]  multipart upload")
    _p("upload_max_workers",   config.upload_max_workers)

    leftovers = config.removed_in_use()
    if leftovers:
        term.subheader("Removed in 4.0.0, ignored")
        for where, name, instead in leftovers:
            fix = f"crucible config unset {name}" if where == 'config file' else f"unset {name}"
            print(f"  {name}  ({where}): {instead}.  {term.dim(fix)}")

    from crucible.config.config import Config
    env_overrides = {
        mapping['env']: os.environ.get(mapping['env'])
        for mapping in Config._CONFIG_MAP.values() if mapping['env']
    }
    active = {k: v for k, v in env_overrides.items() if v is not None}
    if active:
        term.subheader("Environment overrides")
        for env_key, value in active.items():
            secret = 'API_KEY' in env_key and not args.secrets
            display = _mask_secret(value) if secret else value
            print(f"  {env_key}  {display}")


def cmd_get(args):
    """Get a specific configuration value."""
    from crucible.config import config

    key = args.key

    try:
        value = getattr(config, key)

        if value is None:
            print(f"{key}: <not set>")
        else:
            print(value)

    except ValueError as e:
        logger.error(f"{e}")
        sys.exit(1)


def set_config_value(key, value):
    """Write a single config key=value to the INI file and reload.

    Uses configupdater so all comments and formatting in the file are
    preserved exactly.

    Shared by ``cmd_set`` and the interactive-shell ``use`` built-in.
    Returns (section, config_file_path).
    """
    from configupdater import ConfigUpdater
    from crucible.config import config
    from crucible.config.config import Config, restrict_config_permissions

    mapping = Config._CONFIG_MAP[key]
    section = mapping['section']
    ini_key = mapping['ini']

    config_file = config.config_file_path
    config_file.parent.mkdir(parents=True, exist_ok=True)

    updater = ConfigUpdater()
    if config_file.exists():
        updater.read(str(config_file))

    # Ensure the target section exists.
    if not updater.has_section(section):
        updater.add_section(section)

    # Set the value (adds the key if it doesn't exist yet).
    updater[section][ini_key] = value

    # Remove stale entry from legacy flat [crucible] section if the canonical
    # home for this key is a different section.
    if section != 'crucible' and updater.has_section('crucible'):
        if updater.has_option('crucible', ini_key):
            updater.remove_option('crucible', ini_key)

    config_file.write_text(str(updater))
    restrict_config_permissions(config_file)
    config.reload()
    return section, config_file


def cmd_set(args):
    """Set a configuration value, preserving comments."""
    key   = args.key
    value = args.value
    if key == 'privilege_mode' and value not in PRIVILEGE_MODES:
        logger.error(f"privilege_mode must be one of: {', '.join(PRIVILEGE_MODES)}.")
        sys.exit(1)
    if key == 'elevation_timeout' and not (value.isdigit()):
        logger.error("elevation_timeout must be a whole number of minutes (0 never switches off).")
        sys.exit(1)
    from ..auth.store import AUTH_STORES
    if key == 'auth_store' and value not in AUTH_STORES:
        logger.error(f"auth_store must be one of: {', '.join(AUTH_STORES)}.")
        sys.exit(1)
    before = credential_settings()
    section, config_file = set_config_value(key, value)
    term.success(f"Set {key} = {value}  (in [{section}])", args)
    term.success(f"Saved to {config_file}", args)
    apply_credential_change(before, args)


def unset_config_value(key):
    """Remove a config-file value and reload configuration."""
    from configupdater import ConfigUpdater
    from crucible.config import config
    from crucible.config.config import Config, restrict_config_permissions

    if key in Config.REMOVED_SETTINGS:
        section, ini_key, env_key, _ = Config.REMOVED_SETTINGS[key]
    else:
        mapping = Config._CONFIG_MAP[key]
        section, ini_key, env_key = mapping['section'], mapping['ini'], mapping['env']
    config_file = config.config_file_path
    removed = False

    if config_file.exists():
        updater = ConfigUpdater()
        updater.read(str(config_file))

        sections = [section]
        if section != 'crucible':
            sections.append('crucible')

        for candidate in sections:
            if updater.has_section(candidate) and updater.has_option(candidate, ini_key):
                updater.remove_option(candidate, ini_key)
                removed = True

        if removed:
            config_file.write_text(str(updater))
            restrict_config_permissions(config_file)

    config.reload()
    return removed, config_file, env_key


def cmd_unset(args):
    """Remove a configuration override."""
    before = credential_settings()
    removed, config_file, env_key = unset_config_value(args.key)

    if removed:
        print(f"Unset {args.key} in {config_file}")
    else:
        print(f"{args.key} is not set in {config_file}")

    if env_key and os.environ.get(env_key) is not None:
        print(f"{env_key} remains active and takes precedence")
    apply_credential_change(before, args)


def cmd_path(args):
    """Show configuration file path."""
    from crucible.config import config

    config_file = config.config_file_path
    print(config_file)

    if config_file.exists():
        print(f"(exists, {config_file.stat().st_size} bytes)")
    else:
        print("(does not exist yet)")
        print("\nCreate it with: crucible config init")


def cmd_edit(args):
    """Open config file in editor."""
    from crucible.config import config

    config_file = config.config_file_path

    if not config_file.exists():
        print(f"Config file does not exist: {config_file}")
        print("Create it first with: crucible config init")
        sys.exit(1)

    from .editor import editor_command, edit_file

    editor = get_default_editor()
    cmd = editor_command(editor)
    print(f"Opening {config_file} with {' '.join(cmd)}...")

    before = credential_settings()
    try:
        edit_file(config_file, editor)
        print()
        term.success("Config file updated", args)
        config.reload()
        term.success("Configuration reloaded", args)
        apply_credential_change(before, args)
    except subprocess.CalledProcessError as e:
        logger.error(f"Error editing file: {e}")
        sys.exit(1)
    except FileNotFoundError:
        logger.error(f"Editor not found: {editor}")
        logger.error("Set your editor with: crucible config set editor notepad "
                     "(or code --wait, vim, ...)")
        sys.exit(1)
