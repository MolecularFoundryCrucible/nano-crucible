import warnings
from types import SimpleNamespace

import pytest

from crucible.cli.config import unset_config_value
from crucible.cli.whoami import execute as execute_whoami
from crucible.client import CrucibleClient
from crucible.config import config as global_config
from crucible.config.config import Config


def test_config_defaults_to_v3_api(monkeypatch):
    monkeypatch.setattr(Config, "_load", lambda self: None)

    config = Config()

    assert config.api_url == "https://crucible.lbl.gov/api/v3"


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_client_warns_for_legacy_api_path(version):
    with pytest.warns(FutureWarning, match=f"API {version}"):
        CrucibleClient(
            api_url=f"https://crucible.lbl.gov/api/{version}",
            api_key="test",
        )


def test_client_accepts_custom_url_without_legacy_warning():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        CrucibleClient(
            api_url="https://crucible.lbl.gov/testapi-staging",
            api_key="test",
        )

    assert not caught


def test_cli_surfaces_legacy_api_warning(monkeypatch, capsys):
    original_data = global_config._data.copy()
    original_client = global_config._client
    global_config._data = {
        "api_key": "test",
        "api_url": "https://crucible.lbl.gov/api/v2",
    }
    global_config._client = None
    monkeypatch.setattr(
        CrucibleClient,
        "whoami",
        lambda self: {
            "user_info": {
                "unique_id": "0000-0001-6402-3752",
                "username": "test-user",
                "first_name": "Test",
                "last_name": "User",
            }
        },
    )

    try:
        with pytest.warns(FutureWarning, match="API v2"):
            execute_whoami(SimpleNamespace(verbose=False, debug=False))
    finally:
        global_config._data = original_data
        global_config._client = original_client

    capsys.readouterr()


def test_unset_api_url_restores_package_default(monkeypatch, tmp_path):
    config_file = tmp_path / "config.ini"
    config_file.write_text(
        "[crucible]\n"
        "api_key = test\n"
        "api_url = https://crucible.lbl.gov/api/v2\n"
    )
    original_data = global_config._data.copy()
    original_sources = global_config._sources.copy()

    monkeypatch.delenv("CRUCIBLE_API_URL", raising=False)
    monkeypatch.setattr(
        Config,
        "config_file_path",
        property(lambda self: config_file),
    )

    try:
        removed, path, env_key = unset_config_value("api_url")

        assert removed is True
        assert path == config_file
        assert env_key == "CRUCIBLE_API_URL"
        assert "api_url" not in config_file.read_text()
        assert global_config.api_url == Config.DEFAULT_API_URL
    finally:
        global_config._data = original_data
        global_config._sources = original_sources




def test_config_tracks_environment_and_file_sources(monkeypatch, tmp_path):
    config_file = tmp_path / "config.ini"
    config_file.write_text(
        "[crucible]\n"
        "api_key = test\n"
        "current_project = saved-project\n"
    )
    monkeypatch.setattr(
        Config,
        "config_file_path",
        property(lambda self: config_file),
    )
    monkeypatch.delenv("CRUCIBLE_CURRENT_PROJECT", raising=False)

    config = Config()

    assert config.current_project == "saved-project"
    assert config.source("current_project") == "config file"

    from crucible import RemovedError
    monkeypatch.setenv("CRUCIBLE_CURRENT_PROJECT", "environment-project")
    config.reload()

    with pytest.raises(RemovedError, match="CRUCIBLE_CURRENT_PROJECT"):
        config.current_project


def _signed_in_to(url, monkeypatch):
    import time
    from crucible.auth import oauth
    from crucible.auth.session import save_sign_in
    from crucible.auth.store import FileStore
    from crucible.auth.tokens import TokenSet

    revoked = []
    monkeypatch.setattr(oauth, 'revoke', revoked.append)
    save_sign_in(TokenSet(api_url=url, access_token='t', refresh_token='r',
                          expires_at=time.time() + 3600), FileStore())
    return revoked


@pytest.mark.parametrize('change, source', [
    (lambda c: c.cmd_set(SimpleNamespace(key='api_key', value='new-key', json=False)), 'config file'),
    (lambda c: c.cmd_unset(SimpleNamespace(key='api_key', json=False)), None),
])
def test_changing_the_api_key_ends_the_sign_in_it_would_be_hidden_by(monkeypatch, change, source):
    from crucible.auth.store import signed_in
    from crucible.cli import config as config_cli
    from crucible.config import get_client
    from crucible.errors import NotSignedInError

    url = 'https://a.test/api/v4'
    config_cli.cmd_set(SimpleNamespace(key='api_url', value=url, json=False))
    config_cli.cmd_set(SimpleNamespace(key='api_key', value='old-key', json=False))
    revoked = _signed_in_to(url, monkeypatch)

    change(config_cli)

    assert signed_in(url) is None and len(revoked) == 1
    if source:
        assert get_client().credential_source == source
    else:
        with pytest.raises(NotSignedInError):
            get_client()


def test_another_api_url_keeps_its_sign_in_and_warns_about_the_key(monkeypatch, capsys):
    from crucible.auth.store import signed_in
    from crucible.cli import config as config_cli

    url = 'https://a.test/api/v4'
    config_cli.cmd_set(SimpleNamespace(key='api_url', value=url, json=False))
    config_cli.cmd_set(SimpleNamespace(key='api_key', value='a-key', json=False))
    _signed_in_to(url, monkeypatch)
    monkeypatch.setattr('crucible.auth.session.carry_sign_in', lambda old, new: False)

    config_cli.cmd_set(SimpleNamespace(key='api_url', value='https://b.test/api/v4', json=False))

    assert signed_in(url) is not None
    assert 'will be sent to https://b.test/api/v4' in capsys.readouterr().err


def test_shell_drops_its_client_when_a_config_change_leaves_no_credential(monkeypatch):
    from crucible.cli import shell
    from crucible.errors import NotSignedInError

    instance = shell.CrucibleShell.__new__(shell.CrucibleShell)
    instance.client = object()

    def rebind(keep_privilege_mode=True):
        raise NotSignedInError('no credential')
    monkeypatch.setattr(instance, 'rebind_client', rebind)

    assert instance._rebind_or_sign_out() is False
    assert instance.client is None
