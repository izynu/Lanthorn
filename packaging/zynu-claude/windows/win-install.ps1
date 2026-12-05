<#
.SYNOPSIS
  Install zynu-claude on Windows.

.DESCRIPTION
  Installs the `zynu-claude` command, its bundled Python translation proxy and
  the background updater under %USERPROFILE%\.local\bin.

  It mirrors the behaviour of install.sh on Linux/macOS rather than its code:
  dry-run, backups, content-comparison, a state file so uninstall only removes
  what it installed and left unmodified, and never rewriting a user's shell
  profile beyond the PATH entry.

  Run windows\win-install.bat, which shims to this file.

.PARAMETER Force
  Overwrite files you have hand-edited (a backup is still taken).

.PARAMETER DryRun
  Print every action and change nothing.

.PARAMETER Uninstall
  Remove what this installer created. Your cached provider keys are never
  removed.

.PARAMETER Help
  Show this help.

.EXAMPLE
  .\win-install.bat -DryRun
  .\win-install.bat
  .\win-install.bat -Uninstall
#>

[CmdletBinding()]
param(
  [switch]$Force,
  [switch]$DryRun,
  [switch]$Uninstall,
  [switch]$Help
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

# --- where we are ------------------------------------------------------------
# The repo is one level up from windows\. Everything installed is copied out of
# there, so a fresh clone plus this script is all that is needed.
$SrcDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$WinDir = Join-Path $SrcDir 'windows'

# --- output ------------------------------------------------------------------
$script:PrereqFailed = $false

function Write-Say  { param([string]$m) Write-Host "==> $m" -ForegroundColor Cyan }
function Write-Ok   { param([string]$m) Write-Host "[+] $m" -ForegroundColor Green }
function Write-Warn { param([string]$m) Write-Host "[!] $m" -ForegroundColor Yellow }
function Write-Err  { param([string]$m) Write-Host "[x] $m" -ForegroundColor Red }

# A dry run reports what is missing but never reports a failed install: nothing
# was attempted, so a non-zero exit would be misleading.
function Set-PrereqFailed {
  if (-not $DryRun) { $script:PrereqFailed = $true }
}

# Every mutation goes through Invoke-Step, so -DryRun is honest.
function Invoke-Step {
  param([string]$Description, [scriptblock]$Action)
  if ($DryRun) {
    Write-Host "    would: $Description"
    return
  }
  & $Action
}

# --- paths -------------------------------------------------------------------
$BinDir     = Join-Path $env:USERPROFILE '.local\bin'
$StateDir   = Join-Path $env:USERPROFILE '.local\share\zynu-claude'
$StateFile  = Join-Path $StateDir 'installed.json'
$BackupRoot = Join-Path $StateDir 'backups'
$Stamp      = Get-Date -Format 'yyyyMMdd-HHmmss'
$BackupDir  = Join-Path $BackupRoot $Stamp
$UpdateConf = Join-Path $StateDir 'update.json'

# --- helpers -----------------------------------------------------------------

function Get-FileHashString {
  param([string]$Path)
  if (-not (Test-Path -LiteralPath $Path)) { return '' }
  return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
}

function Read-State {
  if (-not (Test-Path -LiteralPath $StateFile)) { return @() }
  try {
    # -Encoding UTF8 must match the writer: Set-Content -Encoding UTF8 emits a
    # BOM on 5.1, and reading that back under the ANSI default puts three junk
    # characters in front of the JSON, which ConvertFrom-Json then rejects.
    $raw = Get-Content -LiteralPath $StateFile -Raw -Encoding UTF8
    if ([string]::IsNullOrWhiteSpace($raw)) { return @() }
    # Drop anything that is not an entry before returning it. This script runs
    # under Set-StrictMode -Version 2.0, where reading a property that does not
    # exist is a FATAL PropertyNotFoundStrict error rather than $null. So one
    # entry without `path` - a file from an older revision, a hand-edited one,
    # a stray null - aborts the whole install the moment a caller touches
    # .path, which is exactly the failure this guards against. The state file
    # only tells -Uninstall what it may safely delete; nothing in it is worth
    # failing an install over.
    return @(@(ConvertFrom-Json $raw) | Where-Object { $_ -and $_.PSObject.Properties['path'] })
  } catch {
    Write-Warn "state file unreadable, treating as empty: $StateFile"
    return @()
  }
}

function Add-State {
  param([string]$Path, [string]$Hash, [string]$Scope)
  if ($DryRun) { return }
  New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
  # Drop any prior row for this path before appending. Without this the state
  # file grows a duplicate per install, and the next reader keys on the FIRST
  # row - so from the third install of a version-bumped file onward the file is
  # judged user-modified and silently stops updating. install.sh's recorded_hash
  # makes the same last-match choice for the same reason.
  $entries = @(Read-State | Where-Object { $_.path -ne $Path })
  $entries += [pscustomobject]@{ path = $Path; sha256 = $Hash; scope = $Scope }
  ($entries | ConvertTo-Json -Depth 4) | Set-Content -LiteralPath $StateFile -Encoding UTF8
}

function Test-FileIsOurs {
  param([string]$Path)
  # Last match, not first: Add-State keeps one row per path, but an older state
  # file may still hold duplicates, and the newest is the one that describes the
  # file on disk now.
  $entry = @(Read-State) | Where-Object { $_.path -eq $Path } | Select-Object -Last 1
  if (-not $entry) { return $false }
  # Read sha256 defensively: under Set-StrictMode 2.0 a missing property is a
  # fatal error, and a truncated or hand-edited entry must read as "not ours"
  # rather than abort the install.
  $have = $entry.PSObject.Properties['sha256']
  if (-not $have) { return $false }
  return ((Get-FileHashString -Path $Path) -eq $have.Value)
}

function Backup-IfExists {
  param([string]$Path)
  if (-not (Test-Path -LiteralPath $Path)) { return }
  $safe = ($Path -replace '^[A-Za-z]:', '') -replace '[\\/:]', '_'
  $dest = Join-Path $BackupDir $safe
  Write-Say "backing up $Path -> $dest"
  Invoke-Step "mkdir $BackupDir" { New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null }
  Invoke-Step "copy $Path -> $dest" { Copy-Item -LiteralPath $Path -Destination $dest -Force }
}

# --- file installation -------------------------------------------------------

# Install-File <src> <dest> <scope>
function Install-File {
  param([string]$Src, [string]$Dest, [string]$Scope)

  if (-not (Test-Path -LiteralPath $Src)) {
    Write-Err "missing source file: $Src"
    return $false
  }

  if (Test-Path -LiteralPath $Dest) {
    if ((Get-FileHashString -Path $Src) -eq (Get-FileHashString -Path $Dest)) {
      Write-Say "unchanged: $Dest"
      return $true
    }
    if (-not $Force -and -not (Test-FileIsOurs -Path $Dest)) {
      Write-Warn "you have modified this file - leaving it alone: $Dest"
      Write-Warn "  re-run with -Force to overwrite (a backup is still taken)"
      return $false
    }
  }

  Backup-IfExists -Path $Dest
  Write-Say "installing $Dest"
  Invoke-Step "copy $Src -> $Dest" {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Dest) | Out-Null
    Copy-Item -LiteralPath $Src -Destination $Dest -Force
  }
  Add-State -Path $Dest -Hash (Get-FileHashString -Path $Src) -Scope $Scope
  return $true
}

