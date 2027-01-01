# Lets the installed app update itself from a local server, by pressing its own button.
param([string]$App, [string]$Setup)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes

function Wait-For($what, [scriptblock]$condition) {
  foreach ($attempt in 1..90) {
    $result = & $condition
    if ($result) { return $result }
    Start-Sleep 1
  }
  throw "Timed out: $what"
}

function Get-Window {
  Get-Process ytdownloader -ErrorAction SilentlyContinue | Where-Object MainWindowTitle -eq "grab-yt"
}

$file = Split-Path $Setup -Leaf
$site = Join-Path $env:RUNNER_TEMP "releases"
New-Item -ItemType Directory -Force "$site\latest\download", "$site\download\v99.0.0" | Out-Null
Copy-Item $Setup "$site\download\v99.0.0\$file"
$digest = (Get-FileHash $Setup).Hash.ToLower()
@{ version = "99.0.0"; files = @{ $file = $digest } } | ConvertTo-Json |
  Set-Content "$site\latest\download\latest.json"
$arguments = "-m http.server 8765 --bind 127.0.0.1 --directory `"$site`""
$server = Start-Process python $arguments -PassThru -WindowStyle Hidden
try {
  $env:GRAB_YT_RELEASES = "http://127.0.0.1:8765"
  Set-Content "$App\_internal\old.txt" "old"
  $old = Start-Process "$App\ytdownloader.exe" -PassThru
  $button = Wait-For "the update button" {
    $window = Get-Window
    if (-not $window) { return }
    $element = [Windows.Automation.AutomationElement]
    $name = [Windows.Automation.PropertyCondition]::new($element::NameProperty, "Update to 99.0.0")
    $scope = [Windows.Automation.TreeScope]::Descendants
    $element::FromHandle($window.MainWindowHandle).FindFirst($scope, $name)
  }
  $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
  Wait-For "the app to close" { $old.HasExited } | Out-Null
  $new = Wait-For "the new version to open" { Get-Window }
  if ($new.Id -eq $old.Id) { throw "The app did not restart" }
  if (Test-Path "$App\_internal\old.txt") { throw "The files were not replaced" }
  Wait-For "the installer to end" {
    -not (Get-Process | Where-Object ProcessName -like "grab-yt-windows-x64-setup*")
  } | Out-Null
  Stop-Process $new
  $new.WaitForExit()
  Write-Output "The app updated itself"
} finally {
  Remove-Item Env:GRAB_YT_RELEASES
  Stop-Process $server
}
