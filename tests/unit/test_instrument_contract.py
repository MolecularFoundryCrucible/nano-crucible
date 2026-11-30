"""Unit coverage for instrument API and CLI contract alignment."""

import argparse
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from crucible.cli import instrument as instrument_cli
from crucible.cli import term
from crucible.models import Instrument, ProjectMember, ResourceCapabilities
from crucible.resources.instruments import InstrumentOperations


MFID = '0tkn2knjast3h0008nyq9zps2c'
USER_MFID = '0tkvpezyz1zzf00076nahf85j4'


def make_ops():
    return InstrumentOperations(MagicMock())


def make_parser(register):
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest='command')
    register(subparsers)
    return parser


def test_list_preserves_positional_limit_and_offset():
    operations = make_ops()
    operations._paginate = MagicMock(return_value=[])

    operations.list(False, 5, 2)

    operations._paginate.assert_called_once_with('/instruments', {}, 5, 2, cursor=None)


def test_list_requests_owner_and_status_filters():
    operations = make_ops()
    operations._paginate = MagicMock(return_value=[{
        'unique_id': MFID,
        'instrument_id': 'team-i',
        'owner_orcid': USER_MFID,
    }])

    result = operations.list(
        include_metadata=True,
        include_owner=True,
        status='maintenance',
        limit=7,
    )

    operations._paginate.assert_called_once_with(
        '/instruments',
        {
            'include_metadata': True,
            'include_owner': True,
            'status': 'maintenance',
        },
        7,
        0,
        cursor=None,
    )
    assert result[0]['owner_orcid'] == USER_MFID


def test_list_rejects_unknown_status():
    with pytest.raises(ValueError, match='status must be one of'):
        make_ops().list(status='retired')


def test_search_can_request_expanded_owners():
    operations = make_ops()
    operations._request = MagicMock(return_value={'items': [{'unique_id': MFID}]})

    operations.search('team', limit=4, include_owner=True)

    operations._request.assert_called_once_with(
        'get', '/instruments/search',
        params={'q': 'team', 'limit': 4, 'include_owner': True},
    )


def test_search_can_filter_by_lifecycle_status():
    operations = make_ops()
    operations._request = MagicMock(return_value={'items': []})

    operations.search('team', status='maintenance')

    operations._request.assert_called_once_with(
        'get', '/instruments/search',
        params={'q': 'team', 'limit': 20, 'status': 'maintenance'},
    )


def test_search_rejects_unknown_status():
    with pytest.raises(ValueError, match='status must be one of'):
        make_ops().search('team', status='retired')


def test_set_status_uses_dedicated_route_and_parses_response():
    operations = make_ops()
    operations._request = MagicMock(return_value={
        'unique_id': MFID,
        'instrument_id': 'team-i',
        'status': 'maintenance',
    })

    result = operations.set_status(MFID, 'maintenance')

    operations._request.assert_called_once_with(
        'post', f'/instruments/{MFID}/status',
        params={'status': 'maintenance'},
    )
    assert result['status'] == 'maintenance'


def test_set_status_rejects_unknown_status():
    with pytest.raises(ValueError, match='status must be one of'):
        make_ops().set_status(MFID, 'retired')


def test_list_service_accounts_parses_members():
    operations = make_ops()
    operations._request = MagicMock(return_value=[{
        'unique_id': USER_MFID,
        'username': 'instrument-operator',
        'first_name': 'Instrument',
        'last_name': 'Operator',
        'is_service_account': True,
        'role': 'editor',
    }])

    result = operations.list_service_accounts(MFID)

    operations._request.assert_called_once_with(
        'get', f'/instruments/{MFID}/service_accounts')
    assert result[0].username == 'instrument-operator'
    assert result[0].role == 'editor'


def test_update_rejects_owner_fields_locally():
    operations = make_ops()
    operations._request = MagicMock()

    with pytest.raises(ValueError, match='transfer_ownership'):
        operations.update(MFID, owner='another-user')

    operations._request.assert_not_called()


