param(
    [ValidateSet('cloud', 'dc')]
    [string]$EnvironmentName,
    [ValidateSet('01', '02')]
    [string]$Node,
    [ValidateSet(
        'logical',
        'cpu-workload',
        'cpu-container',
        'memory-workload',
        'memory-container',
        'log-error',
        'http-5xx',
        'http-latency',
        'disk-write',
        'network-in',
        'log-fatal',
        'log-anomaly',
        'disk',
        'container-down'
    )]
    [string]$FailureMode,
    [ValidateRange(0, 300)]
    [int]$DurationSeconds = 0
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$composeBase = @(
    '-p', 'infrawatch',
    '--project-directory', $repoRoot,
    '--env-file', (Join-Path $repoRoot '.env'),
    '-f', (Join-Path $repoRoot 'docker-compose.yml'),
    '-f', (Join-Path $repoRoot 'docker-compose.simulation.yml')
)

function Invoke-Compose {
    param([string[]]$Arguments)

    $allArguments = $composeBase + $Arguments
    & docker compose @allArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose command failed (exit code $LASTEXITCODE)."
    }
}

function Test-ContainerReady {
    param(
        [string]$ContainerName,
        [string]$Url,
        [switch]$UsePython
    )

    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if ($UsePython) {
            & docker exec $ContainerName python -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=3).close()" $Url *> $null
        } else {
            & docker exec $ContainerName wget -qO- $Url *> $null
        }
        if ($LASTEXITCODE -eq 0) {
            return
        }
        Start-Sleep -Seconds 2
    }
    throw "$ContainerName did not become ready."
}

function Read-Selection {
    param(
        [string]$Prompt,
        [string[]]$Allowed,
        [string]$Default
    )

    while ($true) {
        $answer = Read-Host "$Prompt ($($Allowed -join '/') ; default $Default)"
        if ([string]::IsNullOrWhiteSpace($answer)) {
            $answer = $Default
        }
        $answer = $answer.Trim().ToLowerInvariant()
        if ($Allowed -contains $answer) {
            return $answer
        }
        Write-Host "Chon mot gia tri: $($Allowed -join ', ')"
    }
}

function Start-ResourceFault {
    param(
        [string]$ContainerName,
        [string]$Mode,
        [int]$Duration
    )

    $cpuCode = @'
import os, sys, time
with open("/tmp/infrawatch-chaos.pid", "w") as pid_file:
    pid_file.write(str(os.getpid()))
deadline = time.monotonic() + int(sys.argv[1])
while time.monotonic() < deadline:
    sum(value * value for value in range(1000))
'@
    $diskCode = @'
import os, sys, time
with open("/tmp/infrawatch-chaos.pid", "w") as pid_file:
    pid_file.write(str(os.getpid()))
with open("/var/tmp/infrawatch-chaos-disk-pressure.bin", "wb") as disk_file:
    chunk = b"0" * (1024 * 1024)
    for _ in range(64):
        disk_file.write(chunk)
    disk_file.flush()
    os.fsync(disk_file.fileno())
time.sleep(int(sys.argv[1]))
'@
    $memoryCode = @'
import os, sys, time
with open("/tmp/infrawatch-chaos.pid", "w") as pid_file:
    pid_file.write(str(os.getpid()))
memory = bytearray(205 * 1024 * 1024)
for offset in range(0, len(memory), 4096):
    memory[offset] = 1
time.sleep(int(sys.argv[1]))
'@

    $pythonCode = switch ($Mode) {
        'cpu-container' { $cpuCode; break }
        'memory-container' { $memoryCode; break }
        default { $diskCode }
    }
    & docker exec -d $ContainerName python -c $pythonCode $Duration
    if ($LASTEXITCODE -ne 0) {
        throw "Could not start the bounded $Mode fault in $ContainerName."
    }

    for ($attempt = 0; $attempt -lt 15; $attempt++) {
        & docker exec $ContainerName python -c "from pathlib import Path; raise SystemExit(0 if Path('/tmp/infrawatch-chaos.pid').exists() else 1)" *> $null
        if ($LASTEXITCODE -eq 0) {
            return
        }
        Start-Sleep -Seconds 1
    }
    throw "The bounded $Mode fault did not start in $ContainerName."
}

