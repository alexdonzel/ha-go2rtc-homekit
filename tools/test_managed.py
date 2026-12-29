"""Exercise both managed-server modes with the real Core image."""
import asyncio
import json
import platform
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock

import yaml
from aiohttp import ClientResponseError, RequestInfo
from yarl import URL
from multidict import CIMultiDict, CIMultiDictProxy
from custom_components.go2rtc import _testbuild as tb, server


def check_config(root):
    tb._COMPONENTS = root
    tb.bundled_go2rtc = lambda: "go2rtc"
    package = root / "fdk_aac_eld"
    binary = package / "bin" / platform.machine() / "eld-enc"
    binary.parent.mkdir(parents=True)
    binary.touch()

    def render(debug=False):
        f = server._create_temp_file(debug, "test", "test", str(root))
        return yaml.safe_load(Path(f).read_text())

    assert "transcode" not in render()
    for v in ("3.0.0.2", "3.0.0.3"):
        (package / "manifest.json").write_text(json.dumps(dict(domain="fdk_aac_eld", version=v)))
        plain = render()
        assert not plain["api"]["listen"]
        assert plain["api"]["unix_listen"]
        if v.endswith(".2"):
            assert "transcode" not in plain
        else:
            assert plain["exec"]["allow_paths"] == ["ffmpeg", str(binary)]
            assert plain["transcode"]["doorbell_eld"] == f"{binary} --nut#output=eld/16000/1"
        debug = render(True)
        assert "transcode" not in debug
        assert debug["exec"]["allow_paths"] == ["ffmpeg"]


async def check_client():
    url = URL("http://localhost/api/streams?src=PRIVATE_MARKER")
    headers = CIMultiDictProxy(CIMultiDict(Authorization="PRIVATE_MARKER"))
    resp = Mock()
    resp.raise_for_status.side_effect = ClientResponseError(RequestInfo(url, "PUT", headers, url), (), status=400)
    session = Mock(request=AsyncMock(return_value=resp))
    client = tb.go2rtc_rest._BaseClient(session, "http://localhost")
    try:
        await client.request("PUT", "/api/streams", params={"src": "PRIVATE_MARKER"})
    except ClientResponseError as e:
        assert "PRIVATE_MARKER" not in repr(e)
        assert e.status == 400 and not e.request_info.headers
    else:
        raise AssertionError("Missing HTTP error")
    decoded = tb.go2rtc_rest._GET_STREAMS_DECODER.decode({"camera": {"producers": [{"source": "test"}]}})
    assert decoded["camera"].producers[0].url == "test"


with TemporaryDirectory() as tmp:
    check_config(Path(tmp))
asyncio.run(check_client())

from custom_components.go2rtc.diagnostics import _binaries
report = _binaries()
print("Core image binary fingerprints", report["ffmpeg_sha256"], report["libavcodec_sha256"])
assert report["ffmpeg_sha256"]
