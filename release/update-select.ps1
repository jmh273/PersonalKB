<#
.SYNOPSIS
  Pick the Windows release that update.bat installs. Called by update.bat; sits next to it.

.DESCRIPTION
  ASCII-only on purpose: Windows PowerShell 5.1 reads a script without a BOM using the system ANSI
  code page, so any non-ASCII byte here can break parsing. The explanation lives in the
  windows-release skill (references/packaging-pattern.md).

  Rule (never "releases/latest": the newest release of a repo can belong to another product line,
  for example a phone-app release that has no Windows zip):
    1. Candidate = tag matches the SAME regular expression the release workflow uses to validate a tag
       (v<MAJOR>.<MINOR>.<PATCH>, optional - or + suffix), and not a draft, and not a prerelease.
    2. Pick the candidate with the greatest version. The order the API returns releases in is NOT used.
       The three core numbers are compared as integers (1.10.0 is greater than 1.9.0). With equal cores a
       tag without a suffix is greater than one with a suffix; two suffixes compare as ordinal strings.
       This is NOT the full semver precedence (numbers inside a suffix are not compared as numbers and
       build metadata after + is not ignored).
    3. The picked release MUST have an asset named exactly PersonalKB-<tag>-windows-x64.zip.
       If it does not, fail (exit 9). Never fall back to an older release: that could silently
       downgrade, or report "already latest" while a newer release exists.
  Only the first page (per_page=100) of the release list is read.

  Contract with update.bat:
    stdout  exactly one line on success: <tag>#<download url>#<auth flag>
            auth flag 1 = the URL is the API asset endpoint and needs a token; 0 = anonymous download URL.
    stderr  every diagnostic, each starting with "[update]".
    exit    0 ok; 3 query failed (network, HTTP status, unparsable answer); 8 no Windows release in the
            first page; 9 the greatest Windows release has no expected zip; 11 UPDATE_API_BASE not accepted.
    (update.bat itself uses 4-7 for download / extract / missing exe / version mismatch and 10 for a
    missing copy of this file.)

  Inputs (environment): REPO (owner/name, required), GH_TOKEN (optional; otherwise "gh auth token" is tried),
  UPDATE_API_BASE (test hook, see below).

  UPDATE_API_BASE: a test hook so the whole update path can run against a fake API on this machine.
  Only http://127.0.0.1:<port> or http://localhost:<port> is accepted, anything else exits 11 without any
  connection. When it is set, no token is read or sent (not even GH_TOKEN or gh), the auth flag is 0.

  Dot-sourcing this file only defines functions: no output, no network.
#>

$script:TagPattern = '^v[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$'
$script:ExeName = 'PersonalKB'

function New-UpdateError([int]$Code, [string]$Message) {
    $ex = New-Object System.Exception($Message)
    $ex.Data['ExitCode'] = $Code
    return $ex
}

function Split-ReleaseTag([string]$Tag) {
    # Returns @{ Core = @(major, minor, patch) as digit strings; Suffix = '-rc1' or '' } or $null.
    $m = [regex]::Match($Tag, '^v([0-9]+)\.([0-9]+)\.([0-9]+)([-+][0-9A-Za-z.-]+)?$')
    if (-not $m.Success) { return $null }
    return @{ Core = @($m.Groups[1].Value, $m.Groups[2].Value, $m.Groups[3].Value); Suffix = $m.Groups[4].Value }
}

function Compare-Digits([string]$A, [string]$B) {
    # Exact integer comparison of two digit strings of any length (no overflow).
    $a1 = $A.TrimStart('0')
    $b1 = $B.TrimStart('0')
    if ($a1.Length -lt $b1.Length) { return -1 }
    if ($a1.Length -gt $b1.Length) { return 1 }
    return [math]::Sign([string]::CompareOrdinal($a1, $b1))
}