function Stop-ResourceFault {
    param([string]$ContainerName)

    $cleanupCode = @'
import os, signal
from pathlib import Path
pid_file = Path("/tmp/infrawatch-chaos.pid")
if pid_file.exists():
    pid = int(pid_file.read_text())
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    pid_file.unlink(missing_ok=True)
Path("/var/tmp/infrawatch-chaos-disk-pressure.bin").unlink(missing_ok=True)
'@
    & docker exec $ContainerName python -c $cleanupCode
    if ($LASTEXITCODE -ne 0) {
        throw "Could not clean up the injected resource fault in $ContainerName."
    }
}

function Start-WorkloadFault {
    param(
        [string]$ContainerName,
        [string]$Mode,
        [int]$Duration
    )

    $controlCode = @'
import json, sys, urllib.request
payload = json.dumps({"mode": sys.argv[1], "duration_seconds": int(sys.argv[2])}).encode()
request = urllib.request.Request(
    "http://127.0.0.1:8001/control/fault",
    data=payload,
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(request, timeout=5) as response:
    print(response.read().decode())
'@
    & docker exec $ContainerName python -c $controlCode $Mode $Duration
    if ($LASTEXITCODE -ne 0) {
        throw "Could not start bounded workload overlay '$Mode' in $ContainerName."
    }
}

function Stop-WorkloadFault {
    param([string]$ContainerName)

    $controlCode = @'
import urllib.request
request = urllib.request.Request(
    "http://127.0.0.1:8001/control/fault/stop",
    data=b"",
    method="POST",
)
with urllib.request.urlopen(request, timeout=5) as response:
    print(response.read().decode())
'@
    & docker exec $ContainerName python -c $controlCode
    if ($LASTEXITCODE -ne 0) {
        throw "Could not clear workload overlay in $ContainerName; it will auto-expire."
    }
}

function Wait-ForExpectedAlert {
    param(
        [string]$AlertName,
        [string]$NodeId,
        [DateTime]$FaultStartedAt,
        [int]$Duration
    )

    $deadline = $FaultStartedAt.AddSeconds($Duration)
    while ([DateTime]::UtcNow -lt $deadline) {
        $response = Invoke-RestMethod -Uri 'http://localhost:9090/api/v1/alerts' -TimeoutSec 5
        $alert = @($response.data.alerts) | Where-Object {
            $_.state -eq 'firing' -and
            $_.labels.alertname -eq $AlertName -and
            $_.labels.node_id -eq $NodeId
        } | Select-Object -First 1

        if ($alert) {
            return [DateTime]::UtcNow
        }
        Start-Sleep -Seconds 3
    }
    return $null
}

function Write-RunbookRecord {
    param(
        [DateTime]$FaultStartedAt,
        [DateTime]$FaultStoppedAt,
        [Nullable[DateTime]]$AlertDetectedAt,
        [string]$AlertName,
        [string]$NodeId,
        [string]$Mode
    )

    $record = [pscustomobject]@{
        t0_utc = $FaultStartedAt.ToString('yyyy-MM-ddTHH:mm:ssZ')
        alert_detected_utc = if ($AlertDetectedAt.HasValue) { $AlertDetectedAt.Value.ToString('yyyy-MM-ddTHH:mm:ssZ') } else { '' }
        detection_seconds = if ($AlertDetectedAt.HasValue) { [Math]::Round(($AlertDetectedAt.Value - $FaultStartedAt).TotalSeconds, 2) } else { '' }
        t_stop_utc = $FaultStoppedAt.ToString('yyyy-MM-ddTHH:mm:ssZ')
        environment = $EnvironmentName
        node_id = $NodeId
        fault_mode = $Mode
        expected_alert = $AlertName
        alert_result = if ($AlertDetectedAt.HasValue) { 'detected_by_prometheus' } else { 'not_detected' }
        telegram_delivery = 'not_verified_by_script'
    }
    $record | Export-Csv -Path $runLogPath -NoTypeInformation -Append:(Test-Path $runLogPath) -Encoding utf8
}

if (-not $EnvironmentName) {
    $EnvironmentName = Read-Selection -Prompt 'Moi truong (cloud/dc)' -Allowed @('cloud', 'dc') -Default 'cloud'
}
if (-not $Node) {
    $Node = Read-Selection -Prompt 'Node (01/02)' -Allowed @('01', '02') -Default '02'
}
if (-not $FailureMode) {
    $FailureMode = Read-Selection -Prompt 'Chon mode workload/container/availability' -Allowed @(
        'logical',
        'cpu-workload',
        'cpu-container',
        'memory-workload',
        'memory-container',
        'log-error',
        'http-5xx',
        'http-latency',
        'disk-write',
        'network-in',
        'log-fatal',
        'log-anomaly',
        'disk',
        'container-down'
    ) -Default 'container-down'
}
if ($DurationSeconds -eq 0) {
    $defaultDuration = if ($FailureMode -eq 'cpu-container') { 210 } else { 90 }
    $durationInput = Read-Host "Thoi gian loi, giay (60-300; mac dinh $defaultDuration)"
    if (-not [string]::IsNullOrWhiteSpace($durationInput)) {
        $parsedDuration = 0
        if (-not [int]::TryParse($durationInput, [ref]$parsedDuration) -or $parsedDuration -lt 60 -or $parsedDuration -gt 300) {
            throw 'DurationSeconds must be an integer from 60 through 300.'
        }
        $DurationSeconds = $parsedDuration
    } else {
        $DurationSeconds = $defaultDuration
    }
}
if ($DurationSeconds -lt 60) {
    throw 'DurationSeconds must be an integer from 60 through 300.'
}
$workloadModes = @(
    'cpu-workload', 'memory-workload', 'log-error', 'http-5xx',
    'http-latency', 'disk-write', 'network-in', 'log-fatal', 'log-anomaly'
)
if ($FailureMode -in $workloadModes -and $Node -ne '02') {
    throw 'Workload overlays are restricted to baseline node 02. Select node 02.'
}
if ($EnvironmentName -eq 'cloud' -and $FailureMode -in @('log-fatal', 'log-anomaly')) {
    throw 'log-fatal and log-anomaly modes are available only for the DC BGL dataset.'
}
if ($EnvironmentName -eq 'dc' -and $FailureMode -in @('http-5xx', 'http-latency', 'disk-write', 'network-in')) {
    throw 'HTTP and NAB workload modes are available only for the Cloud dataset.'
}
$controlMode = switch ($FailureMode) {
    'cpu-workload' { 'cpu'; break }
    'memory-workload' { 'memory'; break }
    'log-error' { 'log_error'; break }
    'http-5xx' { 'http_5xx'; break }
    'http-latency' { 'http_latency'; break }
    'disk-write' { 'disk_write'; break }
    'network-in' { 'network_in'; break }
    'log-fatal' { 'log_fatal'; break }
    'log-anomaly' { 'log_anomaly'; break }
}

$service = if ($EnvironmentName -eq 'cloud') { "cloud-instance-$Node" } else { "dc-node-$Node" }
$container = "infrawatch-$service"
$scenarioVariable = if ($EnvironmentName -eq 'cloud') { "CLOUD_INSTANCE_${Node}_SCENARIO" } else { "DC_NODE_${Node}_SCENARIO" }
$faultVariable = if ($EnvironmentName -eq 'cloud') { 'CLOUD_UNAVAILABLE_ZONE' } else { 'DC_UNAVAILABLE_RACK' }
$faultLocation = if ($EnvironmentName -eq 'cloud') { "lab-zone-$Node" } else { "lab-rack-$Node" }
$expectedAlert = switch ($FailureMode) {
    'container-down' { if ($EnvironmentName -eq 'cloud') { 'CloudSimulationServiceDown' } else { 'DCSimulationServiceDown' }; break }
    'cpu-container' { if ($EnvironmentName -eq 'cloud') { 'CloudSimulationContainerHighCpu' } else { 'DCSimulationContainerHighCpu' }; break }
    'cpu-workload' { 'SimulationWorkloadCpuHigh'; break }
    'memory-workload' { 'SimulationWorkloadMemoryHigh'; break }
    'memory-container' { if ($EnvironmentName -eq 'cloud') { 'CloudSimulationContainerHighMemory' } else { 'DCSimulationContainerHighMemory' }; break }
    'log-error' { 'SimulationWorkloadLogErrorsHigh'; break }
    'http-5xx' { 'CloudWorkloadHttpErrorsHigh'; break }
    'http-latency' { 'CloudWorkloadHttpLatencyHigh'; break }
    'disk-write' { 'CloudWorkloadDiskWriteHigh'; break }
    'network-in' { 'CloudWorkloadNetworkInHigh'; break }
    'log-fatal' { 'DCWorkloadFatalEventsHigh'; break }
    'log-anomaly' { 'DCWorkloadAnomaliesHigh'; break }
    'disk' { if ($EnvironmentName -eq 'cloud') { 'CloudSimulationDiskPressure' } else { 'DCSimulationDiskPressure' }; break }
    default { if ($EnvironmentName -eq 'cloud') { 'CloudZoneUnavailable' } else { 'DCRackUnavailable' } }
}
$runLogPath = Join-Path $env:TEMP 'infrawatch-cloud-dc-chaos.csv'

if (-not (Test-Path (Join-Path $repoRoot '.env'))) {
    throw 'Missing repository .env file. Docker Compose needs it for local configuration; this script never reads or prints its contents.'
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Docker CLI was not found.'
}

& docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw 'Docker daemon is not available.'
}
& docker compose @composeBase config --quiet
if ($LASTEXITCODE -ne 0) {
    throw 'Compose configuration is invalid. Check configuration without sharing .env values.'
}