# --- auto-update -------------------------------------------------------------

# Record where this checkout lives and which branch it tracks, so the wrapper's
# background updater can fast-forward it. Auto-update is only enabled when the
# source really is a git checkout on a named branch; an unpacked archive has
# nothing to pull from.
#
# Rewritten on every install - this is bookkeeping, not user data.
function Write-UpdateConf {
  $repo = ''
  $branch = ''
  $enabled = $false

  if (Test-Path -LiteralPath (Join-Path $SrcDir '.git')) {
    if (Get-Command git -ErrorAction SilentlyContinue) {
      $repo = $SrcDir
      $branch = (& git -C $SrcDir symbolic-ref --quiet --short HEAD 2>$null)
      if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrEmpty($branch)) {
        $enabled = $true
      } else {
        $branch = ''
      }
    }
  }

  if ($enabled) {
    Write-Say "auto-update: tracking origin/$branch in $repo"
  } else {
    Write-Say "auto-update: disabled (source is not a git checkout on a branch)"
  }

  Invoke-Step "mkdir $StateDir" { New-Item -ItemType Directory -Force -Path $StateDir | Out-Null }
  if ($DryRun) {
    Write-Host "    would write $UpdateConf (auto-update=$enabled, branch=$branch)"
    return
  }

  $obj = [pscustomobject]@{
    autoUpdate = $enabled
    repoDir    = $repo
    branch     = $branch
  }
  $obj | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath $UpdateConf -Encoding UTF8
}

