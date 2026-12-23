<#
.SYNOPSIS
  Verify the set of files that is about to be published as a GitHub Release. CI and your machine run this same script.

.DESCRIPTION
  ASCII-only on purpose: Windows PowerShell 5.1 reads a script without a BOM using the system ANSI code
  page, so any non-ASCII byte here can break parsing. The explanation lives in the windows-release skill.

  Expected files for version <Version>:
    <AppExe>-v<Version>-windows-x64.zip
    with -IncludeImage also:
    <AppExe>-v<Version>-linux-amd64-image.tar.gz
    <AppExe>-v<Version>-linux-amd64-image.tar.gz.sha256   (sha256sum format: "<hash>  <file name>")

  Expected files for -OcrVersion <N> (the separate OCR component release; no -Version, no -IncludeImage):
    pkb-ocr-v<N>-windows-x64.zip
    pkb-ocr-v<N>-windows-x64.zip.sha256   (same format)

  Checks, in this order: the directory exists; no expected file is missing; no unexpected file is present;
  no file is empty; with -IncludeImage or -OcrVersion the hash in the .sha256 file equals the real SHA-256
  of the tarball or zip.
  Every problem is listed before the script stops.

  Exit codes (the message always starts with a tag that names the failing check):
    0   ok
    2   [ASSET-USAGE]       bad arguments or the directory does not exist
    20  [ASSET-MISSING]     an expected file is missing
    21  [ASSET-UNEXPECTED]  a file that is not in the expected set is present
    22  [ASSET-HASH]        the .sha256 file does not match the tarball or zip
    23  [ASSET-EMPTY]       a file has zero bytes, or the .sha256 file is malformed
    30  [ASSET-ERROR]       unexpected error in this script

.PARAMETER Dir
  Directory that holds the downloaded assets.
.PARAMETER Version
  Release version without the leading v.
.PARAMETER IncludeImage
  The release also carries the container image tarball and its .sha256 file.
.PARAMETER OcrVersion
  Component version (positive integer) of an OCR component release.
#>
[CmdletBinding()]
param(
    [string]$Dir = "",
    [string]$Version = "",
    [switch]$IncludeImage,
    [string]$OcrVersion = ""
)

$ErrorActionPreference = "Stop"

# Rendered at generation time (ASCII by construction).
$AppExe = 'PersonalKB'

function New-AssetError([int]$Code, [string]$Message) {
    $ex = New-Object System.Exception($Message)
    $ex.Data["ExitCode"] = $Code
    return $ex
}

function Get-ExpectedNames([string]$ExeName, [string]$Ver, [bool]$WithImage) {
    $zip = "$ExeName-v$Ver-windows-x64.zip"
    $names = @($zip)
    if ($WithImage) {
        $image = "$ExeName-v$Ver-linux-amd64-image.tar.gz"
        $names += $image
        $names += "$image.sha256"
    }
    return $names
}

function Invoke-Verify {
    $ocr = $OcrVersion -ne ""
    if ($ocr) {
        if ($Dir -eq "" -or $Version -ne "" -or $IncludeImage) {
            throw (New-AssetError 2 "[ASSET-USAGE] -OcrVersion needs -Dir and excludes -Version and -IncludeImage")
        }
        if ($OcrVersion -notmatch '^[1-9][0-9]*\z') {
            throw (New-AssetError 2 "[ASSET-USAGE] -OcrVersion must be a positive integer: $OcrVersion")
        }
    } elseif ($Dir -eq "" -or $Version -eq "") {
        throw (New-AssetError 2 "[ASSET-USAGE] -Dir and -Version are required")
    }
    if (-not (Test-Path -LiteralPath $Dir -PathType Container)) {
        throw (New-AssetError 2 "[ASSET-USAGE] directory not found: $Dir")
    }
    $ver = $Version.Trim().TrimStart('v')
    $hashed = ""  # the file that has a .sha256 next to it
    $hashedKind = "image tarball"
    if ($ocr) {
        $hashed = "pkb-ocr-v$OcrVersion-windows-x64.zip"
        $hashedKind = "component zip"
        $expected = @($hashed, "$hashed.sha256")
    } else {
        $expected = @(Get-ExpectedNames $AppExe $ver ([bool]$IncludeImage))
        if ($IncludeImage) { $hashed = "$AppExe-v$ver-linux-amd64-image.tar.gz" }
    }
    $files = @(Get-ChildItem -LiteralPath $Dir -File | Sort-Object Name)

    Write-Host "Files that would be uploaded:"
    foreach ($file in $files) {
        Write-Host ("  {0}  ({1:N0} bytes)" -f $file.Name, $file.Length)
    }

    $actual = @($files | ForEach-Object { $_.Name })
    $missing = @($expected | Where-Object { $actual -notcontains $_ })
    $unexpected = @($actual | Where-Object { $expected -notcontains $_ })
    foreach ($name in $missing) { Write-Host "[ASSET-MISSING] expected file not found: $name" }
    foreach ($name in $unexpected) { Write-Host "[ASSET-UNEXPECTED] file is not in the expected set: $name" }
    if ($missing.Count -gt 0) { return 20 }
    if ($unexpected.Count -gt 0) { return 21 }

    foreach ($file in $files) {
        if ($file.Length -eq 0) {
            Write-Host ("[ASSET-EMPTY] file has zero bytes: " + $file.Name)
            return 23
        }
    }

    if ($hashed -ne "") {
        $hashedPath = Join-Path $Dir $hashed
        $shaPath = Join-Path $Dir ($hashed + ".sha256")
        $firstLine = (Get-Content -LiteralPath $shaPath -TotalCount 1)
        $recorded = ""
        if ($firstLine) { $recorded = (([string]$firstLine).Trim() -split '\s+')[0].ToLowerInvariant() }
        if ($recorded -notmatch '^[0-9a-f]{64}$') {
            Write-Host "[ASSET-EMPTY] the .sha256 file does not start with a 64-character hex hash"
            return 23
        }
        $computed = (Get-FileHash -LiteralPath $hashedPath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($recorded -ne $computed) {
            Write-Host "[ASSET-HASH] the .sha256 file says $recorded but the $hashedKind is $computed"
            return 22
        }
        Write-Host "[ASSET-HASH] ok: $hashedKind matches its .sha256 file"
    }
    Write-Host ("[ASSET-OK] " + $expected.Count + " expected file(s) present, nothing else")
    return 0
}

function Invoke-VerifyMain {
    $code = 30
    try {
        $result = @(Invoke-Verify)
        $code = [int]$result[$result.Count - 1]
    } catch {
        $code = 30
        $message = $_.Exception.Message
        if ($_.Exception.Data.Contains("ExitCode")) {
            $code = [int]$_.Exception.Data["ExitCode"]
        } else {
            $message = "[ASSET-ERROR] " + $message
        }
        Write-Host $message
    }
    return [int]$code
}

# Dot-sourcing (". verify_release_assets.ps1") only defines the functions above and runs nothing.
if ($MyInvocation.InvocationName -ne '.') {
    exit (Invoke-VerifyMain)
}
