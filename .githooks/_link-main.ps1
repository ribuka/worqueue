# Link a worktree to the main worktree, so that every worktree reads and writes the same task data
# and runs with the same local settings:
# - data/ becomes a junction to the main worktree's data/.
# - config/settings.local.toml becomes a symbolic link to the main worktree's config/settings.local.toml.
# Each link is made in its own try, so that one failing still makes the other.
# Failures only print a warning: the checkout itself must not fail because of this.
$ErrorActionPreference = 'Stop'

try {
    $commonGit = git rev-parse --path-format=absolute --git-common-dir
    $primaryRoot = [System.IO.Path]::GetFullPath((Split-Path $commonGit -Parent))
    $worktreeRoot = [System.IO.Path]::GetFullPath((git rev-parse --show-toplevel))
}
catch {
    Write-Warning "[link-main] Could not find the main worktree: $_"
    exit 0
}

# PowerShell compares strings case-insensitively, which matches Windows paths.
if ($worktreeRoot.TrimEnd('\') -eq $primaryRoot.TrimEnd('\')) {
    exit 0
}

# Get-Item also finds a dangling link, which Test-Path does not.
function Test-Exists([string]$Path) {
    return [bool](Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue)
}

try {
    $target = Join-Path $primaryRoot 'data'
    $link = Join-Path $worktreeRoot 'data'
    if (-not (Test-Exists $link)) {
        # Create data/ in the main worktree first, so that a worktree never gets its own data/.
        if (-not (Test-Path -LiteralPath $target -PathType Container)) {
            New-Item -ItemType Directory -Path $target | Out-Null
        }
        # A junction (not a symbolic link) needs neither Developer Mode nor administrator rights.
        New-Item -ItemType Junction -Path $link -Target $target | Out-Null
        Write-Host "[link-main] Linked $link -> $target"
    }
}
catch {
    Write-Warning "[link-main] Could not link data/ to the main worktree: $_"
}

try {
    $target = Join-Path $primaryRoot 'config\settings.local.toml'
    $link = Join-Path $worktreeRoot 'config\settings.local.toml'
    if (-not (Test-Exists $link)) {
        $folder = Split-Path $link -Parent
        if (-not (Test-Path -LiteralPath $folder -PathType Container)) {
            New-Item -ItemType Directory -Path $folder | Out-Null
        }
        # The link is made even when the main worktree has no settings.local.toml yet: creating it there later
        # makes it work. A symbolic link to a file needs Developer Mode or administrator rights.
        New-Item -ItemType SymbolicLink -Path $link -Target $target | Out-Null
        Write-Host "[link-main] Linked $link -> $target"
    }
}
catch {
    Write-Warning "[link-main] Could not link config/settings.local.toml to the main worktree: $_"
}
exit 0