# --- prerequisites -----------------------------------------------------------

function Get-PythonCmd {
  foreach ($name in @('python', 'py')) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    try {
      $v = [string](& $cmd.Source -c 'import sys;print(sys.version_info[0],sys.version_info[1])' 2>$null)
      if ($v -match '^3\s+(\d+)') {
        if ([int]$Matches[1] -ge 10) { return $cmd.Source }
      }
    } catch { continue }
  }
  return $null
}

# Prompt only when there is a human to answer. A redirected stdin (CI, piped
# install) would make Read-Host throw, so report the command instead.
function Confirm-Install {
  param([string]$Name, [string]$Command)
  # A dry run must not install anything, so the prompt never appears - the
  # command is printed for the user to run themselves afterwards.
  if ($DryRun) {
    Write-Warn "$Name not found. Would install with:"
    Write-Warn "  $Command"
    return $false
  }
  if ([Console]::IsInputRedirected) {
    Write-Warn "$Name not found. Install with:"
    Write-Warn "  $Command"
    return $false
  }
  Write-Warn "$Name not found. Install now?"
  Write-Host "      $Command"
  $reply = Read-Host "      [y/N]"
  return ($reply -match '^[yY]')
}

function Test-Prereqs {
  # Python is required for the Numes translation proxy, which is mandatory for
  # the CLI. Checked first because everything else depends on it and the fix is
  # a single winget command.
  $python = Get-PythonCmd
  if ($python) {
    Write-Say "found python: $python"
  } else {
    Write-Warn "python 3.8+ not found (required for the translation proxy)."
    if ((Get-Command winget -ErrorAction SilentlyContinue) -and
        (Confirm-Install 'Python' 'winget install Python.Python.3.12')) {
      Write-Say "running: winget install Python.Python.3.12"
      try { winget install --id Python.Python.3.12 -e --source winget } catch {
        Write-Warn "python install failed - continuing."
      }
      $python = Get-PythonCmd
      if ($python) { Write-Ok "python installed." } else { Set-PrereqFailed }
    } else {
      Write-Warn "install Python 3.8+ from https://python.org, then re-run."
      Set-PrereqFailed
    }
  }

  if (Get-Command claude -ErrorAction SilentlyContinue) {
    Write-Say "found claude: $((Get-Command claude).Source)"
  } else {
    Write-Warn "claude not found on PATH."
    # Anthropic's own native Windows installer. No Node, no admin, no WSL. It
    # installs to %USERPROFILE%\.local\bin and may not refresh this session's
    # PATH, which is why the wrapper also checks that location directly.
    if (Confirm-Install 'Claude Code' 'irm https://claude.ai/install.ps1 | iex') {
      Write-Say "running: irm https://claude.ai/install.ps1 | iex"
      try {
        Invoke-Expression (Invoke-RestMethod -Uri 'https://claude.ai/install.ps1')
        Write-Ok "Claude Code installed."
      } catch {
        Write-Warn "Claude Code install failed - continuing."
        Set-PrereqFailed
      }
      if (-not (Get-Command claude -ErrorAction SilentlyContinue) -and
          (Test-Path -LiteralPath (Join-Path $BinDir 'claude.exe'))) {
        Write-Warn "claude landed in $BinDir but is not on PATH in this session yet."
      }
    } else {
      Write-Warn "skipped Claude Code."
      Set-PrereqFailed
    }
  }
}

