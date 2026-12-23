<#
.SYNOPSIS
  Smoke test of a packaged (PyInstaller onedir) Windows bundle. CI and your machine run this same script.

.DESCRIPTION
  ASCII-only on purpose: Windows PowerShell 5.1 reads a script without a BOM using the system ANSI code
  page, so any non-ASCII byte here can break parsing. The explanation lives in the windows-release skill.

  Stage Version: first look at the bundle on disk: the main app must not contain the optional OCR component
                 (no onnxruntime, cv2 or rapidocr in "_internal", no "ocr" folder next to the exe; exit 16).
                 Then run "<exe> --self-test" (numpy float16 round trip, DPAPI round trip, Gemini SDK import,
                 PDF text extraction with pdfminer from a built-in Chinese PDF that needs the CMap data files, python-docx write-and-read-back which proves lxml
                 and the default.docx template; it needs no network and touches no data), then "<exe> --health-check" and compare its output
                 with "<slug> <ExpectedVersion>". Native libraries that fail to load only in a frozen bundle are
                 invisible to source mode and unit tests, so this runs on the built executable.
  Stage Server : start the exe on a random free port with a throw-away data directory, wait for the health
                 endpoint, compare its version, check that GET /components/ reports the component as
                 not_installed (exit 15), then CREATE a category and READ IT BACK (by id and in the
                 list), and check that its folder exists under "<data dir>\KnowledgeBase".
                 The health endpoint swallows database errors and still says "ok", so only the
                 create-and-read-back step can catch a bundle whose migrations never ran. The folder check
                 also proves that the default knowledge base location is writable in a frozen bundle.
                 Then it PATCHes the setting text_model and reads it back, which proves that migration 0003
                 (the settings table) ran in the bundle.
                 Finally it imports a document: it writes an ASCII "smoke-doc.txt" (alpha line, blank line, beta line)
                 into a folder of the throw-away data directory, scans it, imports it into the smoke category and
                 reads the document back (3 lines, the first one "alpha line"). That proves python-docx and
                 the document routes are present in the bundle and the document path works end to end.
                 Then it imports the same built-in Chinese PDF as the self-test (embedded below as base64): it writes
                 "smoke-cmap.pdf" into another folder of the throw-away data directory, scans and imports it, and
                 reads the document back: every line is on page 1 and the lines joined (whitespace removed) MUST
                 equal the expected text, spelled out as code points to stay ASCII. That PDF needs the pdfminer CMap
                 data files, so this is the create-and-read-back proof for the whole PDF path in the bundle.
                 Then it imports a tiny concept graph into the same category, reads it back, and then lists all
                 concept graphs (GET /graphs/): the list MUST show that graph (status ok, 2 concepts, 1 relation,
                 0 groups, the category name), which proves the list route and its file-reading path in the bundle.
                 Then it checks the conversation and speech routes (migration 0004 and the router wiring). The smoke
                 has no Gemini key, and a conversation can only be created by a successful answer, so "create and
                 read back" is NOT possible here (the real-key run is a manual step of the verifier). What it does
                 prove: GET /conversations/ answers 200 with an array and GET /conversations/999999 answers 404 (both
                 are 500 when migration 0004 did not run); POST /speech/transcribe with a 44-byte WAV header answers
                 409 (no key, so no outgoing call), and with text/plain answers 415 (route present, raw body read).
                 Last, it writes a garbage "ocr\component.json" into the data directory: the component must be
                 reported as broken (exit 15) and importing a text document must still work.
  Stage Component: (not part of All; needs a filled component pin and the network) start the exe with a
                 throw-away data directory, PUT /components/ocr, wait until it is installed (the real download,
                 hash check, unpack and self test of the pinned release), then DELETE it and check that the
                 folder is gone.
  Stage All    : Version, then Server (default).

  Exit codes (the message always starts with a tag that names the failing part):
    0   ok
    2   [SMOKE-USAGE]    bad arguments, or the exe was not found
    10  [SMOKE-VERSION]  --health-check exited with a non-zero code
    11  [SMOKE-VERSION]  version mismatch (health-check output or health endpoint)
    12  [SMOKE-START]    the server exited early or never became healthy
    13  [SMOKE-DATA]     creating a category, reading it back, its folder, the settings write-and-read-back, the
                        document, concept graph or PDF scan/import/read-back, or the conversation and speech route checks failed
    14  [SMOKE-SELFTEST] --self-test exited with a non-zero code or did not print "self-test ok"
    15  [SMOKE-COMPONENT] the component state is not what it should be, or download/install/remove failed
    16  [SMOKE-CONTENTS] the main bundle contains the optional component or its packages
    20  [SMOKE-ERROR]    unexpected error in this script

.PARAMETER ExePath
  Path of the packaged executable.
.PARAMETER ExpectedVersion
  The version that must be reported (without the leading v).
.PARAMETER Stage
  All (default), Version, Server or Component.
.PARAMETER StartupTimeoutSeconds
  How long the server may take to become healthy.
.PARAMETER ComponentTimeoutSeconds
  How long the component download and installation may take (stage Component).
#>
[CmdletBinding()]
param(
    [string]$ExePath = "",
    [string]$ExpectedVersion = "",
    [ValidateSet("All", "Version", "Server", "Component")][string]$Stage = "All",
    [int]$StartupTimeoutSeconds = 30,
    [int]$ComponentTimeoutSeconds = 600
)

