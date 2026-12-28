# Publishing Reflow SJ9

Use stable MAJOR.MINOR.PATCH versions independently for each component. Increment the major for breaking changes, minor for compatible features and patch for fixes. Never move a published tag. Push the tested main commit first.

## Home Assistant

Update custom_components/reflow_sj9/manifest.json and add releases/hacs-X.Y.Z.md. Push a numeric Git tag such as 1.1.0 on the release commit. The Home Assistant workflow checks the version, runs the Core smoke test and creates a GitHub Release from the notes. HACS reads custom_components/reflow_sj9 directly from this release.

## Radio compatibility

Pushes that affect the sampler, tests or gateway and all pull requests run offline fixtures. These cover MP3, AAC, AAC+, chunked delivery, ICY metadata, unsafe redirects and sanitized reporting.

With permission, choose [Radio compatibility](https://github.com/jaku00/Reflow-SJ9/actions/workflows/radio-compatibility.yml) → **Run workflow** on main. Enter a numeric seed. The manual run adds a live sample to the job summary. It reads [GitHub radio playlists](https://github.com/AlonDrilich/radio-playlists) for Finland, Estonia, Sweden and Germany. The sample contains up to 20 distinct hosts in total. The same seed reproduces the selection only while playlist contents stay the same. Station availability can vary by location and time.

- A pass means synthetic data survived the relay parser with the station's HEAD headers. It does not confirm audible playback.
- Review each country's counts. Timeouts, refused HEAD requests, invalid headers, TLS errors, blocked redirects and HTTP 451 restrictions are separate from parser failures. A 451 may reflect regional restrictions. Do not infer the cause of an ordinary 403.
- Exit 1 indicates a parser error or byte mismatch. Exit 2 indicates missing country coverage, a failed playlist or no passing checks. Exit 0 can include individual unavailable stations. Check the report before release.

## Docker

Before pushing radio relay changes to main, run the offline suite and, with permission for public metadata requests, run `python -S -m tools.sample_radio` from the repository root. This samples up to five distinct public hosts per country from the GitHub country lists. Use `--seed 164` for repeatable selection on unchanged lists. The probe sends HEAD only to stations and tests successful response headers against synthetic bytes. Investigate parser errors before tagging. HEAD rejections, timeouts and regional restrictions do not establish playback compatibility. Never disable TLS or destination checks to improve the pass count.

Pull requests that touch the images run [Image security](https://github.com/jaku00/Reflow-SJ9/actions/workflows/image-security.yml). It builds and tests both images, scans them beside the published baseline and never publishes. Run it manually before a release for current counts. If the build reports an unavailable Alpine package, refresh the base digest in Dockerfile and update or drop the package pins. Update BASELINE in the workflow after each release.

Update musicflow/__init__.py, README.md, docker-compose.yml and compose.gateway.yml (keep the two live templates identical). Push a tag such as gateway-v1.5.0. The image workflow tests and publishes ghcr.io/jaku00/reflow-sj9:1.5.0 and :check-1.5.0 and checks anonymous pulls. Main builds keep the rolling gateway and check aliases. Do not create GitHub Releases for Docker tags because HACS lists GitHub Releases for the integration.
