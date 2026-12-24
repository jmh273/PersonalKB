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
                 GET /source-picker/ must say the Windows file dialog is available (the smoke never sends PUT:
                 that would open a dialog on the desktop). The two scan endpoints take {"paths": [...]}.
                 The health endpoint swallows database errors and still says "ok", so only the
                 create-and-read-back step can catch a bundle whose migrations never ran. The folder check
                 also proves that the default knowledge base location is writable in a frozen bundle.
                 Then, still without the component, it imports "smoke-scan.pdf" (the file next to this script:
                 5 pages, page 1 has a text layer, pages 2-5 are scans). GET /recognition/ must show it as
                 waiting because the component is needed, page 2 must render as a JPEG, a correction saved on
                 page 2 must come back from the page and from the document, and pages 3-5 stay pending. That
                 covers the pdfium native library, migration 0005 and the path without the component.
                 Then the page links (migration 0006): it imports a tiny recording whose two sentences say page 3 and
                 page 2, links "smoke-scan.pdf" to it (two page marks, offset unknown, PDF pages 3 and 2), sets the
                 offset to 2 (the first mark is read back on PDF page 5), pins the second mark to PDF page 1, reads
                 it back with a new GET, changes the offset to 1 and checks 4 and 1.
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
                 hash check, unpack and self test of the pinned release), import "smoke-scan.pdf", wait until it
                 has no recognition state left, read the text of the five pages back, check that page 5 was turned
                 by 90 degrees and that the page number offset is 2, then DELETE the component and check that the
                 folder is gone.
                 With -ComponentZip the download is skipped: the zip is unpacked into the throw-away data
                 directory while the app is running (the manual installation), so neither a pin nor the network
                 is needed. The offset has no endpoint yet, so it is read from the SQLite file of the throw-away
                 data directory with "python" from PATH.
  Stage All    : Version, then Server (default).

  Exit codes (the message always starts with a tag that names the failing part):
    0   ok
    2   [SMOKE-USAGE]    bad arguments, or the exe was not found
    10  [SMOKE-VERSION]  --health-check exited with a non-zero code
    11  [SMOKE-VERSION]  version mismatch (health-check output or health endpoint)
    12  [SMOKE-START]    the server exited early or never became healthy
    13  [SMOKE-DATA]     the file dialog availability check, creating a category, reading it back, its folder, the settings write-and-read-back, the
                        document, concept graph or PDF scan/import/read-back, the scanned PDF without the component,
                        page links, or the conversation and speech route checks failed
    14  [SMOKE-SELFTEST] --self-test exited with a non-zero code or did not print "self-test ok"
    15  [SMOKE-COMPONENT] the component state is not what it should be, or download/install/remove or the
                        recognition of the scanned PDF failed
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
  How long the component download and installation may take (stage Component); the recognition of the
  scanned PDF gets the same limit of its own.
.PARAMETER ComponentZip
  Stage Component only: a component zip to unpack instead of downloading the pinned release.