def test_create_rejects_expanded_owner_object():
    operations = make_ops()

    with pytest.raises(ValueError, match='must be a string identifier'):
        operations.create(Instrument(
            instrument_id='team-i',
            instrument_name='TEAM I',
            location='72-150',
            owner={
                'unique_id': USER_MFID,
                'username': 'test-user-one',
                'first_name': 'Test',
                'last_name': 'User One',
            },
        ))




def test_create_omits_inherited_response_fields():
    operations = make_ops()
    operations._request = MagicMock(side_effect=[
        {'total': 0, 'items': []},
        {'unique_id': MFID, 'instrument_id': 'team-i'},
    ])

    operations.create(Instrument(
        instrument_id='team-i',
        instrument_name='TEAM I',
        location='72-150',
        capabilities=ResourceCapabilities(
            can_edit=True,
            can_manage_access=True,
            can_change_status=True,
            can_transfer=True,
            max_grant_role='admin',
        ),
    ))

    assert operations._request.call_args.kwargs['json'] == {
        'instrument_id': 'team-i',
        'instrument_name': 'TEAM I',
        'location': '72-150',
    }


def test_create_dict_omits_response_capabilities():
    operations = make_ops()
    operations._request = MagicMock(side_effect=[
        {'total': 0, 'items': []},
        {'unique_id': MFID, 'instrument_id': 'team-i'},
    ])

    operations.create({
        'instrument_id': 'team-i',
        'instrument_name': 'TEAM I',
        'location': '72-150',
        'capabilities': {
            'can_edit': True,
            'can_manage_access': True,
            'can_change_status': True,
            'can_transfer': True,
            'max_grant_role': 'admin',
        },
    })

    assert 'capabilities' not in operations._request.call_args.kwargs['json']


def test_update_rejects_response_capabilities():
    operations = make_ops()
    operations._request = MagicMock()

    with pytest.raises(ValueError, match='response-only'):
        operations.update(MFID, capabilities={})

    operations._request.assert_not_called()


def test_mfid_backed_owner_is_not_linked_to_orcid(monkeypatch):
    from crucible.config import config

    monkeypatch.setattr(term, '_tty', lambda stream=None: True)
    monkeypatch.setattr(term, '_interactive', lambda stream=None: True)
    monkeypatch.setitem(
        config._data, 'hub_url', 'https://example.org/hub')
    rendered = term.fmt_owner({
        'owner_orcid': USER_MFID,
        'owner': {
            'unique_id': USER_MFID,
            'username': 'test-user-one',
            'first_name': 'Test',
            'last_name': 'User One',
        },
    })

    assert 'T. User One' in rendered
    assert '(@test-user-one)' in rendered
    assert 'orcid.org' not in rendered
    assert f'https://example.org/hub/users/{USER_MFID}' in rendered


def test_list_parser_exposes_status_and_json():
    args = make_parser(instrument_cli._register_list).parse_args([
        'list', '--status', 'maintenance', '--json',
    ])

    assert args.status == 'maintenance'
    assert args.json is True


def test_search_parser_exposes_status():
    args = make_parser(instrument_cli._register_search).parse_args([
        'search', 'team', '--status', 'decommissioned',
    ])

    assert args.status == 'decommissioned'


def test_set_status_parser_dispatches_lifecycle_values():
    args = make_parser(instrument_cli._register_set_status).parse_args([
        'set-status', MFID, 'maintenance',
    ])

    assert args.instrument_mfid == MFID
    assert args.status == 'maintenance'
    assert args.func is instrument_cli._execute_set_status


def test_list_service_accounts_parser_dispatches():
    args = make_parser(instrument_cli._register_list_service_accounts).parse_args([
        'list-service-accounts', MFID,
    ])

    assert args.instrument_mfid == MFID
    assert args.func is instrument_cli._execute_list_service_accounts