# --- PATH --------------------------------------------------------------------

function Add-UserPath {
  param([string]$Dir)

  $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
  if ($null -eq $userPath) { $userPath = '' }

  $parts = @($userPath -split ';' | Where-Object { $_ -ne '' })
  if ($parts -contains $Dir) {
    Write-Say "$Dir is already on the user PATH"
  } else {
    Write-Say "persisting PATH for future sessions: $Dir"
    $joined = (@($parts) + $Dir) -join ';'
    Invoke-Step "append $Dir to the user PATH" {
      [Environment]::SetEnvironmentVariable('Path', $joined, 'User')
    }
  }

  # The script is a subprocess, so it cannot change the PATH of the shell that
  # launched it - the one the user actually types into.
  $sessionParts = @($env:Path -split ';' | Where-Object { $_ -ne '' })
  if ($sessionParts -notcontains $Dir) {
    $env:Path = "$Dir;$env:Path"
    Write-Say "$Dir added to PATH for this run"

    # ...but the user's shell is untouched, and it is the one that matters when
    # they type `zynu-claude`. Say so, or they will meet "not recognized" with
    # nothing explaining it.
    Write-Warn "$Dir is not on PATH in THIS window."
    Write-Warn "For this window, run:"
    Write-Warn "    `$env:Path = `"$Dir;`$env:Path`""
    Write-Warn "A new terminal will pick it up on its own."
  }
}

# --- advisory conflict checks (warn only - never mutate) ---------------------