#>
[CmdletBinding()]
param(
    [string]$ExePath = "",
    [string]$ExpectedVersion = "",
    [ValidateSet("All", "Version", "Server", "Component")][string]$Stage = "All",
    [int]$StartupTimeoutSeconds = 30,
    [int]$ComponentTimeoutSeconds = 600,
    [string]$ComponentZip = ""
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

# The scanned PDF next to this script (made by backend/tools/make_scan_pdf.py). Its expected text as code points,
# one string per line, to keep this file ASCII: page 1 (text layer), then the body lines of pages 2 to 5.
$SmokeScanPdf = "smoke-scan.pdf"
$SmokeScanTextPage = @('5192,7159,6E2C,8A66,7528,7684,81EA,7DE8,8B1B,7FA9', '9019,4E00,9801,6709,6587,5B57,5C64,4E0D,9700,8981,8FA8,8B58', '66F8,67B6,4E0A,653E,8457,4E09,672C,85CD,8272,7B46,8A18,672C', '9031,672B,6574,7406,967D,53F0,8207,5EDA,623F,7684,6536,7D0D')
$SmokeScanPages = @(
    @('7B2C,4E8C,9801,662F,6383,63CF,5716,6C92,6709,9801,78BC', '516C,5712,88E1,7684,6995,6A39,525B,4FEE,526A,5B8C,7562', '4E0B,5348,4E09,9EDE,5716,66F8,9928,8209,8FA6,8AAA,66F8,6D3B,52D5', '8A18,5F97,651C,5E36,6C34,58FA,548C,96E8,5098,51FA,9580', '5E02,5834,7684,9752,83DC,4ECA,5929,7279,5225,65B0,9BAE', '665A,9910,6E96,5099,756A,8304,7092,86CB,8207,6E05,6E6F'),
    @('8173,8E0F,8ECA,4FDD,990A,8981,5148,6AA2,67E5,715E,8ECA', '93C8,689D,4E0A,6CB9,4E4B,5F8C,64E6,6389,591A,9918,90E8,5206', '8F2A,80CE,6C23,58D3,6BCF,5169,9031,91CF,4E00,6B21', '591C,9593,9A0E,4E58,4E00,5B9A,8981,958B,8ECA,71C8', '96E8,5929,904E,5F8C,8A18,5F97,6E05,6F54,8ECA,67B6', '9577,9014,51FA,767C,524D,6E96,5099,5099,7528,5167,80CE'),
    @('967D,53F0,76C6,683D,6BCF,5929,65E9,4E0A,6F86,6C34', '8584,8377,559C,6B61,534A,65E5,7167,7684,4F4D,7F6E', '8FF7,8FED,9999,7684,571F,58E4,8981,6392,6C34,826F,597D', '6625,5929,662F,63DB,76C6,6700,5408,9069,7684,5B63,7BC0', '8449,7247,767C,9EC3,53EF,80FD,662F,6C34,5206,592A,591A', '6536,6210,5F8C,7684,9999,8349,53EF,4EE5,6652,4E7E,4FDD,5B58'),
    @('6A6B,653E,9801,9762,8A18,9304,70D8,7119,6B65,9A5F', '9EB5,7C89,904E,7BE9,4E4B,5F8C,52A0,5165,96DE,86CB', '5976,6CB9,8981,5728,5BA4,6EAB,4E0B,653E,8EDF', '70E4,7BB1,9810,71B1,5230,4E00,767E,516B,5341,5EA6', '6A21,5177,5167,5074,5148,62B9,4E00,5C64,8584,6CB9', '51FA,7210,5F8C,653E,6DBC,518D,812B,6A21,5207,7247', '5BC6,5C01,51B7,85CF,53EF,4EE5,4FDD,5B58,4E09,5929')
)
# OCR may misread a character: a page passes when this many of its expected lines come back exactly.
$SmokeScanMinExactLines = 4
# The reason the API gives when the component is not installed.
$SmokeNeedsComponent = '9700,8981,8FA8,8B58,5143,4EF6'

function ConvertFrom-SmokeCodePoints([string]$Hex) {
    return -join ($Hex.Split(",") | ForEach-Object { [string][char][Convert]::ToInt32($_, 16) })
}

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

function Get-SmokeJson([string]$Uri, [int]$Code, [string]$Tag) {
    # GET that must answer 200; the body is decoded as UTF-8 (see Invoke-SmokeHttp).
    try {
        $response = Invoke-SmokeHttp $Uri "Get" $null $null
    } catch {
        throw (New-SmokeError $Code ("$Tag GET " + $Uri + " failed: " + $_.Exception.Message))
    }
    if ($response.Status -ne 200) {
        throw (New-SmokeError $Code ("$Tag GET " + $Uri + " answered " + $response.Status + " (expected 200). Body: " + $response.Body))
    }
    return $response.Body | ConvertFrom-Json
}

function Import-SmokeScanPdf([string]$Base, [string]$DataDir, $CategoryId, [int]$Code, [string]$Tag) {
    # Copy the scanned PDF into the throw-away data directory, scan it, import it; returns the item id.
    $source = Join-Path $PSScriptRoot $SmokeScanPdf
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
        throw (New-SmokeError 2 ("[SMOKE-USAGE] " + $source + " is missing"))
    }
    $dir = Join-Path $DataDir "smoke-scansrc"
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $path = Join-Path $dir $SmokeScanPdf
    Copy-Item -LiteralPath $source -Destination $path
    try {
        $scan = Invoke-RestMethod -Uri ($Base + $ApiBase + "/imports/documents/scan") -Method Post -ContentType "application/json" -Body (@{ paths = @($path) } | ConvertTo-Json -Compress) -TimeoutSec 20
        $body = @{ source_dir = $scan.source_dir; names = @($SmokeScanPdf); category_id = $CategoryId } | ConvertTo-Json -Compress
        $imported = @(Invoke-RestMethod -Uri ($Base + $ApiBase + "/imports/documents/") -Method Post -ContentType "application/json" -Body $body -TimeoutSec 60)
        if ($imported.Count -ne 1 -or $imported[0].error -or $null -eq $imported[0].item_id) {
            throw ("the import failed: " + ($imported | ConvertTo-Json -Compress))
        }
    } catch {
        throw (New-SmokeError $Code ("$Tag importing " + $SmokeScanPdf + " failed (are pdfium and the database migrations 0005 and 0006 in this bundle?): " + $_.Exception.Message))
    }
    return $imported[0].item_id
}

