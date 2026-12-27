# Publishing Reflow SJ9

Use stable MAJOR.MINOR.PATCH versions independently for each component. Increment the major for breaking changes, minor for compatible features and patch for fixes. Never move a published tag. Push the tested main commit first.

## Home Assistant

Update custom_components/reflow_sj9/manifest.json and add releases/hacs-X.Y.Z.md. Push a numeric Git tag such as 1.1.0 on the release commit. The Home Assistant workflow checks the version, runs the Core smoke test and creates a GitHub Release from the notes. HACS reads custom_components/reflow_sj9 directly from this release.

## Docker

Update musicflow/__init__.py, README.md and compose.gateway.yml. Push a tag such as gateway-v1.5.0. The image workflow tests and publishes ghcr.io/jaku00/reflow-sj9:1.5.0 and :check-1.5.0 and checks anonymous pulls. Main builds keep the rolling gateway and check aliases. Do not create GitHub Releases for Docker tags because HACS lists GitHub Releases for the integration.