function Test-Conflicts {
  $profilePaths = @(
    (Join-Path $env:USERPROFILE 'Documents\WindowsPowerShell\Microsoft.PowerShell_profile.ps1'),
    (Join-Path $env:USERPROFILE 'Documents\PowerShell\Microsoft.PowerShell_profile.ps1')
  )
  foreach ($p in $profilePaths) {
    if (-not (Test-Path -LiteralPath $p)) { continue }
    if (-not (Select-String -LiteralPath $p -Pattern 'ANTHROPIC_' -Quiet)) { continue }
    Write-Warn "$p sets ANTHROPIC_* - plain 'claude' uses that provider."
    Write-Warn "'zynu-claude' overrides it for its own process only."
  }

  # Claude Code applies a settings.json "env" block AFTER inheriting the process
  # environment, so it would silently win over the wrapper.
  $s = Join-Path $env:USERPROFILE '.claude\settings.json'
  if (Test-Path -LiteralPath $s) {
    try {
      $d = Get-Content -LiteralPath $s -Raw | ConvertFrom-Json
      $names = @($d.PSObject.Properties.Name)
      if ($names -contains 'env') {
        $keys = @($d.env.PSObject.Properties.Name | Where-Object { $_ -like 'ANTHROPIC_*' })
        if ($keys.Count -gt 0) {
          Write-Warn "$s sets ANTHROPIC_* in its `"env`" block; that WINS over zynu-claude:"
          foreach ($k in $keys) { Write-Warn "      $k" }
        }
      }
    } catch { }
  }
}

# --- uninstall ---------------------------------------------------------------

function Invoke-Uninstall {
  Write-Say "uninstalling zynu-claude"

  foreach ($e in @(Read-State)) {
    if (-not (Test-Path -LiteralPath $e.path)) { Write-Say "already gone: $($e.path)"; continue }
    if (Test-FileIsOurs -Path $e.path) {
      Write-Say "removing $($e.path)"
      Invoke-Step "remove $($e.path)" { Remove-Item -LiteralPath $e.path -Force }
    } else {
      Write-Warn "modified since install - leaving: $($e.path)"
      Write-Warn "  backup from install time is under $BackupRoot"
    }
  }

  # Never touch user data. The provider keys the wrapper caches under $StateDir
  # are the user's own and stay put.
  if (Test-Path -LiteralPath $StateDir) {
    Write-Say "keeping your cached provider keys in $StateDir (delete them yourself if you want)"
  }

  # Auto-update bookkeeping goes: a later wrapper from a fresh install must not
  # inherit a stale checkout path.
  if (Test-Path -LiteralPath $UpdateConf) {
    Write-Say "removing $UpdateConf"
    Invoke-Step "remove $UpdateConf" { Remove-Item -LiteralPath $UpdateConf -Force }
  }

  Invoke-Step "remove $StateFile" { Remove-Item -LiteralPath $StateFile -Force -ErrorAction SilentlyContinue }
  Write-Ok "uninstalled."
}

# --- main --------------------------------------------------------------------

if ($Help) {
  Get-Help $PSCommandPath -Detailed
  exit 0
}

# Refuse to run on non-Windows rather than half-working. $IsWindows only exists
# on PowerShell 6+, so on 5.1 assume Windows (that is where it ships).
$onWindows = $true
if ($PSVersionTable.PSVersion.Major -ge 6) { $onWindows = $IsWindows }
if (-not $onWindows) {
  Write-Err "this installer is for Windows. On Linux/macOS use ./install.sh."
  exit 2
}

if ($Uninstall) {
  Invoke-Uninstall
  exit 0
}

Write-Say "zynu-claude installer (Windows)"
Write-Say "source:  $SrcDir"
Write-Say "target:  $BinDir"
if ($DryRun) { Write-Warn "DRY RUN - nothing will be changed" }

Test-Prereqs

Write-Say "installing the CLI"
Install-File -Src (Join-Path $WinDir 'zynu-claude.cmd')    -Dest (Join-Path $BinDir 'zynu-claude.cmd')    -Scope 'cli' | Out-Null
Install-File -Src (Join-Path $WinDir 'zynu-claude.ps1')    -Dest (Join-Path $BinDir 'zynu-claude.ps1')    -Scope 'cli' | Out-Null
# Numes speaks OpenAI Chat Completions; Claude Code speaks Anthropic Messages.
# This stdlib-only Python proxy is the translation layer, installed beside the
# wrapper so it is found without a PATH lookup.
Install-File -Src (Join-Path $SrcDir 'scripts\zynu-claude-proxy') -Dest (Join-Path $BinDir 'zynu-claude-proxy.py') -Scope 'cli' | Out-Null
Install-File -Src (Join-Path $WinDir 'zynu-claude-update.ps1') -Dest (Join-Path $BinDir 'zynu-claude-update.ps1') -Scope 'cli' | Out-Null
Install-File -Src (Join-Path $WinDir 'zynu-claude-update.cmd') -Dest (Join-Path $BinDir 'zynu-claude-update.cmd') -Scope 'cli' | Out-Null
Write-UpdateConf

Add-UserPath -Dir $BinDir
Test-Conflicts

Write-Host ''
if ($script:PrereqFailed) {
  Write-Warn "install incomplete - missing prerequisites (see above)."
}
Write-Ok "done. Try:  zynu-claude --version"

Write-Host ''
Write-Say "zynu-claude routes to Numes (https://api.numes.ai)."
Write-Say "  Run zynu-claude and it will ask for a Numes API key once, then save it"
Write-Say "  to $StateDir\numes.key. Create one at"
Write-Say "  https://numes.ai/dashboard/keys."
Write-Say "  A local Python proxy translates Anthropic Messages to Numes'"
Write-Say "  OpenAI-compatible API. It starts per session and listens on loopback."
Write-Say "  The provider menu is on the bash wrapper; on Windows this command"
Write-Say "  routes to Numes. Set ZYNU_CLAUDE_BASE_URL to point it elsewhere."

if ($script:PrereqFailed) { exit 1 }
exit 0