def test_create_parser_leaves_owner_optional():
    args = make_parser(instrument_cli._register_create).parse_args([
        'create', '--instrument-id', 'team-i', '--name', 'TEAM I',
        '--location', '72-150',
    ])

    assert args.owner is None


def test_update_parser_no_longer_accepts_owner():
    parser = make_parser(instrument_cli._register_update)

    with pytest.raises(SystemExit):
        parser.parse_args(['update', MFID, '--owner', 'another-user'])


def test_transfer_parser_defaults_to_preview():
    args = make_parser(instrument_cli._register_transfer_ownership).parse_args([
        'transfer-ownership', MFID, 'new-owner',
    ])

    assert args.instrument_mfid == MFID
    assert args.new_owner == 'new-owner'
    assert args.confirm is False


def test_cli_list_requests_owners_and_formats_public_owner(monkeypatch, capsys):
    client = SimpleNamespace(instruments=SimpleNamespace())
    client.instruments.list = MagicMock(return_value=[{
        'unique_id': MFID,
        'instrument_id': 'team-i',
        'instrument_name': 'TEAM I',
        'owner_orcid': USER_MFID,
        'owner': {
            'unique_id': USER_MFID,
            'username': 'test-user-one',
            'first_name': 'Test',
            'last_name': 'User One',
        },
        'status': 'active',
        'role': 'editor',
    }])
    monkeypatch.setattr('crucible.config.get_client', lambda: client)
    args = SimpleNamespace(
        limit=10,
        include_metadata=False,
        status=None,
        json=False,
        debug=False,
    )

    instrument_cli._execute_list(args)

    client.instruments.list.assert_called_once_with(
        limit=10,
        include_metadata=False,
        include_owner=True,
        status=None,
        sort=None,
        direction=None,
    )
    output = capsys.readouterr().out
    assert 'T. User One' in output
    assert "{'unique_id'" not in output
    assert 'MY ROLE' in output
    assert 'editor' in output


def test_cli_set_status_dispatches_and_displays_result(monkeypatch, capsys):
    operations = SimpleNamespace(set_status=MagicMock(return_value={
        'unique_id': MFID,
        'instrument_id': 'team-i',
        'instrument_name': 'TEAM I',
        'location': '72-150',
        'status': 'maintenance',
    }))
    monkeypatch.setattr(
        'crucible.config.get_client',
        lambda: SimpleNamespace(instruments=operations),
    )

    instrument_cli._execute_set_status(SimpleNamespace(
        instrument_mfid=MFID,
        status='maintenance',
        debug=False,
    ))

    operations.set_status.assert_called_once_with(MFID, 'maintenance')
    output = capsys.readouterr().out
    assert 'Success:' in output
    assert 'maintenance' in output


def test_cli_lists_instrument_service_accounts(monkeypatch, capsys):
    member = ProjectMember(
        unique_id=USER_MFID,
        username='instrument-operator',
        first_name='Instrument',
        last_name='Operator',
        is_service_account=True,
        role='editor',
    )
    operations = SimpleNamespace(
        list_service_accounts=MagicMock(return_value=[member]))
    monkeypatch.setattr(
        'crucible.config.get_client',
        lambda: SimpleNamespace(instruments=operations),
    )

    instrument_cli._execute_list_service_accounts(SimpleNamespace(
        instrument_mfid=MFID,
        debug=False,
    ))

    operations.list_service_accounts.assert_called_once_with(MFID)
    output = capsys.readouterr().out
    assert 'instrument-operator' in output
    assert 'editor' in output


def _instrument_cli(argv, client, monkeypatch):
    import argparse
    from crucible.cli import instrument as instrument_cli

    monkeypatch.setattr('crucible.config.get_client', lambda: client)
    parser = argparse.ArgumentParser()
    instrument_cli.register_subcommand(parser.add_subparsers(dest='resource'))
    args = parser.parse_args(['instrument'] + argv)
    args.func(args)