function Get-SmokePageText($Document, [int]$Page) {
    # The lines of one page of GET /items/{id}/document, whitespace removed.
    return @(@($Document.lines) | Where-Object { $_.page -eq $Page } | ForEach-Object { ([string]$_.text) -replace "\s", "" })
}

function Test-SmokeScanWithoutComponent([string]$Base, [string]$DataDir, $CategoryId) {
    $tag = "[SMOKE-DATA]"
    $id = Import-SmokeScanPdf $Base $DataDir $CategoryId 13 $tag
    $item = $Base + $ApiBase + "/items/" + $id

    # The worker may still report "queued" for a moment before it finds that there is no component.
    $timer = [System.Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        $status = Get-SmokeJson ($Base + $ApiBase + "/recognition/") 13 $tag
        $row = @(@($status.items) | Where-Object { $_.item_id -eq $id })
        if (($row.Count -eq 1 -and $row[0].state -eq "waiting") -or $timer.Elapsed.TotalSeconds -ge 15) { break }
        Start-Sleep -Seconds 1
    }
    $reason = ConvertFrom-SmokeCodePoints $SmokeNeedsComponent
    if ($status.component_ready -ne $false -or $row.Count -ne 1 -or $row[0].state -ne "waiting" -or $row[0].needs_component -ne $true -or $row[0].reason -cne $reason -or $row[0].done -ne 0 -or $row[0].total -ne 4) {
        throw (New-SmokeError 13 ("$tag the scanned PDF is not waiting for the component (expected state waiting, needs_component, 0 of 4). Got: " + ($status | ConvertTo-Json -Depth 4 -Compress)))
    }
    Write-Host "$tag ok: scanned PDF imported, waiting for the component (4 pages)"

    $page = Get-SmokeJson ($item + "/pages/2") 13 $tag
    if ($page.page_count -ne 5 -or $page.state -ne "pending" -or -not $page.image_version) {
        throw (New-SmokeError 13 ("$tag page 2 of the scanned PDF is wrong: " + ($page | ConvertTo-Json -Compress)))
    }
    try {
        $image = Invoke-WebRequest -UseBasicParsing -Uri ($item + "/pages/2/image?v=" + [Uri]::EscapeDataString($page.image_version)) -TimeoutSec 30
    } catch {
        throw (New-SmokeError 13 ("$tag the page image request failed (is pdfium in this bundle?): " + $_.Exception.Message))
    }
    $bytes = $image.RawContentStream.ToArray()
    if ([string]$image.Headers["Content-Type"] -notlike "image/jpeg*" -or $bytes.Length -lt 1000 -or $bytes[0] -ne 0xFF -or $bytes[1] -ne 0xD8 -or $bytes[2] -ne 0xFF) {
        throw (New-SmokeError 13 ("$tag the page image is not a JPEG: " + $image.Headers["Content-Type"] + ", " + $bytes.Length + " bytes"))
    }
    Write-Host "$tag ok: page image is a JPEG"

    $corrected = "smoke corrected line"
    [byte[]]$putBody = [System.Text.Encoding]::ASCII.GetBytes((@{ text = $corrected } | ConvertTo-Json -Compress))
    try {
        $saved = Invoke-SmokeHttp ($item + "/pages/2") "Put" "application/json" $putBody
    } catch {
        throw (New-SmokeError 13 ("$tag saving a page correction failed: " + $_.Exception.Message))
    }
    # Write endpoints are judged by their status code only.
    if ($saved.Status -lt 200 -or $saved.Status -ge 300) {
        throw (New-SmokeError 13 ("$tag saving a page correction answered " + $saved.Status + ". Body: " + $saved.Body))
    }
    $pageBack = Get-SmokeJson ($item + "/pages/2") 13 $tag
    $document = Get-SmokeJson ($item + "/document") 13 $tag
    $second = @(@($document.lines) | Where-Object { $_.page -eq 2 } | ForEach-Object { $_.text })
    if ($pageBack.text -cne $corrected -or $pageBack.edited -ne $true -or $second.Count -ne 1 -or $second[0] -cne $corrected) {
        throw (New-SmokeError 13 ("$tag the page correction was not read back (did migration 0005 run in this bundle?). Page: " + ($pageBack | ConvertTo-Json -Compress)))
    }
    $first = Get-SmokePageText $document 1
    if (-not ($first -ccontains (ConvertFrom-SmokeCodePoints $SmokeScanTextPage[0]))) {
        throw (New-SmokeError 13 "$tag the text layer of page 1 is missing from the document")
    }
    $pending = (@($document.pages) | Where-Object { $_.state -eq "pending" } | ForEach-Object { $_.page }) -join ","
    if ($document.page_count -ne 5 -or $pending -ne "3,4,5") {
        throw (New-SmokeError 13 ("$tag the document reports page_count " + $document.page_count + " and pending pages '" + $pending + "' (expected 5 and 3,4,5)"))
    }
    Write-Host "$tag ok: page correction saved and read back; pages 3-5 still pending"
    return $id
}