Write-Host ''
Write-Host 'InfraWatch Cloud/DC controlled fault exercise'
Write-Host "Target: $EnvironmentName / $service"
Write-Host "Mode: $FailureMode; duration: $DurationSeconds seconds"
Write-Host 'Prometheus and Alertmanager will be recreated first to load the updated alert rules and Telegram route.'
if ($FailureMode -eq 'container-down') {
    Write-Host 'This stops the selected Docker container. The script starts it again after the test.'
} else {
    switch ($FailureMode) {
        'logical' { Write-Host 'Marks the selected Cloud zone/DC rack unavailable; exporter health stays up.' }
        { $_ -in $workloadModes } { Write-Host 'Applies a bounded workload-only overlay; the exporter automatically expires it and the script clears it during cleanup.' }
        'cpu-container' { Write-Host 'Runs one bounded CPU load process inside the selected container; capped by its CPU limit.' }
        'memory-container' { Write-Host 'Allocates at most 205 MiB in a bounded process, below the 256 MiB container limit.' }
        'disk' { Write-Host 'Writes a 64 MiB test file inside the selected container and deletes it during cleanup.' }
    }
}
$confirmation = Read-Host 'Continue only on the isolated VMware lab? (y/N)'
if ($confirmation -notmatch '^(y|yes)$') {
    Write-Host 'Cancelled; no containers were changed.'
    exit 0
}