$ErrorActionPreference = "Stop"

# Rendered at generation time. Both values are ASCII by construction (slug and env prefix formats).
$AppSlug = 'personalkb'
$EnvPrefix = 'PKB_'
$ApiBase = "/api/v1"

# The built-in Chinese PDF of the self-test (backend/app/services/documents/selftest_pdf.py: SELFTEST_PDF), as base64.
# tests/unit/test_smoke_pdf_payload.py keeps it identical to the constant. Do not edit by hand.
# BEGIN SMOKE PDF
$SmokePdfBase64 = @'
JVBERi0xLjQKJeLjz9MKMSAwIG9iago8PCAvVHlwZSAvQ2F0YWxvZyAvUGFnZXMgMiAwIFIgPj4K
ZW5kb2JqCjIgMCBvYmoKPDwgL1R5cGUgL1BhZ2VzIC9LaWRzIFs2IDAgUl0gL0NvdW50IDEgPj4K
ZW5kb2JqCjMgMCBvYmoKPDwgL1R5cGUgL0ZvbnQgL1N1YnR5cGUgL1R5cGUwIC9CYXNlRm9udCAv
Rml4dHVyZU1pbmcgL0VuY29kaW5nIC9VbmlDTlMtVUNTMi1IIC9EZXNjZW5kYW50Rm9udHMgWzQg
MCBSXSA+PgplbmRvYmoKNCAwIG9iago8PCAvVHlwZSAvRm9udCAvU3VidHlwZSAvQ0lERm9udFR5
cGUwIC9CYXNlRm9udCAvRml4dHVyZU1pbmcgL0NJRFN5c3RlbUluZm8gPDwgL1JlZ2lzdHJ5IChB
ZG9iZSkgL09yZGVyaW5nIChDTlMxKSAvU3VwcGxlbWVudCAwID4+IC9Gb250RGVzY3JpcHRvciA1
IDAgUiAvRFcgMTAwMCA+PgplbmRvYmoKNSAwIG9iago8PCAvVHlwZSAvRm9udERlc2NyaXB0b3Ig
L0ZvbnROYW1lIC9GaXh0dXJlTWluZyAvRmxhZ3MgNiAvRm9udEJCb3ggWzAgLTIwMCAxMDAwIDkw
MF0gL0l0YWxpY0FuZ2xlIDAgL0FzY2VudCA5MDAgL0Rlc2NlbnQgLTIwMCAvQ2FwSGVpZ2h0IDcw
MCAvU3RlbVYgODAgPj4KZW5kb2JqCjYgMCBvYmoKPDwgL1R5cGUgL1BhZ2UgL1BhcmVudCAyIDAg
UiAvTWVkaWFCb3ggWzAgMCA2MTIgNzkyXSAvUmVzb3VyY2VzIDw8IC9Gb250IDw8IC9GMSAzIDAg
UiA+PiA+PiAvQ29udGVudHMgNyAwIFIgPj4KZW5kb2JqCjcgMCBvYmoKPDwgL0xlbmd0aCA4MyA+
PgpzdHJlYW0KQlQgL0YxIDEyIFRmIDcyIDcwMCBUZCA8OTgxMDdCOTc1QkU5NjdFNTY3MDM4Qjcw
N0QwMDkzMDQ1NzI4OTAzMTRFMDk4MjA5ODg0Qz4gVGogRVQKZW5kc3RyZWFtCmVuZG9iagp4cmVm
CjAgOAowMDAwMDAwMDAwIDY1NTM1IGYgCjAwMDAwMDAwMTUgMDAwMDAgbiAKMDAwMDAwMDA2NCAw
MDAwMCBuIAowMDAwMDAwMTIxIDAwMDAwIG4gCjAwMDAwMDAyNDMgMDAwMDAgbiAKMDAwMDAwMDQy
MyAwMDAwMCBuIAowMDAwMDAwNTkyIDAwMDAwIG4gCjAwMDAwMDA3MTggMDAwMDAgbiAKdHJhaWxl
cgo8PCAvU2l6ZSA4IC9Sb290IDEgMCBSID4+CnN0YXJ0eHJlZgo4NTEKJSVFT0YK
'@
# END SMOKE PDF
# The text of that PDF as code points (U+9810 ... ), checked against the read-back lines.
$SmokePdfCodePoints = @(0x9810, 0x7B97, 0x5BE9, 0x67E5, 0x6703, 0x8B70, 0x7D00, 0x9304, 0x5728, 0x9031, 0x4E09, 0x8209, 0x884C)

function New-SmokeError([int]$Code, [string]$Message) {
    $ex = New-Object System.Exception($Message)
    $ex.Data["ExitCode"] = $Code
    return $ex
}

function Invoke-SmokeHttp([string]$Uri, [string]$Method, [string]$ContentType, [byte[]]$Bytes) {
    # Returns @{ Status = <int>; Body = <UTF-8 text> } for ANY status code (Invoke-WebRequest throws on non-2xx).
    $params = @{ UseBasicParsing = $true; Uri = $Uri; Method = $Method; TimeoutSec = 20 }
    if ($null -ne $Bytes) { $params["Body"] = $Bytes; $params["ContentType"] = $ContentType }
    try {
        $response = Invoke-WebRequest @params
        return @{ Status = [int]$response.StatusCode; Body = [System.Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray()) }
    } catch {
        $failed = $_.Exception.Response
        if ($null -eq $failed) { throw }
        $text = ""
        try {
            $reader = New-Object System.IO.StreamReader($failed.GetResponseStream(), [System.Text.Encoding]::UTF8)
            try { $text = $reader.ReadToEnd() } finally { $reader.Dispose() }
        } catch { $text = "" }
        # Windows PowerShell 5.1 may already have consumed the stream; its copy is in ErrorDetails.
        if ($text -eq "" -and $null -ne $_.ErrorDetails) { $text = [string]$_.ErrorDetails.Message }
        return @{ Status = [int]$failed.StatusCode; Body = $text }
    }
}

