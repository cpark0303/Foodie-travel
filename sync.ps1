param(
    [switch]$NoBuild
)

$ErrorActionPreference = "Stop"

function Resolve-Python {
    $candidates = @(
        "$env:LOCALAPPDATA\Python\bin\python.exe",
        (Get-Command py -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
        (Get-Command python -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike "*WindowsApps*" } | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue)
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    return $null
}

Set-Location $PSScriptRoot

Write-Host "[sync] GitHub(origin/main)에서 최신 변경사항을 가져오는 중..." -ForegroundColor Cyan

# Uncommitted tracked changes safeguard
$dirty = git status --porcelain --untracked-files=no
$stashed = $false
if ($dirty) {
    Write-Host "[sync] 아직 커밋되지 않은 변경사항이 있어 임시 보관(stash) 후 동기화합니다..." -ForegroundColor Yellow
    git stash push -m "auto-stash-before-sync" | Out-Null
    $stashed = $true
}

try {
    git pull --rebase origin main
    if ($LASTEXITCODE -ne 0) {
        throw "git pull에 실패했습니다. 네트워크 연결 또는 GitHub 로그인을 확인해주세요."
    }
} finally {
    if ($stashed) {
        Write-Host "[sync] 임시 보관한 로컬 변경사항을 복원합니다..." -ForegroundColor Yellow
        git stash pop | Out-Null
    }
}

if (-not $NoBuild) {
    $py = Resolve-Python
    if ($py) {
        Write-Host "[sync] 정적 사이트 최신화 빌드 중..." -ForegroundColor Cyan
        & $py "$PSScriptRoot\scripts\build.py"
    } else {
        Write-Host "[sync] Python을 찾지 못해 로컬 빌드는 건너뛰었습니다 (파일 동기화는 완료됨)." -ForegroundColor Yellow
    }
}

Write-Host "[sync] 완료! 데스크탑·노트북·GitHub가 모두 최신 상태입니다." -ForegroundColor Green
