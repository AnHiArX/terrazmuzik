# Setup window for Windows. It installs TerrazMuzik on a Linux server.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = $null
$arguments = @(".\setup-wizard.py", "--prompt")
foreach ($name in @("py", "python", "python3")) {
  if (Get-Command $name -ErrorAction SilentlyContinue) {
    $python = $name
    break
  }
}
if (-not $python) {
  Write-Host "Install Python 3 from python.org, then run this again."
  exit 1
}
if ($python -eq "py") {
  $arguments = @("-3") + $arguments
}
& $python @arguments
exit $LASTEXITCODE
