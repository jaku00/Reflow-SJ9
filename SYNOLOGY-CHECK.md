# Synology check with prebuilt images

1. In Container Manager select **Project → Create**. Name the project **reflow-sj9-check** and choose a new empty folder.
2. Select **Create docker-compose.yml** and paste the full [raw Compose file](https://raw.githubusercontent.com/jaku00/Reflow-SJ9/main/compose.pull.yml). Leave Web Station disabled. Start the project.
3. Wait for **gateway** to become healthy. In the **check** container log, look for a final **PASS** line and exit code 0. The check container exits intentionally. Stop this test project after recording the result.

The NAS needs internet access to pull both images from ghcr.io. Neither service publishes a port. The mock speaker and gateway share an isolated loopback network. There is no browser address or audible playback for this check.

The gateway and check tags track the latest published build. For a repeatable pair use gateway-<commit> and check-<commit> with the same full Git commit SHA. Review the [build runs](https://github.com/jaku00/Reflow-SJ9/actions/workflows/images.yml) for results. Each run lists its vulnerability scan results. Physical SJ9 testing remains outstanding.

## Optional local build from the test ZIP


Use this disposable project only for validation. It requires Container Manager with Compose support for service_healthy and shared service networking. The build uses a digest-pinned Python 3.12 Alpine image. GitHub Actions scans both images before publishing.

1. Extract the entire archive into a new empty folder such as /volume1/docker/reflow-sj9-check. Check that Dockerfile, docker-compose.yml, musicflow and check are directly inside the folder. Keep .dockerignore too.
2. In Container Manager open Project, choose Create and name it reflow-sj9-check. Select the extracted folder and use the included docker-compose.yml. Leave Web Station disabled. Build and start the project. No ports, NAS shares or elevated privileges are needed.
3. Wait for gateway to become healthy. The check container runs the Python suite, starts a loopback mock speaker and tests the gateway HTTP service. Look in the check container log for a final PASS line and exit code 0. The check container stops intentionally. The gateway stays up and may report the mock offline after the test.
4. Save the check log and gateway health result. Stop only this test project. If the build or check fails, keep the first error and relevant logs, removing any private data. Do not switch to host networking or privileged mode.

The gateway has no external runtime network. The check container shares its loopback. There is no browser address for this test. Passing verifies simulated command delivery only. It does not verify physical playback, the live LAN configuration or Music Assistant coexistence.