function Compare-ReleaseVersion {
    # -1 / 0 / 1. A tag that does not parse compares as equal to everything (it is filtered out before).
    param([string]$A, [string]$B)
    $pa = Split-ReleaseTag $A
    $pb = Split-ReleaseTag $B
    if ($null -eq $pa -or $null -eq $pb) { return 0 }
    for ($i = 0; $i -lt 3; $i++) {
        $c = Compare-Digits $pa.Core[$i] $pb.Core[$i]
        if ($c -ne 0) { return $c }
    }
    if ([string]::IsNullOrEmpty($pa.Suffix) -and [string]::IsNullOrEmpty($pb.Suffix)) { return 0 }
    if ([string]::IsNullOrEmpty($pa.Suffix)) { return 1 }
    if ([string]::IsNullOrEmpty($pb.Suffix)) { return -1 }
    return [math]::Sign([string]::CompareOrdinal($pa.Suffix, $pb.Suffix))
}

function Sort-ReleasesByVersion {
    # Greatest version first. Equal versions keep the order they came in (stable).
    param([object[]]$Releases)
    $sorted = @()
    foreach ($rel in $Releases) {
        $pos = $sorted.Count
        for ($i = 0; $i -lt $sorted.Count; $i++) {
            if ((Compare-ReleaseVersion ([string]$rel.tag_name) ([string]$sorted[$i].tag_name)) -gt 0) { $pos = $i; break }
        }
        $new = @()
        for ($j = 0; $j -lt $pos; $j++) { $new += $sorted[$j] }
        $new += $rel
        for ($j = $pos; $j -lt $sorted.Count; $j++) { $new += $sorted[$j] }
        $sorted = $new
    }
    return $sorted
}

function Find-ZipAsset {
    param($Release, [string]$ExeName)
    $want = $ExeName + '-' + [string]$Release.tag_name + '-windows-x64.zip'
    foreach ($a in @($Release.assets)) {
        if ($null -eq $a) { continue }
        if ([string]$a.name -ceq $want) { return $a }
    }
    return $null
}

function Select-WindowsRelease {
    # Pure: no network, no environment. Returns @{ Tag; Asset } or throws an exception whose
    # Data['ExitCode'] is 8 or 9.
    param([object[]]$Releases, [string]$ExeName)
    $all = @()
    foreach ($item in $Releases) {
        foreach ($x in @($item)) { if ($null -ne $x) { $all += $x } }
    }
    $cands = @()
    foreach ($rel in $all) {
        $name = [string]$rel.tag_name
        if ($name -cnotmatch $script:TagPattern) { continue }
        if ($rel.draft) { continue }
        if ($rel.prerelease) { continue }
        $cands += $rel
    }
    if ($cands.Count -eq 0) {
        $seen = @()
        foreach ($r in $all) { if ($seen.Count -lt 5) { $seen += [string]$r.tag_name } }
        $seenText = $(if ($seen.Count -gt 0) { $seen -join ', ' } else { '(none)' })
        throw (New-UpdateError 8 ('No Windows release found: looked at ' + $all.Count + ' release(s) on the first page (per_page=100); tags seen (first 5, in the order the API returned them): ' + $seenText + '. A Windows release needs a tag like v<MAJOR>.<MINOR>.<PATCH> (optional - or + suffix), not a draft and not a prerelease, with an asset named ' + $ExeName + '-<tag>-windows-x64.zip.'))
    }
    $sorted = @(Sort-ReleasesByVersion $cands)
    $top = $sorted[0]
    $asset = Find-ZipAsset $top $ExeName
    if ($null -eq $asset) {
        $want = $ExeName + '-' + [string]$top.tag_name + '-windows-x64.zip'
        $have = @()
        foreach ($a in @($top.assets)) { if ($null -ne $a) { $have += [string]$a.name } }
        $haveText = $(if ($have.Count -gt 0) { $have -join ', ' } else { '(none)' })
        throw (New-UpdateError 9 ('The newest Windows release ' + [string]$top.tag_name + ' has no asset named ' + $want + '. Assets found: ' + $haveText + '. update.bat will not fall back to an older release; fix that release or publish a newer one.'))
    }
    return @{ Tag = [string]$top.tag_name; Asset = $asset }
}

function Get-DownloadSpec {
    # Pure: which URL to download and whether the download needs a token.
    param($Asset, [bool]$HasToken, [bool]$Seam)
    if ($HasToken -and -not $Seam) { return @{ Url = [string]$Asset.url; AuthFlag = '1' } }
    return @{ Url = [string]$Asset.browser_download_url; AuthFlag = '0' }
}

