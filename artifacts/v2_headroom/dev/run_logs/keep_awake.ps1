# Keeps the system awake (no idle sleep) while the batch driver process is alive. Does not touch protocol code.
param([int]$WatchPid)
Add-Type -Namespace W -Name P -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
while (Get-Process -Id $WatchPid -ErrorAction SilentlyContinue) { [W.P]::SetThreadExecutionState(0x80000001) | Out-Null; Start-Sleep -Seconds 30 }
[W.P]::SetThreadExecutionState(0x80000000) | Out-Null
