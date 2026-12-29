"""Build identification for test installations. Never export streams or URLs."""

import hashlib
import json
from pathlib import Path
import platform
import shutil

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

_ROOT = Path(__file__).parent


def _digest(file: Path) -> str | None:
    try:
        if not file.is_file():
            return None
        with file.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError:
        return None


def _binaries() -> dict:
    """Only fingerprint the binaries on the managed server's search path."""
    machine = platform.machine()
    ffmpeg = shutil.which("ffmpeg")
    libs = {
        str(path.resolve())
        for directory in ("/usr/lib", "/usr/local/lib", "/usr/lib/x86_64-linux-gnu", "/usr/lib/aarch64-linux-gnu")
        for path in Path(directory).glob("libavcodec.so.*")
    }
    return {
        "arch": machine,
        "ffmpeg_sha256": _digest(Path(ffmpeg)) if ffmpeg else None,
        "libavcodec_sha256": sorted(filter(None, (_digest(Path(lib)) for lib in libs))),
        "go2rtc_sha256": _digest(_ROOT / "bin" / machine / "go2rtc"),
        "eld_enc_sha256": _digest(_ROOT.parent / "fdk_aac_eld" / "bin" / machine / "eld-enc"),
        "build": json.loads((_ROOT / "testbuild.json").read_text()),
    }


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Identify the test build without camera credentials, addresses or media."""
    provider = entry.runtime_data
    data = await hass.async_add_executor_job(_binaries)
    data["private_api"] = provider._private_api
    data["supports_homekit"] = provider.async_is_supported("homekit://")
    data["server_version"] = str(await provider._rest_client.validate_server_version())
    return data
