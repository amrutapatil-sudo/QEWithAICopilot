param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectRoot,
    [Parameter(Mandatory = $true)]
    [string]$ArtifactPath,
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"

if ($Port -lt 1 -or $Port -gt 65535) {
    throw "Port must be between 1 and 65535."
}

$confirmation = Read-Host "Deploy the bookstore locally on 127.0.0.1:$Port? Type YES to continue"
if ($confirmation -cne "YES") {
    Write-Output "Deployment cancelled."
    exit 2
}

$resolvedRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$resolvedArtifact = (Resolve-Path -LiteralPath (Join-Path $resolvedRoot $ArtifactPath)).Path
$runRoot = [IO.Path]::GetFullPath((Join-Path $resolvedRoot "app\sdlc_ai\reports\runs"))
$runRootPrefix = $runRoot.TrimEnd('\') + '\'
if (-not $resolvedArtifact.StartsWith($runRootPrefix, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Artifact must be inside this project's run artifacts."
}
$deploymentPath = Join-Path $PSScriptRoot "local_deployment"
if (Test-Path -LiteralPath $deploymentPath) {
    throw "The per-run deployment folder already exists."
}
$zip = [IO.Compression.ZipFile]::OpenRead($resolvedArtifact)
try {
    foreach ($entry in $zip.Entries) {
        if ($entry.FullName -match '(^[\\/]|(^|[\\/])\.\.([\\/]|$)|:)') {
            throw "Build archive contains an unsafe path."
        }
    }
}
finally {
    $zip.Dispose()
}
Expand-Archive -LiteralPath $resolvedArtifact -DestinationPath $deploymentPath
$bookstorePath = Join-Path $deploymentPath "app\Book_Store"
$process = Start-Process -FilePath "python" `
    -ArgumentList @("-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "$Port") `
    -WorkingDirectory $bookstorePath -PassThru -WindowStyle Hidden
$healthUrl = "http://127.0.0.1:$Port/"
$ready = $false

for ($attempt = 0; $attempt -lt 40; $attempt++) {
    if ($process.HasExited) {
        throw "The local service exited before passing its health check."
    }
    try {
        $response = Invoke-WebRequest -Uri $healthUrl -TimeoutSec 1 -UseBasicParsing
        if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 300) {
            $ready = $true
            break
        }
    }
    catch {
        Start-Sleep -Milliseconds 250
    }
}

if (-not $ready) {
    Stop-Process -Id $process.Id
    throw "Local deployment health check timed out; the process was stopped."
}

Write-Output "Local service ready at $healthUrl (PID $($process.Id))."
