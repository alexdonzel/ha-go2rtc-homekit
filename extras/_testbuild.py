"""TEST BUILD ONLY - not part of any upstream change.

Imported first by this test copy of the go2rtc integration.

Stand-ins for changes that are proposed upstream but not yet in a release
Home Assistant ships. Delete each once it is released:

1. python-go2rtc-client: accept producers that report their url as "source".
   go2rtc does this for connected HomeKit producers, which otherwise makes
   listing streams fail and every WebRTC offer for a HomeKit camera error.

2. go2rtc: the ffmpeg module puts the stream name into its loopback RTSP url
   without escaping it. Home Assistant percent-encodes camera identifiers
   (e.g. "homekit_controller_FD%3A53..."), so the RTSP server decodes the
   path, finds no stream and the "#audio=opus" transcode never starts.
   Until go2rtc escapes the name, replace unsafe characters instead of
   percent-encoding them, so names never contain "%".

3. camera: Camera.webrtc_source() (proposed with the go2rtc changes in this
   build, home-assistant/core#194065). A camera whose only source is native
   to go2rtc (HomeKit Controller's homekit://) gets live view through its
   WebRTC provider. It has no stream_source, so no HLS: media players get it
   through the MJPEG proxy. Core's camera integration can't be replaced by a
   custom copy, so these few functions are patched in here.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from typing import Literal

from aiohttp import ClientError, ClientResponse, ClientResponseError, ClientTimeout, RequestInfo
from aiohttp.client import _RequestOptions
from multidict import CIMultiDict, CIMultiDictProxy
from mashumaro.mixins.dict import DataClassDictMixin
import os
from pathlib import Path
import platform
import stat
from typing import Any

from go2rtc_client import models as go2rtc_models, rest as go2rtc_rest
from mashumaro.codecs.basic import BasicDecoder

from homeassistant.components.camera import Camera, CameraWebRTCProvider
from homeassistant.components.camera import (
    const as camera_const,
    entity as camera_entity,
    media_source as camera_media_source,
    webrtc as camera_webrtc,
)
from homeassistant.components.camera.const import StreamType
from homeassistant.core import HomeAssistant

from . import util

_LOGGER = logging.getLogger(__name__)


# Test-only copy of _BaseClient.request from python-go2rtc-client #436.
async def _request(
    self,
    method: Literal["GET", "PUT", "POST", "DELETE"],
    path: str,
    *,
    params: Mapping[str, Any] | None = None,
    data: DataClassDictMixin | dict[str, Any] | None = None,
) -> ClientResponse:
    """Make a request to the server."""
    url = self._base_url.with_path(path)
    _LOGGER.debug("request[%s] %s", method, url)
    if isinstance(data, DataClassDictMixin):
        data = data.to_dict()
    kwargs = _RequestOptions(timeout=ClientTimeout(total=10))
    if params:
        kwargs["params"] = params
    if data:
        kwargs["json"] = data
    try:
        resp = await self._session.request(method, url, **kwargs)
    except ClientError as err:
        msg = f"Server communication failure: {err}"
        raise ClientError(msg) from err

    try:
        resp.raise_for_status()
    except ClientResponseError as err:
        # The query can hold stream sources with credentials, and the
        # headers hold the server's credentials, so keep both out of the error
        request_info = RequestInfo(
            url, method, CIMultiDictProxy(CIMultiDict()), url
        )
        raise ClientResponseError(
            request_info,
            err.history,
            status=err.status,
            message=err.message,
            headers=err.headers,
        ) from None
    return resp


go2rtc_rest._BaseClient.request = _request


def _producer_pre_deserialize(cls: type, d: dict[Any, Any]) -> dict[Any, Any]:
    if "url" not in d and "source" in d:
        d["url"] = d["source"]
    return d


go2rtc_models.Producer.__pre_deserialize__ = classmethod(_producer_pre_deserialize)  # type: ignore[attr-defined]
# The decoder is compiled when created, so rebuild it to pick up the hook
go2rtc_rest._GET_STREAMS_DECODER = BasicDecoder(dict[str, go2rtc_models.Stream])  # noqa: SLF001


def _get_camera_identifier(camera: Camera) -> str:
    attr = camera.entity_id
    if camera.unique_id is not None:
        attr = f"{camera.platform.platform_name}_{camera.unique_id}"
    return "".join(c if c in util._SAFE_CHARS else "_" for c in attr)  # noqa: SLF001


util.get_camera_identifier = _get_camera_identifier


# 3. Camera WebRTC source (stand-in, see above)

if not hasattr(Camera, "webrtc_source"):

    async def _webrtc_source(self: Camera) -> str | None:
        return await self.stream_source()

    Camera.webrtc_source = _webrtc_source  # type: ignore[attr-defined]

    async def _async_get_supported_provider(
        hass: HomeAssistant, camera: Camera
    ) -> CameraWebRTCProvider | None:
        providers = hass.data.get(camera_webrtc.DATA_WEBRTC_PROVIDERS)
        if not providers or not (source := await camera.webrtc_source()):  # type: ignore[attr-defined]
            return None
        for provider in providers:
            if provider.async_is_supported(source):
                return provider
        return None

    camera_webrtc.async_get_supported_provider = _async_get_supported_provider
    camera_entity.async_get_supported_provider = _async_get_supported_provider

    def _has_own_webrtc_source(camera: Camera) -> bool:
        return getattr(camera.webrtc_source, "__func__", None) is not Camera.webrtc_source  # type: ignore[attr-defined]

    # No HLS without a source FFmpeg can open. Only HomeKit Controller uses its
    # own webrtc_source here, and it never has a stream_source.
    _camera_capabilities = Camera.camera_capabilities.fget  # type: ignore[attr-defined]

    def _capabilities(self: Camera) -> Any:
        capabilities = _camera_capabilities(self)
        if _has_own_webrtc_source(self):
            capabilities.frontend_stream_types.discard(StreamType.HLS)
        return capabilities

    Camera.camera_capabilities = property(_capabilities)  # type: ignore[assignment, method-assign]

    # Media players get a camera without HLS through the MJPEG proxy, as they
    # did before it had its own WebRTC source
    _resolve_media = camera_media_source.CameraMediaSource.async_resolve_media
    _browse_media = camera_media_source.CameraMediaSource.async_browse_media

    async def _async_resolve_media(self: Any, item: Any) -> Any:
        camera = self.hass.data[camera_const.DATA_COMPONENT].get_entity(item.identifier)
        if (
            camera is not None
            and _has_own_webrtc_source(camera)
            and StreamType.HLS not in camera.camera_capabilities.frontend_stream_types
        ):
            return camera_media_source.PlayMedia(
                f"/api/camera_proxy_stream/{camera.entity_id}", camera.content_type
            )
        return await _resolve_media(self, item)

    async def _async_browse_media(self: Any, item: Any) -> Any:
        result = await _browse_media(self, item)
        known = {child.identifier for child in result.children or []}
        for camera in self.hass.data[camera_const.DATA_COMPONENT].entities:
            if (
                camera.entity_id not in known
                and _has_own_webrtc_source(camera)
                and StreamType.HLS not in camera.camera_capabilities.frontend_stream_types
            ):
                result.children.append(
                    camera_media_source._media_source_for_camera(  # noqa: SLF001
                        self.hass, camera, camera.content_type
                    )
                )
                result.not_shown = max(0, result.not_shown - 1)
        return result

    camera_media_source.CameraMediaSource.async_resolve_media = _async_resolve_media  # type: ignore[method-assign]
    camera_media_source.CameraMediaSource.async_browse_media = _async_browse_media  # type: ignore[method-assign]


# Only opt into AAC-ELD when the installed encoder advertises NUT support.
_COMPONENTS = Path(__file__).parent.parent


def _executable(path: Path) -> str | None:
    """Return the path if the file exists, made executable if needed.

    Marketplace downloads are unpacked without file permissions.
    """
    if not path.is_file():
        return None
    mode = path.stat().st_mode
    if not mode & stat.S_IXUSR:
        os.chmod(path, mode | stat.S_IXUSR)
    return str(path)


def bundled_go2rtc() -> str | None:
    """Return the go2rtc build shipped with this test build, if any."""
    return _executable(Path(__file__).parent / "bin" / platform.machine() / "go2rtc")


def encoder_config() -> tuple[str, str]:
    """Return the additional exec allow-list entry and matching transcoder."""
    package = _COMPONENTS / "fdk_aac_eld"
    if bundled_go2rtc() is None:
        return "", ""
    try:
        manifest = json.loads((package / "manifest.json").read_text())
        version = tuple(int(part) for part in manifest["version"].split("."))
        if manifest["domain"] != "fdk_aac_eld" or version < (3, 0, 0, 3):
            return "", ""
        path = package / "bin" / platform.machine() / "eld-enc"
        if path.resolve() != path or any(c in str(path) for c in " #\t\r\n\"'\\"):
            return "", ""
        encoder = _executable(path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "", ""
    if not encoder:
        return "", ""
    source = f"{encoder} --nut#output=eld/16000/1"
    return (
        f"\n    - {json.dumps(encoder)}",
        f"\ntranscode:\n  doorbell_eld: {json.dumps(source)}\n",
    )