function Get-ApiBase {
    $v = $env:UPDATE_API_BASE
    if ([string]::IsNullOrEmpty($v)) { return @{ Base = 'https://api.github.com'; Seam = $false } }
    if ($v -cnotmatch '^http://(127\.0\.0\.1|localhost):[0-9]+$') {
        throw (New-UpdateError 11 ('UPDATE_API_BASE is not accepted: ' + $v + ' . Only http://127.0.0.1:<port> or http://localhost:<port> is allowed (a test hook for a local fake API). Unset it to use GitHub.'))
    }
    return @{ Base = $v; Seam = $true }
}

function Resolve-Token {
    # GH_TOKEN first, then "gh auth token". Returns '' when there is none (anonymous download then).
    $tok = $env:GH_TOKEN
    if (-not $tok) {
        $g = Get-Command gh -ErrorAction SilentlyContinue
        if ($g) { try { $tok = (& gh auth token 2>$null) } catch { $tok = $null } }
    }
    return ($tok | Out-String).Trim()
}

function Get-ReleaseList {
    param([string]$ApiBase, [string]$Repo, [string]$Token)
    $ErrorActionPreference = 'Stop'
    $h = @{ 'User-Agent' = 'personalkb-updater'; 'Accept' = 'application/vnd.github+json' }
    if ($Token) { $h['Authorization'] = 'Bearer ' + $Token }
    $uri = $ApiBase + '/repos/' + $Repo + '/releases?per_page=100'
    try {
        try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
        $raw = @(Invoke-RestMethod -Uri $uri -Headers $h -TimeoutSec 60)
    } catch {
        $status = 0
        $resp = $_.Exception.Response
        if ($resp) { try { $status = [int]$resp.StatusCode } catch { $status = 0 } }
        if ($status -eq 401 -or $status -eq 403) {
            throw (New-UpdateError 3 ('Query failed: HTTP ' + $status + ' - GitHub rejected the token (or it has no access to ' + $Repo + ').'))
        }
        if ($status -eq 404) {
            throw (New-UpdateError 3 ('Query failed: HTTP 404 - the repository ' + $Repo + ' does not exist, or the token cannot see it.'))
        }
        if ($status -gt 0) {
            throw (New-UpdateError 3 ('Query failed: HTTP ' + $status + ' from the releases API.'))
        }
        throw (New-UpdateError 3 ('Query failed: could not reach ' + $ApiBase + ' : ' + $_.Exception.Message))
    }
    # Windows PowerShell 5.1 can hand a JSON array back as ONE object holding the array; flatten it.
    $list = @()
    foreach ($item in $raw) {
        foreach ($x in @($item)) {
            if ($null -eq $x) { continue }
            if ($null -eq $x.PSObject.Properties['tag_name']) {
                throw (New-UpdateError 3 'Query failed: the releases answer could not be parsed (an entry has no tag_name).')
            }
            $list += $x
        }
    }
    return $list
}

function Invoke-SelectMain {
    $apiInfo = Get-ApiBase
    $repo = $env:REPO
    if ([string]::IsNullOrEmpty($repo)) { throw (New-UpdateError 3 'Query failed: REPO is not set (expected owner/name).') }
    $token = ''
    if (-not $apiInfo.Seam) { $token = Resolve-Token }
    $list = @(Get-ReleaseList -ApiBase $apiInfo.Base -Repo $repo -Token $token)
    $sel = Select-WindowsRelease -Releases $list -ExeName $script:ExeName
    $spec = Get-DownloadSpec -Asset $sel.Asset -HasToken ([bool]$token) -Seam ([bool]$apiInfo.Seam)
    return ($sel.Tag + '#' + $spec.Url + '#' + $spec.AuthFlag)
}

if ($MyInvocation.InvocationName -ne '.') {
    $code = 0
    try {
        $line = Invoke-SelectMain
        [Console]::Out.WriteLine($line)
    } catch {
        $code = 3
        try { if ($_.Exception.Data.Contains('ExitCode')) { $code = [int]$_.Exception.Data['ExitCode'] } } catch { }
        [Console]::Error.WriteLine('[update] ERROR: ' + $_.Exception.Message)
    }
    exit $code
}
