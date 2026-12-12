import io
import os
import stat

import pytest

from scriber import create_app, settings, uploads
from scriber.ocr import local_ocr


@pytest.fixture
def isolated_private(monkeypatch, tmp_path):
    private = tmp_path / 'private'
    monkeypatch.setattr(settings, 'PRIVATE', private)
    return private


@pytest.mark.parametrize('environment_key,expected', [(None, 'fixture-key'), ('environment-key', 'environment-key')])
def test_configuration_only_loads_from_private(monkeypatch, tmp_path, isolated_private, environment_key, expected):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('PYTHON_DOTENV_DISABLED', raising=False)
    monkeypatch.setenv('OLLAMA_API_KEY', environment_key or '')
    if environment_key is None:
        monkeypatch.delenv('OLLAMA_API_KEY')
    monkeypatch.delenv('CUSTOM_OPENAI_API_KEY', raising=False)
    (tmp_path / '.env').write_text('CUSTOM_OPENAI_API_KEY=wrong-file\n')
    settings.private_tmp()
    env = isolated_private / '.env'
    env.touch(mode=0o600)
    env.write_text('OLLAMA_API_KEY=fixture-key\n')
    settings.load_settings()
    assert os.environ['OLLAMA_API_KEY'] == expected
    assert 'CUSTOM_OPENAI_API_KEY' not in os.environ
    if os.name == 'posix':
        assert stat.S_IMODE(isolated_private.stat().st_mode) == 0o700
        assert stat.S_IMODE((isolated_private / 'tmp').stat().st_mode) == 0o700


def test_private_files_are_not_served(isolated_private):
    app = create_app()
    (isolated_private / 'decoy.txt').write_text('private fixture')
    with app.test_client() as client:
        for path in ('/private/decoy.txt', '/static/private/decoy.txt', '/static/../private/decoy.txt',
                     '/static/%2e%2e/private/decoy.txt'):
            response = client.get(path)
            assert response.status_code == 404
            assert b'private fixture' not in response.data


@pytest.mark.parametrize('truncated', [False, True])
def test_large_multipart_file_spills_only_to_private_tmp(monkeypatch, isolated_private, truncated):
    app = create_app()
    paths, buffers = [], []
    spooled = uploads.SpooledTemporaryFile

    def record(*args, **kwargs):
        paths.append(kwargs['dir'])
        stream = spooled(*args, **kwargs)
        buffers.append(stream)
        return stream

    monkeypatch.setattr(uploads, 'SpooledTemporaryFile', record)
    with app.test_client() as client:
        headers = {'X-Scriber': '1'}
        data = b'x' * (600 * 1024)
        if truncated:
            part = b'--example\r\nContent-Disposition: form-data; name="file"; filename="invalid.pdf"\r\n\r\n'
            response = client.post('/api/pdf/info', headers=headers, data=part + data,
                                   content_type='multipart/form-data; boundary=example')
        else:
            response = client.post('/api/pdf/info', headers=headers, data={'file': (io.BytesIO(data), 'invalid.pdf')})
        assert response.status_code == 400
    assert paths == [isolated_private / 'tmp']
    assert buffers[0]._rolled and buffers[0].closed
    assert not list((isolated_private / 'tmp').iterdir())


def test_old_request_header_is_accepted_but_not_required(isolated_private):
    with create_app().test_client() as client:
        for header in ('X-Scriber', 'X-Scriba'):
            assert client.post('/api/preset', headers={header: '1'}, json={'format': {'page': {}}}).status_code == 200
        assert client.post('/api/preset', headers={'X-Scriber': '0', 'X-Scriba': '1'}).status_code == 403
        assert client.post('/api/preset').status_code == 403


def test_tessdata_accepts_legacy_environment_without_overriding_current(monkeypatch):
    monkeypatch.delenv('SCRIBER_TESSDATA_FAST', raising=False)
    monkeypatch.setenv('SCRIBA_TESSDATA_FAST', '/old/fixture')
    assert local_ocr.data_dir('fast') == '/old/fixture'
    monkeypatch.setenv('SCRIBER_TESSDATA_FAST', '/new/fixture')
    assert local_ocr.data_dir('fast') == '/new/fixture'