function Invoke-SmokeJson([string]$Uri, [string]$Method, [string]$Json, [int]$Expected, [string]$Tag) {
    # A write with a JSON body (ASCII); fails with exit 13 when the status is not the expected one.
    try {
        $response = Invoke-SmokeHttp $Uri $Method "application/json" ([System.Text.Encoding]::ASCII.GetBytes($Json))
    } catch {
        throw (New-SmokeError 13 ("$Tag $Method " + $Uri + " failed: " + $_.Exception.Message))
    }
    if ($response.Status -ne $Expected) {
        throw (New-SmokeError 13 ("$Tag $Method " + $Uri + " answered " + $response.Status + " (expected $Expected; did migration 0006 run in this bundle?). Body: " + $response.Body))
    }
    if ($response.Body) { return $response.Body | ConvertFrom-Json }
}

function Get-SmokePdfPages($Links) {
    return (@($Links.marks) | ForEach-Object { $_.pdf_page }) -join ","
}

function Test-SmokePageLinks([string]$Base, [string]$DataDir, $CategoryId, $PdfId) {
    $tag = "[SMOKE-DATA]"
    # A recording with two sentences, "3<page>" and "2<page>" (U+9801 = page); the script itself stays ASCII.
    $source = Join-Path $DataDir "smoke-linksrc"
    New-Item -ItemType Directory -Force -Path $source | Out-Null
    $prefix = "smoke-link"
    $page = [string][char]0x9801
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllBytes((Join-Path $source ($prefix + ".audio.mp3")), [System.Text.Encoding]::ASCII.GetBytes("ID3smoke"))
    [System.IO.File]::WriteAllText((Join-Path $source ($prefix + ".polished.txt")), "3$page`r`n2$page`r`n", $utf8)
    [System.IO.File]::WriteAllText((Join-Path $source ($prefix + ".polished.srt")), "1`r`n00:00:01,000 --> 00:00:02,000`r`n3$page`r`n`r`n2`r`n00:00:03,000 --> 00:00:04,000`r`n2$page`r`n", $utf8)
    $body = @{ source_dir = $source; prefixes = @($prefix); category_id = $CategoryId } | ConvertTo-Json -Compress
    $imported = @(Invoke-SmokeJson ($Base + $ApiBase + "/imports/") "Post" $body 200 $tag | ForEach-Object { $_ })
    if ($imported.Count -ne 1 -or $imported[0].error -or $null -eq $imported[0].item_id) {
        throw (New-SmokeError 13 ("$tag importing the recording failed: " + ($imported | ConvertTo-Json -Compress)))
    }
    $links = $Base + $ApiBase + "/items/" + $imported[0].item_id + "/page-links"
    $offsetUrl = $Base + $ApiBase + "/items/" + $PdfId + "/page-offset"

    $linked = Invoke-SmokeJson ($links + "/documents") "Post" (@{ document_ids = @($PdfId) } | ConvertTo-Json -Compress) 200 $tag
    $offset = @($linked.documents)[0].offset
    if (@($linked.marks).Count -ne 2 -or $null -ne $offset -or (Get-SmokePdfPages $linked) -ne "3,2") {
        throw (New-SmokeError 13 ("$tag linking must give two marks on PDF pages 3,2 with an unknown offset. Got: " + ($linked | ConvertTo-Json -Depth 4 -Compress)))
    }
    Invoke-SmokeJson $offsetUrl "Put" '{"offset":2}' 204 $tag | Out-Null
    $moved = Get-SmokeJson $links 13 $tag
    if ((Get-SmokePdfPages $moved) -ne "5,4") {
        throw (New-SmokeError 13 ("$tag with offset 2 the PDF pages must be 5,4, got " + (Get-SmokePdfPages $moved)))
    }
    $second = @($moved.marks)[1].id
    Invoke-SmokeJson ($links + "/marks/" + $second) "Patch" '{"pdf_page":1}' 200 $tag | Out-Null
    $pinned = Get-SmokeJson $links 13 $tag
    if ((Get-SmokePdfPages $pinned) -ne "5,1") {
        throw (New-SmokeError 13 ("$tag the chosen page was not read back (expected 5,1), got " + (Get-SmokePdfPages $pinned)))
    }
    Invoke-SmokeJson $offsetUrl "Put" '{"offset":1}' 204 $tag | Out-Null
    $final = Get-SmokeJson $links 13 $tag
    if ((Get-SmokePdfPages $final) -ne "4,1") {
        throw (New-SmokeError 13 ("$tag with offset 1 the PDF pages must be 4,1 (the chosen one stays), got " + (Get-SmokePdfPages $final)))
    }
    Write-Host "$tag ok: recording linked to the PDF, offset and chosen page saved and read back"
}