def test_add_user_refuses_without_manage_access(monkeypatch, capsys):
    from unittest.mock import MagicMock

    client = MagicMock()
    client.instruments.get.return_value = {
        'unique_id': '0tkn2knjast3h0008nyq9zps2c',
        'capabilities': {'can_manage_access': False}}

    with pytest.raises(SystemExit):
        _instrument_cli(['add-user', 'titan', '--user', 'jdoe'], client, monkeypatch)

    client.instruments.add_user.assert_not_called()
    assert 'need admin' in capsys.readouterr().err


def test_add_user_grants_the_requested_role(monkeypatch):
    from unittest.mock import MagicMock
    from crucible.models import AccessGrant

    client = MagicMock()
    client.instruments.get.return_value = {
        'unique_id': '0tkn2knjast3h0008nyq9zps2c',
        'capabilities': {'can_manage_access': True}}
    client.instruments.add_user.return_value = AccessGrant(
        principal_id='u', principal_type='user', permission='admin')

    _instrument_cli(['add-user', 'titan', '--user', 'jdoe', '--role', 'admin'],
                    client, monkeypatch)

    client.instruments.add_user.assert_called_once_with(
        '0tkn2knjast3h0008nyq9zps2c', 'jdoe', 'admin')


def test_list_mine_asks_for_every_membership(monkeypatch):
    from unittest.mock import MagicMock

    client = MagicMock()
    client.instruments.list.return_value = []

    _instrument_cli(['list', '--mine'], client, monkeypatch)

    assert client.instruments.list.call_args.kwargs['affiliation'] == ['owner', 'member']


@pytest.mark.parametrize('action', ['grant', 'revoke'])
def test_instrument_access_grants_point_to_the_member_commands(monkeypatch, capsys, action):
    from unittest.mock import MagicMock

    client = MagicMock()
    with pytest.raises(SystemExit):
        _instrument_cli(['access', action, 'titan', 'users', 'alice', 'editor'], client, monkeypatch)

    assert 'add-user' in capsys.readouterr().err
    client.instruments.set_access.assert_not_called()


def test_instrument_access_list_still_works(monkeypatch):
    from unittest.mock import MagicMock

    client = MagicMock()
    client.instruments.list_access.return_value = []
    _instrument_cli(['access', 'list', 'titan'], client, monkeypatch)
    client.instruments.list_access.assert_called_once_with('titan')


def test_settings_carry_the_etag_and_merge_changes():
    operations = make_ops()

    def request(method, path, response_headers=None, **kwargs):
        response_headers['etag'] = '"s2"'
        return {'schema_version': 1, 'revision': 2, 'settings': {'default_store_id': 'nersc'}}
    operations._request = MagicMock(side_effect=request)

    read = operations.get_settings('tem1')
    operations.update_settings('tem1', etag=read['etag'], default_store_id=None)

    assert read['etag'] == '"s2"'
    first, second = operations._request.call_args_list
    assert first.args == ('get', '/instruments/tem1/settings')
    assert second.args == ('patch', '/instruments/tem1/settings')
    assert second.kwargs['json'] == {'default_store_id': None}
    assert second.kwargs['headers'] == {'If-Match': '"s2"'}


def test_settings_command_builds_one_merge_patch(monkeypatch):
    from crucible.cli import _settings

    client = SimpleNamespace(instruments=MagicMock())
    client.instruments.update_settings.return_value = {'settings': {}}
    monkeypatch.setattr('crucible.config.get_client', lambda: client)
    args = make_parser(instrument_cli.register_subcommand).parse_args(
        ['instrument', 'settings', 'tem1', '--set', 'retention=30', '--set', 'note=raw',
         '--unset', 'old', '--store', 'nersc', '--json'])

    args.func(args)

    client.instruments.update_settings.assert_called_once_with(
        'tem1', retention=30, note='raw', old=None, default_store_id='nersc')
