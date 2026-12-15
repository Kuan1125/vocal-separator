# Creates the shortcuts to the native app (native_app.py): Desktop, Start Menu, app folder. Safe to run again.
# ASCII-only on purpose (Windows PowerShell 5.1 reads BOM-less files as ANSI).
$root = Split-Path -Parent $PSScriptRoot
$name = -join ([char[]](0x4EBA, 0x8072, 0x4F34, 0x594F, 0x5206, 0x96E2))
$ws = New-Object -ComObject WScript.Shell
$targets = @(
  (Join-Path ([Environment]::GetFolderPath('Desktop')) "$name.lnk"),
  (Join-Path ([Environment]::GetFolderPath('Programs')) "$name.lnk"),
  (Join-Path $root "$name.lnk")
)
foreach ($t in $targets) {
  $s = $ws.CreateShortcut($t)
  $s.TargetPath = Join-Path $root 'venv\Scripts\pythonw.exe'
  $s.Arguments = '"' + (Join-Path $root 'native_app.py') + '"'
  $s.WorkingDirectory = $root
  $s.IconLocation = (Join-Path $root 'app.ico') + ',0'
  $s.Description = 'Vocal / Instrumental Separator'
  $s.Save()
  Write-Host ("OK  " + $t + "  exists=" + (Test-Path $t))
}