function Get-FreePort {
    $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $listener.Stop()
    return $port
}

function Set-ProcessEnv([string]$Name, [string]$Value) {
    [Environment]::SetEnvironmentVariable($Name, $Value, "Process")
}

function Test-PackagedContents([string]$Exe) {
    # The component is a separate download; the main bundle must stay without it and its packages.
    $bundleDir = Split-Path -Parent $Exe
    $internal = Join-Path $bundleDir "_internal"
    # Anchor first: a scan of a folder that is not the bundle's _internal would find nothing and pass.
    if (-not (Test-Path -LiteralPath (Join-Path $internal "_version.txt") -PathType Leaf)) {
        throw (New-SmokeError 16 "[SMOKE-CONTENTS] _internal\_version.txt not found next to the exe: cannot check the bundle contents")
    }
    $found = @(Get-ChildItem -LiteralPath $internal -Force | Where-Object {
        $_.Name -like "onnxruntime*" -or $_.Name -like "cv2*" -or $_.Name -like "rapidocr*"
    } | ForEach-Object { "_internal\" + $_.Name })
    if (Test-Path -LiteralPath (Join-Path $bundleDir "ocr")) { $found += "ocr" }
    if ($found.Count -gt 0) {
        throw (New-SmokeError 16 ("[SMOKE-CONTENTS] the main bundle contains the optional component: " + ($found -join ", ")))
    }
    Write-Host "[SMOKE-CONTENTS] ok: no component or component packages in the main bundle"
}

function Test-PackagedVersion([string]$Exe, [string]$Version) {
    # The self-test goes first (decided 2026-12-10): the app imports numpy at the top level, so a bundle without
    # numpy would otherwise fail --health-check (exit 10) before the self-test could name the real cause (14).
    # It covers what the version check cannot see: numpy, DPAPI and the Gemini SDK inside the bundle.
    $selfOutput = & $Exe --self-test
    $selfCode = $LASTEXITCODE
    $selfText = ($selfOutput | Out-String).Trim()
    if ($selfCode -ne 0) {
        throw (New-SmokeError 14 "[SMOKE-SELFTEST] --self-test exited with code $selfCode. Output: $selfText")
    }
    if ($selfText -notmatch "self-test ok") {
        throw (New-SmokeError 14 "[SMOKE-SELFTEST] --self-test did not print 'self-test ok'. Output: $selfText")
    }
    Write-Host "[SMOKE-SELFTEST] ok: $selfText"

    $output = & $Exe --health-check
    if ($LASTEXITCODE -ne 0) {
        throw (New-SmokeError 10 "[SMOKE-VERSION] --health-check exited with code $LASTEXITCODE")
    }
    $actual = ($output | Out-String).Trim()
    $expected = "$AppSlug $Version"
    if ($actual -ne $expected) {
        throw (New-SmokeError 11 "[SMOKE-VERSION] health-check printed '$actual', expected '$expected'")
    }
    Write-Host "[SMOKE-VERSION] ok: $actual"
}

function Start-SmokeServer([string]$Exe, [string]$Version, [int]$TimeoutSeconds) {
    # Start the exe with a throw-away data directory and wait until it is healthy. Returns the state that
    # Stop-SmokeServer needs; cleans up by itself when it fails.
    $bundleDir = Split-Path -Parent (Resolve-Path -LiteralPath $Exe).Path
    $dataDir = Join-Path ([System.IO.Path]::GetTempPath()) ("smoke-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    $port = Get-FreePort
    $logOut = Join-Path $dataDir "stdout.log"
    $logErr = Join-Path $dataDir "stderr.log"
    $names = @(($EnvPrefix + "PORT"), ($EnvPrefix + "DATA_DIR"), ($EnvPrefix + "NO_BROWSER"), ($EnvPrefix + "MODE"), ($EnvPrefix + "HOST"), ($EnvPrefix + "KB_DIR"))
    $saved = @{}
    foreach ($n in $names) { $saved[$n] = [Environment]::GetEnvironmentVariable($n) }
    $server = @{ DataDir = $dataDir; Names = $names; Saved = $saved; Process = $null; Base = ""; LogErr = $logErr }
    try {
        # The runner has no user at the console: no browser, and a throw-away data directory so
        # nothing is written next to the exe and repeated runs never see each other's data.
        Set-ProcessEnv ($EnvPrefix + "PORT") ([string]$port)
        Set-ProcessEnv ($EnvPrefix + "DATA_DIR") $dataDir
        Set-ProcessEnv ($EnvPrefix + "NO_BROWSER") "1"
        Set-ProcessEnv ($EnvPrefix + "MODE") ""
        Set-ProcessEnv ($EnvPrefix + "HOST") ""
        Set-ProcessEnv ($EnvPrefix + "KB_DIR") ""
        $base = "http://127.0.0.1:" + $port
        $process = Start-Process -FilePath $Exe -WorkingDirectory $bundleDir -PassThru -NoNewWindow `
            -RedirectStandardOutput $logOut -RedirectStandardError $logErr
        $server.Process = $process
        $server.Base = $base

        $timer = [System.Diagnostics.Stopwatch]::StartNew()
        $healthy = $null
        while ($timer.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
            if ($process.HasExited) {
                throw (New-SmokeError 12 ("[SMOKE-START] the server exited early with code " + $process.ExitCode + ". stderr: " + (Get-Content -LiteralPath $logErr -Raw -ErrorAction SilentlyContinue)))
            }
            try {
                $healthy = Invoke-RestMethod -Uri ($base + $ApiBase + "/health") -TimeoutSec 2
            } catch {
                $healthy = $null
            }
            if ($healthy -and $healthy.status -eq "ok") { break }
            $healthy = $null
            Start-Sleep -Seconds 1
        }
        if (-not $healthy) {
            throw (New-SmokeError 12 "[SMOKE-START] the health endpoint did not answer ok within $TimeoutSeconds seconds")
        }
        if ($healthy.version -ne $Version) {
            throw (New-SmokeError 11 ("[SMOKE-VERSION] health endpoint reports '" + $healthy.version + "', expected '" + $Version + "'"))
        }
        Write-Host "[SMOKE-START] ok: healthy on port $port, version $($healthy.version)"
        return $server
    } catch {
        Stop-SmokeServer $server
        throw
    }
}

function Stop-SmokeServer($Server) {
    $process = $Server.Process
    if ($null -ne $process -and -not $process.HasExited) {
        Stop-Process -Id $process.Id -Force
        $process.WaitForExit()
    }
    foreach ($n in $Server.Names) { Set-ProcessEnv $n $Server.Saved[$n] }
    # A component started by the server exits on its own when the server is gone; retry for a moment.
    for ($i = 0; $i -lt 10; $i++) {
        try { Remove-Item -LiteralPath $Server.DataDir -Recurse -Force -ErrorAction Stop; break } catch { Start-Sleep -Milliseconds 500 }
    }
}

function Get-SmokeComponent([string]$Base) {
    # The "ocr" row of GET /components/.
    try {
        $response = Invoke-SmokeHttp ($Base + $ApiBase + "/components/") "Get" $null $null
    } catch {
        throw (New-SmokeError 15 ("[SMOKE-COMPONENT] GET /components/ failed: " + $_.Exception.Message))
    }
    if ($response.Status -ne 200) {
        throw (New-SmokeError 15 ("[SMOKE-COMPONENT] GET /components/ answered " + $response.Status + " (is the components route in this bundle?). Body: " + $response.Body))
    }
    # Windows PowerShell 5.1 hands a JSON array back as ONE object; the second pipeline unrolls it.
    $parsed = $response.Body | ConvertFrom-Json
    $row = @($parsed | ForEach-Object { $_ } | Where-Object { $_.id -eq "ocr" })
    if ($row.Count -ne 1) {
        throw (New-SmokeError 15 ("[SMOKE-COMPONENT] GET /components/ has no 'ocr' entry. Body: " + $response.Body))
    }
    return $row[0]
}

function Assert-SmokeComponentState([string]$Base, [string]$Expected) {
    $component = Get-SmokeComponent $Base
    if ($component.state -ne $Expected) {
        throw (New-SmokeError 15 ("[SMOKE-COMPONENT] component state is '" + $component.state + "', expected '" + $Expected + "'"))
    }
    Write-Host ("[SMOKE-COMPONENT] ok: component state is " + $Expected)
}

function Test-PackagedComponent([string]$Exe, [string]$Version, [int]$TimeoutSeconds, [int]$InstallTimeoutSeconds) {
    $server = Start-SmokeServer $Exe $Version $TimeoutSeconds
    try {
        $base = $server.Base
        $folder = Join-Path $server.DataDir "ocr"
        Assert-SmokeComponentState $base "not_installed"

        try {
            $started = Invoke-SmokeHttp ($base + $ApiBase + "/components/ocr") "Put" $null $null
        } catch {
            throw (New-SmokeError 15 ("[SMOKE-COMPONENT] PUT /components/ocr failed: " + $_.Exception.Message))
        }
        if ($started.Status -ne 202) {
            throw (New-SmokeError 15 ("[SMOKE-COMPONENT] PUT /components/ocr answered " + $started.Status + " (expected 202). Body: " + $started.Body))
        }

        $timer = [System.Diagnostics.Stopwatch]::StartNew()
        while ($true) {
            $component = Get-SmokeComponent $base
            if ($null -eq $component.job) { break }
            if ($timer.Elapsed.TotalSeconds -ge $InstallTimeoutSeconds) {
                throw (New-SmokeError 15 ("[SMOKE-COMPONENT] not installed within $InstallTimeoutSeconds seconds (phase " + $component.job.phase + ", " + $component.job.done_bytes + " of " + $component.job.total_bytes + " bytes)"))
            }
            Start-Sleep -Seconds 1
        }
        if ($component.error -or $component.state -ne "installed" -or $null -eq $component.installed_version) {
            throw (New-SmokeError 15 ("[SMOKE-COMPONENT] installation failed: state '" + $component.state + "', error: " + $component.error + " stderr: " + (Get-Content -LiteralPath $server.LogErr -Raw -ErrorAction SilentlyContinue)))
        }
        if (-not (Test-Path -LiteralPath (Join-Path $folder "pkb-ocr.exe") -PathType Leaf)) {
            throw (New-SmokeError 15 ("[SMOKE-COMPONENT] state is installed but pkb-ocr.exe is not in " + $folder))
        }
        Write-Host ("[SMOKE-COMPONENT] ok: downloaded, verified, self-tested and installed version " + $component.installed_version)

        try {
            $removed = Invoke-SmokeHttp ($base + $ApiBase + "/components/ocr") "Delete" $null $null
        } catch {
            throw (New-SmokeError 15 ("[SMOKE-COMPONENT] DELETE /components/ocr failed: " + $_.Exception.Message))
        }
        if ($removed.Status -ne 200) {
            throw (New-SmokeError 15 ("[SMOKE-COMPONENT] DELETE /components/ocr answered " + $removed.Status + " (expected 200). Body: " + $removed.Body))
        }
        foreach ($name in @("ocr", "ocr-work", "ocr-old")) {
            if (Test-Path -LiteralPath (Join-Path $server.DataDir $name)) {
                throw (New-SmokeError 15 ("[SMOKE-COMPONENT] folder '" + $name + "' is still there after removal"))
            }
        }
        Assert-SmokeComponentState $base "not_installed"
    }
    finally {
        Stop-SmokeServer $server
    }
}

function Test-PackagedServer([string]$Exe, [string]$Version, [int]$TimeoutSeconds) {
    $server = Start-SmokeServer $Exe $Version $TimeoutSeconds
    try {
        $base = $server.Base
        $dataDir = $server.DataDir

        # A fresh data directory has no component; everything below runs without one.
        Assert-SmokeComponentState $base "not_installed"

        # The health endpoint answers ok even when the database is unusable. Create, then read back.
        # NOTE: the trailing slash of the collection URL must stay: the packaged app mounts the SPA at /,
        # and a URL without the slash is taken by the static files before any redirect can happen.
        $categoryName = "smoke-test-category"
        $body = @{ name = $categoryName } | ConvertTo-Json -Compress
        try {
            $created = Invoke-RestMethod -Uri ($base + $ApiBase + "/categories/") -Method Post -ContentType "application/json" -Body $body -TimeoutSec 10
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] creating a category failed (is the database migrated in this bundle?): " + $_.Exception.Message))
        }
        if ($null -eq $created -or $null -eq $created.id) {
            throw (New-SmokeError 13 "[SMOKE-DATA] the create response has no id")
        }
        try {
            $fetched = Invoke-RestMethod -Uri ($base + $ApiBase + "/categories/" + $created.id) -TimeoutSec 10
            $listed = @(Invoke-RestMethod -Uri ($base + $ApiBase + "/categories/") -TimeoutSec 10)
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] reading the category back failed: " + $_.Exception.Message))
        }
        if ($fetched.name -ne $categoryName) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] read-back returned name '" + $fetched.name + "'"))
        }
        if (-not (@($listed | ForEach-Object { $_.id }) -contains $created.id)) {
            throw (New-SmokeError 13 "[SMOKE-DATA] the created category is missing from the list")
        }
        $folder = Join-Path (Join-Path $dataDir "KnowledgeBase") $categoryName
        if (-not (Test-Path -LiteralPath $folder -PathType Container)) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the category folder was not created: " + $folder))
        }
        Write-Host ("[SMOKE-DATA] ok: category " + $created.id + " created, read back, and its folder exists")

        # Migration 0003 (settings table): write a setting and read it back. The trailing slash stays (see above).
        $settingsUrl = $base + $ApiBase + "/settings/"
        $settingsBody = @{ text_model = "smoke-model" } | ConvertTo-Json -Compress
        try {
            Invoke-RestMethod -Uri $settingsUrl -Method Patch -ContentType "application/json" -Body $settingsBody -TimeoutSec 10 | Out-Null
            $settingsBack = Invoke-RestMethod -Uri $settingsUrl -TimeoutSec 10
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] writing or reading the settings failed (did migration 0003 run in this bundle?): " + $_.Exception.Message))
        }
        if ($settingsBack.text_model -ne "smoke-model") {
            throw (New-SmokeError 13 ("[SMOKE-DATA] settings read-back returned text_model '" + $settingsBack.text_model + "'"))
        }
        Write-Host "[SMOKE-DATA] ok: setting text_model written and read back"

        # Document import: write a tiny ASCII text file, scan it, import it, read it back. The source folder is
        # inside the throw-away data directory but outside the knowledge base folder.
        $docDir = Join-Path $dataDir "smoke-docsrc"
        New-Item -ItemType Directory -Force -Path $docDir | Out-Null
        $docName = "smoke-doc.txt"
        $docPath = Join-Path $docDir $docName
        [System.IO.File]::WriteAllBytes($docPath, [System.Text.Encoding]::ASCII.GetBytes("alpha line`r`n`r`nbeta line`r`n"))
        try {
            $docScan = Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/scan") -Method Post -ContentType "application/json" -Body (@{ path = $docPath } | ConvertTo-Json -Compress) -TimeoutSec 20
            $docEntry = @($docScan.files | Where-Object { $_.name -eq $docName })
            if ($docEntry.Count -ne 1 -or $docEntry[0].status -ne "new") {
                throw "the scan did not list $docName as new"
            }
            $importBody = @{ source_dir = $docScan.source_dir; names = @($docName); category_id = $created.id } | ConvertTo-Json -Compress
            $imported = @(Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/") -Method Post -ContentType "application/json" -Body $importBody -TimeoutSec 30)
            if ($imported.Count -ne 1 -or $imported[0].error -or $null -eq $imported[0].item_id) {
                throw ("the import failed: " + ($imported | ConvertTo-Json -Compress))
            }
            $docRead = Invoke-RestMethod -Uri ($base + $ApiBase + "/items/" + $imported[0].item_id + "/document") -TimeoutSec 20
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the document scan, import or read-back failed (are python-docx and the document routes in this bundle?): " + $_.Exception.Message))
        }
        $docLines = @($docRead.lines)
        if ($docLines.Count -ne 3 -or $docLines[0].text -ne "alpha line") {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the document read-back has " + $docLines.Count + " lines or a wrong first line"))
        }
        Write-Host "[SMOKE-DATA] ok: document imported and read back (3 lines)"

        # Concept graph: import a tiny graph into the same category (source s1 = the document imported above, source s2
        # matches nothing), read it back, check the category flag, and check that a second import without replace is refused.
        $graphUrl = $base + $ApiBase + "/categories/" + $created.id + "/graph"
        $graphJson = '{"format":"pkb-concept-graph","version":1,"sources":[{"id":"s1","file":"smoke-doc.txt"},{"id":"s2","file":"missing.txt"}],"concepts":[{"id":"alpha","label":"alpha","refs":[{"source":"s1","line_from":1,"line_to":1}]},{"id":"beta","label":"beta","refs":[{"source":"s2","line_from":1,"line_to":1}]}],"relations":[{"from":"alpha","to":"beta","type":"belongs_to"}]}'
        [byte[]]$graphBytes = [System.Text.Encoding]::ASCII.GetBytes($graphJson)
        try {
            $graphPut = Invoke-SmokeHttp $graphUrl "Put" "application/json" $graphBytes
            $graphGet = Invoke-SmokeHttp $graphUrl "Get" $null $null
            $graphCategory = Invoke-SmokeHttp ($base + $ApiBase + "/categories/" + $created.id) "Get" $null $null
            $graphAgain = Invoke-SmokeHttp $graphUrl "Put" "application/json" $graphBytes
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the concept graph requests failed (is the concept graph route in this bundle?): " + $_.Exception.Message))
        }
        if ($graphPut.Status -ne 200) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the concept graph import answered " + $graphPut.Status + " (expected 200; is the concept graph route in this bundle, can kb_files write a file in the frozen build?). Body: " + $graphPut.Body))
        }
        $graphResult = $graphPut.Body | ConvertFrom-Json
        $graphMissing = @($graphResult.unmatched.files)
        if ($graphResult.concepts -ne 2 -or $graphResult.relations -ne 1 -or $graphResult.unmatched.concepts -ne 1 -or $graphMissing.Count -ne 1 -or $graphMissing[0] -ne "missing.txt") {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the concept graph import result does not match. Body: " + $graphPut.Body))
        }
        if ($graphGet.Status -ne 200) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] reading the concept graph back answered " + $graphGet.Status + " (expected 200). Body: " + $graphGet.Body))
        }
        $graphRead = $graphGet.Body | ConvertFrom-Json
        $graphSources = @($graphRead.sources)
        $graphS1 = @($graphSources | Where-Object { $_.id -eq "s1" })
        $graphS2 = @($graphSources | Where-Object { $_.id -eq "s2" })
        if (@($graphRead.concepts).Count -ne 2 -or $graphS1.Count -ne 1 -or $graphS2.Count -ne 1 -or $graphS1[0].item_id -ne $imported[0].item_id -or $null -ne $graphS2[0].item_id) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the concept graph read-back does not match (source s1 must point at the imported document, s2 at nothing). Body: " + $graphGet.Body))
        }
        $graphCategoryRead = $graphCategory.Body | ConvertFrom-Json
        if ($graphCategory.Status -ne 200 -or $graphCategoryRead.has_graph -ne $true) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the category does not report has_graph after the concept graph import. Body: " + $graphCategory.Body))
        }
        if ($graphAgain.Status -ne 409) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] a second concept graph import without replace answered " + $graphAgain.Status + " (expected 409). Body: " + $graphAgain.Body))
        }
        Write-Host "[SMOKE-DATA] ok: concept graph imported, read back (source matched to the document), has_graph true, repeat import refused"

        # Concept graph list: GET /graphs/ (new route, new file-reading path) must show the graph imported above.
        # @(...) keeps a single result an array (PowerShell would unwrap it).
        try {
            $graphList = Invoke-SmokeHttp ($base + $ApiBase + "/graphs/") "Get" $null $null
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the concept graph list request failed (is the concept graph list route in this bundle?): " + $_.Exception.Message))
        }
        if ($graphList.Status -ne 200) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the concept graph list answered " + $graphList.Status + " (expected 200). Body: " + $graphList.Body))
        }
        $graphListRows = @($graphList.Body | ConvertFrom-Json)
        $graphListMine = @($graphListRows | Where-Object { $_.category_id -eq $created.id })
        if ($graphListMine.Count -ne 1 -or $graphListMine[0].status -ne "ok" -or $graphListMine[0].concepts -ne 2 -or $graphListMine[0].relations -ne 1 -or $graphListMine[0].groups -ne 0 -or $graphListMine[0].category_name -ne $categoryName) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the concept graph list does not show the imported graph (expected status ok, 2 concepts, 1 relation, 0 groups, category " + $categoryName + "). Body: " + $graphList.Body))
        }
        Write-Host "[SMOKE-DATA] ok: concept graph list reads the imported graph back"

        # PDF with a predefined CMap: the bytes come from the base64 block at the top, in another folder of the
        # throw-away data directory. Without pdfminer's CMap data files in the bundle the text cannot be extracted.
        $pdfDir = Join-Path $dataDir "smoke-pdfsrc"
        New-Item -ItemType Directory -Force -Path $pdfDir | Out-Null
        $pdfName = "smoke-cmap.pdf"
        $pdfPath = Join-Path $pdfDir $pdfName
        [System.IO.File]::WriteAllBytes($pdfPath, [Convert]::FromBase64String(($SmokePdfBase64 -replace "\s", "")))
        $pdfExpected = -join ($SmokePdfCodePoints | ForEach-Object { [string][char][int]$_ })
        try {
            $pdfScan = Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/scan") -Method Post -ContentType "application/json" -Body (@{ path = $pdfPath } | ConvertTo-Json -Compress) -TimeoutSec 20
            $pdfEntry = @($pdfScan.files | Where-Object { $_.name -eq $pdfName })
            if ($pdfEntry.Count -ne 1 -or $pdfEntry[0].status -ne "new") {
                throw "the scan did not list $pdfName as new"
            }
            $pdfImportBody = @{ source_dir = $pdfScan.source_dir; names = @($pdfName); category_id = $created.id } | ConvertTo-Json -Compress
            $pdfImported = @(Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/") -Method Post -ContentType "application/json" -Body $pdfImportBody -TimeoutSec 30)
            if ($pdfImported.Count -ne 1 -or $pdfImported[0].error -or $null -eq $pdfImported[0].item_id) {
                throw ("the import failed: " + ($pdfImported | ConvertTo-Json -Compress))
            }
            # Windows PowerShell 5.1 decodes a JSON response without a charset as ISO-8859-1, which turns every CJK
            # character into mojibake. Read the raw bytes and decode them as UTF-8 here.
            $pdfResponse = Invoke-WebRequest -UseBasicParsing -Uri ($base + $ApiBase + "/items/" + $pdfImported[0].item_id + "/document") -TimeoutSec 20
            $pdfRead = [System.Text.Encoding]::UTF8.GetString($pdfResponse.RawContentStream.ToArray()) | ConvertFrom-Json
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the PDF scan, import or read-back failed (are the pdfminer CMap data files in this bundle?): " + $_.Exception.Message))
        }
        $pdfLines = @($pdfRead.lines)
        $pdfPages = @($pdfLines | ForEach-Object { $_.page } | Where-Object { $_ -ne 1 })
        $pdfText = -join ($pdfLines | ForEach-Object { ([string]$_.text) -replace "\s", "" })
        if ($pdfLines.Count -lt 1 -or $pdfPages.Count -ne 0 -or $pdfText -ne $pdfExpected) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the PDF read-back does not match: " + $pdfLines.Count + " lines, " + $pdfText.Length + " chars (expected " + $pdfExpected.Length + "), pages other than 1: " + $pdfPages.Count + " (are the pdfminer CMap data files in this bundle?)"))
        }
        Write-Host "[SMOKE-DATA] ok: PDF with a predefined CMap imported and read back"

        # Migration 0004 (conversations) and the speech route. No Gemini key here, so no conversation can be created:
        # these checks prove the tables exist (a missing table is a 500) and the routes are wired, not the write path.
        $convBase = $base + $ApiBase + "/conversations/"
        try {
            $convList = Invoke-SmokeHttp $convBase "Get" "" $null
            $convMissing = Invoke-SmokeHttp ($base + $ApiBase + "/conversations/999999") "Get" "" $null
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the conversation requests failed: " + $_.Exception.Message))
        }
        if ($convList.Status -ne 200 -or ($convList.Body.Trim() -notmatch "^\[.*\]$")) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] GET /conversations/ answered " + $convList.Status + " (expected 200 with an array); did migration 0004 run in this bundle? Body: " + $convList.Body))
        }
        Write-Host "[SMOKE-DATA] ok: GET /conversations/ answers 200 with an array"
        if ($convMissing.Status -ne 404) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] GET /conversations/999999 answered " + $convMissing.Status + " (expected 404); did migration 0004 run in this bundle? Body: " + $convMissing.Body))
        }
        Write-Host "[SMOKE-DATA] ok: GET /conversations/999999 answers 404"

        $transcribeUrl = $base + $ApiBase + "/speech/transcribe"
        [byte[]]$wavHeader = [System.Text.Encoding]::ASCII.GetBytes("RIFF") + [byte[]](36, 0, 0, 0) + [System.Text.Encoding]::ASCII.GetBytes("WAVEfmt ") + [byte[]](16, 0, 0, 0, 1, 0, 1, 0, 128, 62, 0, 0, 0, 125, 0, 0, 2, 0, 16, 0) + [System.Text.Encoding]::ASCII.GetBytes("data") + [byte[]](0, 0, 0, 0)
        if ($wavHeader.Length -ne 44) {
            throw (New-SmokeError 20 ("[SMOKE-ERROR] the smoke WAV header has " + $wavHeader.Length + " bytes, expected 44"))
        }
        try {
            $speechNoKey = Invoke-SmokeHttp $transcribeUrl "Post" "audio/wav" $wavHeader
            $speechBadType = Invoke-SmokeHttp $transcribeUrl "Post" "text/plain" $wavHeader
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the speech requests failed: " + $_.Exception.Message))
        }
        if ($speechNoKey.Status -ne 409 -or $speechNoKey.Body -notmatch "Gemini") {
            throw (New-SmokeError 13 ("[SMOKE-DATA] POST /speech/transcribe (audio/wav, no key) answered " + $speechNoKey.Status + " (expected 409 with the no-key reason). Body: " + $speechNoKey.Body))
        }
        Write-Host "[SMOKE-DATA] ok: POST /speech/transcribe with a WAV header answers 409 (no key)"
        if ($speechBadType.Status -ne 415) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] POST /speech/transcribe (text/plain) answered " + $speechBadType.Status + " (expected 415). Body: " + $speechBadType.Body))
        }
        Write-Host "[SMOKE-DATA] ok: POST /speech/transcribe with text/plain answers 415"

        # A damaged component must only show up as "broken": importing keeps working.
        New-Item -ItemType Directory -Force -Path (Join-Path $dataDir "ocr") | Out-Null
        [System.IO.File]::WriteAllBytes((Join-Path (Join-Path $dataDir "ocr") "component.json"), [System.Text.Encoding]::ASCII.GetBytes("}{ not json"))
        Assert-SmokeComponentState $base "broken"
        $brokenDir = Join-Path $dataDir "smoke-brokensrc"
        New-Item -ItemType Directory -Force -Path $brokenDir | Out-Null
        $brokenName = "smoke-broken.txt"
        $brokenPath = Join-Path $brokenDir $brokenName
        [System.IO.File]::WriteAllBytes($brokenPath, [System.Text.Encoding]::ASCII.GetBytes("gamma line`r`n"))
        try {
            $brokenScan = Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/scan") -Method Post -ContentType "application/json" -Body (@{ path = $brokenPath } | ConvertTo-Json -Compress) -TimeoutSec 20
            $brokenBody = @{ source_dir = $brokenScan.source_dir; names = @($brokenName); category_id = $created.id } | ConvertTo-Json -Compress
            $brokenImported = @(Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/") -Method Post -ContentType "application/json" -Body $brokenBody -TimeoutSec 30)
            if ($brokenImported.Count -ne 1 -or $brokenImported[0].error -or $null -eq $brokenImported[0].item_id) {
                throw ("the import failed: " + ($brokenImported | ConvertTo-Json -Compress))
            }
            $brokenRead = Invoke-RestMethod -Uri ($base + $ApiBase + "/items/" + $brokenImported[0].item_id + "/document") -TimeoutSec 20
        } catch {
            throw (New-SmokeError 13 ("[SMOKE-DATA] importing a text document with a damaged component failed: " + $_.Exception.Message))
        }
        $brokenLines = @($brokenRead.lines)
        if ($brokenLines.Count -ne 1 -or $brokenLines[0].text -ne "gamma line") {
            throw (New-SmokeError 13 ("[SMOKE-DATA] the read-back with a damaged component has " + $brokenLines.Count + " lines or a wrong first line"))
        }
        Write-Host "[SMOKE-DATA] ok: text document imported and read back with a damaged component"
    }
    finally {
        Stop-SmokeServer $server
    }
}

function Invoke-Smoke {
    if ($ExePath -eq "" -or $ExpectedVersion -eq "") {
        throw (New-SmokeError 2 "[SMOKE-USAGE] -ExePath and -ExpectedVersion are required")
    }
    if (-not (Test-Path -LiteralPath $ExePath)) {
        throw (New-SmokeError 2 "[SMOKE-USAGE] executable not found: $ExePath")
    }
    $exe = (Resolve-Path -LiteralPath $ExePath).Path
    # The Version stage only reads the bundle, imports the app and prints; it writes nothing. The Server and
    # Component stages each get a throw-away data directory of their own.
    if ($Stage -eq "All" -or $Stage -eq "Version") {
        Test-PackagedContents $exe
        Test-PackagedVersion $exe $ExpectedVersion
    }
    if ($Stage -eq "All" -or $Stage -eq "Server") { Test-PackagedServer $exe $ExpectedVersion $StartupTimeoutSeconds }
    # Not part of All: it downloads the published component.
    if ($Stage -eq "Component") { Test-PackagedComponent $exe $ExpectedVersion $StartupTimeoutSeconds $ComponentTimeoutSeconds }
    return 0
}

function Invoke-SmokeMain {
    $code = 20
    try {
        $result = @(Invoke-Smoke)
        $code = [int]$result[$result.Count - 1]
    } catch {
        $code = 20
        $message = $_.Exception.Message
        if ($_.Exception.Data.Contains("ExitCode")) {
            $code = [int]$_.Exception.Data["ExitCode"]
        } else {
            $message = "[SMOKE-ERROR] " + $message
        }
        Write-Host $message
    }
    return [int]$code
}

# Dot-sourcing (". smoke_windows.ps1") only defines the functions above and runs nothing.
if ($MyInvocation.InvocationName -ne '.') {
    exit (Invoke-SmokeMain)
}