$faultStarted = $false
$faultStartedAt = $null
$alertDetectedAt = $null
$originalScenario = [Environment]::GetEnvironmentVariable($scenarioVariable, 'Process')
$originalFaultSelector = [Environment]::GetEnvironmentVariable($faultVariable, 'Process')
try {
    Invoke-Compose -Arguments @('up', '-d', '--no-deps', '--force-recreate', 'prometheus', 'alertmanager')
    Test-ContainerReady -ContainerName 'infrawatch-prometheus' -Url 'http://127.0.0.1:9090/-/ready'
    Test-ContainerReady -ContainerName 'infrawatch-alertmanager' -Url 'http://127.0.0.1:9093/-/ready'

    & docker inspect --format '{{.State.Running}}' $container *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Target container $container does not exist. Start the simulation stack first."
    }
    $isRunning = (& docker inspect --format '{{.State.Running}}' $container).Trim()
    if ($isRunning -ne 'true') {
        throw "Target container $container is not running. Start the simulation stack first."
    }

    switch ($FailureMode) {
        'container-down' {
            & docker stop $container
            if ($LASTEXITCODE -ne 0) {
                throw "Could not stop $container."
            }
        }
        'logical' {
            [Environment]::SetEnvironmentVariable($scenarioVariable, 'healthy', 'Process')
            [Environment]::SetEnvironmentVariable($faultVariable, $faultLocation, 'Process')
            $faultStarted = $true
            Invoke-Compose -Arguments @('up', '-d', '--no-deps', '--build', '--force-recreate', $service)
            Test-ContainerReady -ContainerName $container -Url 'http://127.0.0.1:8001/health' -UsePython
        }
        { $_ -in 'cpu-container', 'memory-container', 'disk' } {
            $faultStarted = $true
            Start-ResourceFault -ContainerName $container -Mode $FailureMode -Duration $DurationSeconds
        }
        { $_ -in $workloadModes } {
            $faultStarted = $true
            Start-WorkloadFault -ContainerName $container -Mode $controlMode -Duration $DurationSeconds
        }
    }
    $faultStarted = $true

    $faultStartedAt = [DateTime]::UtcNow
    Write-Host "Fault started at $($faultStartedAt.ToString('yyyy-MM-ddTHH:mm:ssZ')); expected alert: $expectedAlert"
    $alertDetectedAt = Wait-ForExpectedAlert -AlertName $expectedAlert -NodeId $service -FaultStartedAt $faultStartedAt -Duration $DurationSeconds
    $remainingSeconds = ($faultStartedAt.AddSeconds($DurationSeconds) - [DateTime]::UtcNow).TotalSeconds
    if ($remainingSeconds -gt 0) {
        Start-Sleep -Seconds ([Math]::Ceiling($remainingSeconds))
    }
}
finally {
    if ($faultStarted) {
        Write-Host 'Restoring the selected simulation service...'
        try {
            if ($FailureMode -eq 'container-down') {
                & docker start $container
                if ($LASTEXITCODE -ne 0) {
                    throw "CRITICAL: Could not restart $container. Start it manually with: docker start $container"
                }
                Test-ContainerReady -ContainerName $container -Url 'http://127.0.0.1:8001/health' -UsePython
            } elseif ($FailureMode -eq 'logical') {
                try {
                    [Environment]::SetEnvironmentVariable($scenarioVariable, 'healthy', 'Process')
                    [Environment]::SetEnvironmentVariable($faultVariable, '', 'Process')
                    Invoke-Compose -Arguments @('up', '-d', '--no-deps', '--build', '--force-recreate', $service)
                    Test-ContainerReady -ContainerName $container -Url 'http://127.0.0.1:8001/health' -UsePython
                } finally {
                    [Environment]::SetEnvironmentVariable($scenarioVariable, $originalScenario, 'Process')
                    [Environment]::SetEnvironmentVariable($faultVariable, $originalFaultSelector, 'Process')
                }
            } elseif ($FailureMode -in $workloadModes) {
                Stop-WorkloadFault -ContainerName $container
            } else {
                Stop-ResourceFault -ContainerName $container
            }
            Write-Host 'Service restored. Prometheus will resolve the alert after the next successful evaluation.'
        } finally {
            if ($faultStartedAt) {
                Write-RunbookRecord -FaultStartedAt $faultStartedAt -FaultStoppedAt ([DateTime]::UtcNow) -AlertDetectedAt $alertDetectedAt -AlertName $expectedAlert -NodeId $service -Mode $FailureMode
            }
        }
    } elseif ($FailureMode -eq 'logical') {
        [Environment]::SetEnvironmentVariable($scenarioVariable, $originalScenario, 'Process')
        [Environment]::SetEnvironmentVariable($faultVariable, $originalFaultSelector, 'Process')
    }
}

Write-Host ''
Write-Host "Expected Prometheus alert: $expectedAlert"
Write-Host "Run evidence: $runLogPath"
Write-Host 'The CSV records Prometheus detection latency; it does not verify Telegram delivery.'
