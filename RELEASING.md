# Publishing Reflow SJ9

Use stable MAJOR.MINOR.PATCH versions independently for each component. Increment the major for breaking changes, minor for compatible features and patch for fixes. Never move a published tag. Push the tested main commit first.

## Home Assistant

Update custom_components/reflow_sj9/manifest.json and add releases/hacs-X.Y.Z.md. Push a numeric Git tag such as 1.1.0 on the release commit. The Home Assistant workflow checks the version, runs the Core smoke test and creates a GitHub Release from the notes. HACS reads custom_components/reflow_sj9 directly from this release.

## Docker

Before pushing radio relay changes to main, run the offline suite and, with permission for public metadata requests, run `python -S -m tools.sample_radio` from the repository root. This samples up to five distinct public hosts per country from the GitHub country lists. Use `--seed 164` for repeatable selection on unchanged lists. The probe sends HEAD only to stations and tests successful response headers against synthetic bytes. Investigate parser errors before tagging. HEAD rejections, timeouts and regional restrictions do not establish playback compatibility. Never disable TLS or destination checks to improve the pass count.

Update musicflow/__init__.py, README.md, docker-compose.yml and compose.gateway.yml (keep the two live templates identical). Push a tag such as gateway-v1.5.0. The image workflow tests and publishes ghcr.io/jaku00/reflow-sj9:1.5.0 and :check-1.5.0 and checks anonymous pulls. Main builds keep the rolling gateway and check aliases. Do not create GitHub Releases for Docker tags because HACS lists GitHub Releases for the integration.
