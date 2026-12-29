# go2rtc with HomeKit cameras (test build)

Home Assistant's go2rtc integration with support for HomeKit camera streams, for use with [ha-homekit-controller-stream](https://github.com/alexdonzel/ha-homekit-controller-stream).

## Status

A **test build**, not part of Home Assistant and not supported by the Home
Assistant project. It exists so the proposed changes can be used and tested on
real devices before they are released. Once they are in a Home Assistant
release, uninstall this and use the built-in integration again.

## What it changes

- Tracks [Core #194068](https://github.com/home-assistant/core/pull/194068) for HomeKit live view, stream locking, removal retries and pairing key handling. HomeKit requires the managed server with the debug UI off.
- Provides temporary camera API and Python client adapters in `extras/_testbuild.py`. See `extras/testbuild.json` for the exact references and which features are emulated. Camera playback is WebRTC only.
- Builds the go2rtc revision in `go2rtc.ref` with the IPv6 patch in `tools/ipv6.patch`. Native audio negotiation runs before optional transcoding.
- For AAC-ELD-only doorbells install [ha-fdk-aac-eld](https://github.com/alexdonzel/ha-fdk-aac-eld) with NUT output (3.0.0.3 or later) and enable two-way audio in Labs. Only the installed encoder path is added alongside ffmpeg. An absent or older encoder leaves native negotiation available. The managed build does not replace FFmpeg.

## Install

It replaces the built-in `go2rtc` integration, so install it only if you
want the change above.

1. Settings > Marketplace > ⋮ > Custom repositories, add
   `https://github.com/alexdonzel/ha-go2rtc-homekit` as an integration.
2. Install it, then restart Home Assistant.

Home Assistant logs a warning at startup that a custom `go2rtc` integration
is in use; that is expected.

Use it together with [ha-homekit-controller-stream](https://github.com/alexdonzel/ha-homekit-controller-stream).

## Updates

A GitHub Action rebuilds this integration from each new Home Assistant release
within six hours of it, and publishes it as a new version. **After updating
Home Assistant, install the matching update here too**, or this copy keeps
running the previous release's integration code. If the build fails, the
changes no longer apply to the new release: uninstall this until it is fixed.

## Remove

Uninstall it in the Marketplace (or delete `custom_components/go2rtc`) and
restart Home Assistant. Nothing else is changed.

## How it is built

`tools/build.py` takes `homeassistant/components/go2rtc` from the release,
applies `patches/*.patch`, copies `extras/`, generates its translations and sets the
manifest's version, documentation and issue tracker. `custom_components/` is
generated: change the patches, not the output.

## Licence

Apache License 2.0, as Home Assistant. This repository contains Home Assistant
code, modified as described above.

## Security

A `homekit://` stream source contains Home Assistant's HomeKit pairing key for
the accessory, which lets whoever holds it control the accessory from your
network. It is only passed to Home Assistant's local go2rtc and is redacted from
go2rtc's log output, but treat Home Assistant logs as sensitive if you share
them. Re-pairing an accessory replaces its key.