function Get-SmokePageOffset([string]$DataDir, $ItemId) {
    # No endpoint returns the offset; read the column from the throw-away database.
    $code = "import sqlite3,sys; r=sqlite3.connect(sys.argv[1]).execute('select page_offset from pdf_documents where item_id=?',(int(sys.argv[2]),)).fetchone(); print('none' if r is None or r[0] is None else r[0])"
    try {
        $output = & python -I -c $code (Join-Path $DataDir "personalkb.db") ([string]$ItemId)
    } catch {
        throw (New-SmokeError 15 ("[SMOKE-COMPONENT] cannot run python to read the page offset: " + $_.Exception.Message))
    }
    if ($LASTEXITCODE -ne 0) {
        throw (New-SmokeError 15 "[SMOKE-COMPONENT] python failed while reading the page offset")
    }
    return ($output | Out-String).Trim()
}

function Test-SmokeScanRecognition([string]$Base, [string]$DataDir, [int]$TimeoutSeconds) {
    $tag = "[SMOKE-COMPONENT]"
    try {
        $category = Invoke-RestMethod -Uri ($Base + $ApiBase + "/categories/") -Method Post -ContentType "application/json" -Body (@{ name = "smoke-scan-category" } | ConvertTo-Json -Compress) -TimeoutSec 10
    } catch {
        throw (New-SmokeError 15 ("$tag creating a category failed: " + $_.Exception.Message))
    }
    $id = Import-SmokeScanPdf $Base $DataDir $category.id 15 $tag

    $timer = [System.Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        $status = Get-SmokeJson ($Base + $ApiBase + "/recognition/") 15 $tag
        $row = @(@($status.items) | Where-Object { $_.item_id -eq $id })
        if ($row.Count -eq 0) { break }
        if ($row[0].state -eq "failed" -or $row[0].state -eq "stopped") {
            throw (New-SmokeError 15 ("$tag recognition " + $row[0].state + ": " + $row[0].reason))
        }
        if ($timer.Elapsed.TotalSeconds -ge $TimeoutSeconds) {
            throw (New-SmokeError 15 ("$tag recognition not finished within $TimeoutSeconds seconds (state " + $row[0].state + ", " + $row[0].done + " of " + $row[0].total + "): " + $row[0].reason))
        }
        Start-Sleep -Seconds 1
    }

    $item = $Base + $ApiBase + "/items/" + $id
    $document = Get-SmokeJson ($item + "/document") 15 $tag
    $left = @(@($document.pages) | Where-Object { $null -ne $_ })
    if ($document.page_count -ne 5 -or $left.Count -ne 0) {
        throw (New-SmokeError 15 ("$tag after recognition: page_count " + $document.page_count + ", pages still listed: " + ($left | ConvertTo-Json -Compress)))
    }
    $first = Get-SmokePageText $document 1
    foreach ($hex in $SmokeScanTextPage) {
        if (-not ($first -ccontains (ConvertFrom-SmokeCodePoints $hex))) {
            throw (New-SmokeError 15 "$tag a line of the text layer (page 1) is missing")
        }
    }
    for ($i = 0; $i -lt $SmokeScanPages.Count; $i++) {
        $number = $i + 2
        $lines = Get-SmokePageText $document $number
        $exact = @($SmokeScanPages[$i] | Where-Object { $lines -ccontains (ConvertFrom-SmokeCodePoints $_) }).Count
        if ($exact -lt $SmokeScanMinExactLines) {
            throw (New-SmokeError 15 ("$tag page $number has only $exact of " + $SmokeScanPages[$i].Count + " expected lines (" + $lines.Count + " lines read)"))
        }
        if (@($lines | Where-Object { $_ -match "^\d{1,3}$" }).Count -ne 0) {
            throw (New-SmokeError 15 "$tag the printed page number is still in the text of page $number")
        }
    }
    $sideways = Get-SmokeJson ($item + "/pages/5") 15 $tag
    if ($sideways.rotation -ne 90) {
        throw (New-SmokeError 15 ("$tag page 5 was not turned upright: rotation " + $sideways.rotation + " (expected 90)"))
    }
    $offset = Get-SmokePageOffset $DataDir $id
    if ($offset -ne "2") {
        throw (New-SmokeError 15 ("$tag the page number offset is '" + $offset + "' (expected 2)"))
    }
    Write-Host "$tag ok: scanned PDF recognized and read back (5 pages, page 5 turned, offset 2)"
}

