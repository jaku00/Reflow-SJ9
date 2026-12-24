# Reflow SJ9 isolated Docker check

Use this disposable project only for validation. It requires Container Manager with Compose support for service_healthy and shared service networking. The build may download python:3.12-slim-bookworm. The base tag is mutable and the image has not been scanned.

1. Extract the entire archive into a new empty folder such as /volume1/docker/reflow-sj9-check. Check that Dockerfile, docker-compose.yml, musicflow and check are directly inside the folder. Keep .dockerignore too.
2. In Container Manager open Project, choose Create and name it reflow-sj9-check. Select the extracted folder and use the included docker-compose.yml. Leave Web Station disabled. Build and start the project. No ports, NAS shares or elevated privileges are needed.
3. Wait for gateway to become healthy. The check container runs the Python suite, starts a loopback mock speaker and tests the gateway HTTP service. Look in the check container log for a final PASS line and exit code 0. The check container stops intentionally. The gateway stays up and may report the mock offline after the test.
4. Save the check log and gateway health result. Stop only this test project. If the build or check fails, keep the first error and relevant logs, removing any private data. Do not switch to host networking or privileged mode.

The gateway has no external runtime network. The check container shares its loopback. There is no browser address for this test. Passing verifies simulated command delivery only. It does not verify physical playback, the live LAN configuration or Music Assistant coexistence.
