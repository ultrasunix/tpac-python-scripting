param([string]$Sdk = 'C:\Program Files\AOS\OEMPA 1.3.0.2')
$ErrorActionPreference = 'Stop'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$driver = Join-Path $Sdk 'csDriverOEMPA.dll'
if (!(Test-Path $csc)) { throw '64-bit .NET Framework C# compiler not found' }
if (!(Test-Path $driver)) { throw 'AOS managed driver not found' }
$out = Join-Path $PSScriptRoot 'TpacFifoBridge.dll'
$src = Join-Path $PSScriptRoot 'TpacFifoBridge.cs'
& $csc /nologo /target:library /platform:x64 /unsafe "/reference:$driver" "/out:$out" $src
if ($LASTEXITCODE -ne 0) { throw "C# compilation failed: $LASTEXITCODE" }
Write-Host "Built $out"