function Test-PackagedComponent([string]$Exe, [string]$Version, [int]$TimeoutSeconds, [int]$InstallTimeoutSeconds, [string]$Zip) {
    $server = Start-SmokeServer $Exe $Version $TimeoutSeconds
    try {
        $base = $server.Base
        $folder = Join-Path $server.DataDir "ocr"
        Assert-SmokeComponentState $base "not_installed"

        if ($Zip -ne "") {
            # Manual installation: unpack next to the data, with the app running.
            try {
                Expand-Archive -LiteralPath $Zip -DestinationPath $server.DataDir
            } catch {
                throw (New-SmokeError 15 ("[SMOKE-COMPONENT] unpacking " + $Zip + " failed: " + $_.Exception.Message))
            }
            Assert-SmokeComponentState $base "installed"
        } else {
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
        }

        Test-SmokeScanRecognition $base $server.DataDir $InstallTimeoutSeconds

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

        # The Windows file dialog must be offered on this machine. GET only: PUT would open a real dialog.
        $picker = Get-SmokeJson ($base + $ApiBase + "/source-picker/") 13 "[SMOKE-DATA]"
        if ($picker.available -ne $true) {
            throw (New-SmokeError 13 ("[SMOKE-DATA] GET /source-picker/ does not report the file dialog as available: " + ($picker | ConvertTo-Json -Compress)))
        }
        Write-Host "[SMOKE-DATA] ok: the file dialog is reported as available"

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

        # Scanned PDF without the component: pdfium, migration 0005, waiting state, page image, correction.
        # It goes before the other document imports: they all need the 0005 tables, and this message names them.
        $scanId = Test-SmokeScanWithoutComponent $base $dataDir $created.id

        # Page links (migration 0006): link a recording to the scanned PDF, write, read back.
        Test-SmokePageLinks $base $dataDir $created.id $scanId

        # Document import: write a tiny ASCII text file, scan it, import it, read it back. The source folder is
        # inside the throw-away data directory but outside the knowledge base folder.
        $docDir = Join-Path $dataDir "smoke-docsrc"
        New-Item -ItemType Directory -Force -Path $docDir | Out-Null
        $docName = "smoke-doc.txt"
        $docPath = Join-Path $docDir $docName
        [System.IO.File]::WriteAllBytes($docPath, [System.Text.Encoding]::ASCII.GetBytes("alpha line`r`n`r`nbeta line`r`n"))
        try {
            $docScan = Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/scan") -Method Post -ContentType "application/json" -Body (@{ paths = @($docPath) } | ConvertTo-Json -Compress) -TimeoutSec 20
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
            $pdfScan = Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/scan") -Method Post -ContentType "application/json" -Body (@{ paths = @($pdfPath) } | ConvertTo-Json -Compress) -TimeoutSec 20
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
            $brokenScan = Invoke-RestMethod -Uri ($base + $ApiBase + "/imports/documents/scan") -Method Post -ContentType "application/json" -Body (@{ paths = @($brokenPath) } | ConvertTo-Json -Compress) -TimeoutSec 20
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
    $zip = ""
    if ($ComponentZip -ne "") {
        if ($Stage -ne "Component" -or -not (Test-Path -LiteralPath $ComponentZip -PathType Leaf)) {
            throw (New-SmokeError 2 "[SMOKE-USAGE] -ComponentZip needs -Stage Component and an existing zip: $ComponentZip")
        }
        $zip = (Resolve-Path -LiteralPath $ComponentZip).Path
    }
    # The Version stage only reads the bundle, imports the app and prints; it writes nothing. The Server and
    # Component stages each get a throw-away data directory of their own.
    if ($Stage -eq "All" -or $Stage -eq "Version") {
        Test-PackagedContents $exe
        Test-PackagedVersion $exe $ExpectedVersion
    }
    if ($Stage -eq "All" -or $Stage -eq "Server") { Test-PackagedServer $exe $ExpectedVersion $StartupTimeoutSeconds }
    # Not part of All: it downloads the published component (or unpacks -ComponentZip).
    if ($Stage -eq "Component") { Test-PackagedComponent $exe $ExpectedVersion $StartupTimeoutSeconds $ComponentTimeoutSeconds $zip }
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
