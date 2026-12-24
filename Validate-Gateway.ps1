# Local Linux containers only. Never start the deployment Compose project.
$ErrorActionPreference = 'Stop'
function Invoke-GatewayDocker {
    & docker --context default @args
    if ($LASTEXITCODE -ne 0) { throw "Docker $($args[0]) failed ($LASTEXITCODE)" }
}

if ($env:DOCKER_HOST -or $env:DOCKER_CONTEXT) {
    throw 'Use a local default Docker context without environment overrides.'
}
$endpoint = Invoke-GatewayDocker context inspect default --format '{{.Endpoints.docker.Host}}'
if ($endpoint -notmatch '^(unix:///|npipe:////\./pipe/)') {
    throw "Expected a local Docker socket"
}
Push-Location $PSScriptRoot
try {
    Invoke-GatewayDocker compose -f docker-compose.yml config --quiet
    $image = 'reflow-local:smoke'
    Invoke-GatewayDocker build --platform linux/amd64 --tag $image .
    $imageId = Invoke-GatewayDocker image inspect --format '{{.Id}}' $image
    $user = Invoke-GatewayDocker image inspect --format '{{.Config.User}}' $imageId
    if ($user -ne '10001:10001') { throw 'Unexpected image user' }
    $options = @(
        'run', '--detach', '--network=none', '--read-only', '--cap-drop=ALL',
        '--security-opt=no-new-privileges:true', '--pids-limit=64', '--memory=128m',
        '--health-interval=2s', '--health-start-period=2s',
        '--env=MUSICFLOW_HOST=127.0.0.1', '--env=MUSICFLOW_PORT=8080',
        '--env=MUSICFLOW_SPEAKER=127.0.0.1', '--env=MUSICFLOW_CLIENT_NETWORK=127.0.0.0/8',
        "--mount=type=bind,src=$PSScriptRoot/tests,dst=/app/tests,readonly", $imageId
    )
    $container = Invoke-GatewayDocker @options
    try {
        for ($i = 0; $i -lt 30; $i++) {
            $health = Invoke-GatewayDocker inspect --format '{{.State.Health.Status}}' $container
            if ($health -eq 'healthy') { break }
            Start-Sleep -Seconds 1
        }
        if ($health -ne 'healthy') { throw "Gateway health status $health" }
        Invoke-GatewayDocker exec $container python -S -m tests.gateway_smoke
        Write-Output "Mock gateway checks passed for $imageId"
    } catch {
        Invoke-GatewayDocker logs $container
        throw
    } finally {
        Invoke-GatewayDocker rm --force $container | Out-Null
    }
} finally {
    Pop-Location
}
