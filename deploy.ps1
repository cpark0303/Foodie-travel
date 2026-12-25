param(
    [string]$Message = "",
    [switch]$SkipInbox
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
    throw "Python 실행 파일을 찾을 수 없습니다. Python 3.10+ 설치를 확인해주세요."
}

Set-Location $PSScriptRoot
$py = Resolve-Python

# 1. Pull latest changes from GitHub first to avoid desktop/laptop conflicts
Write-Host "[deploy] 1/4 GitHub 최신 내용 먼저 동기화 중..." -ForegroundColor Cyan
git pull --rebase origin main
if ($LASTEXITCODE -ne 0) {
    throw "git pull 실패: 네트워크 또는 충돌 상태를 확인해주세요."
}

# 2. Process inbox if date/topic subfolders or root memo/images exist
if (-not $SkipInbox) {
    $inboxFiles = Get-ChildItem "$PSScriptRoot\inbox" -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -notin @("README.md", "memo.example.txt") }
    $inboxDirs = Get-ChildItem "$PSScriptRoot\inbox" -Directory -ErrorAction SilentlyContinue |
        Where-Object { -not $_.Name.StartsWith("_") -and -not $_.Name.StartsWith(".") }
    if ($inboxFiles -or $inboxDirs) {
        Write-Host "[deploy] 2/4 inbox/ 폴더의 사진(1200px WebP 80%)과 memo.txt를 새 글로 변환 중..." -ForegroundColor Cyan
        & $py "$PSScriptRoot\scripts\publish_inbox.py"
        if ($LASTEXITCODE -ne 0) { throw "inbox 발행 실패" }
    } else {
        Write-Host "[deploy] 2/4 inbox/에 새 파일이 없어 정적 사이트만 빌드합니다..." -ForegroundColor Cyan
        & $py "$PSScriptRoot\scripts\build.py"
        if ($LASTEXITCODE -ne 0) { throw "빌드 실패" }
    }
} else {
    Write-Host "[deploy] 2/4 정적 사이트 빌드 중..." -ForegroundColor Cyan
    & $py "$PSScriptRoot\scripts\build.py"
    if ($LASTEXITCODE -ne 0) { throw "빌드 실패" }
}

# 3. Commit any changes
$changes = git status --porcelain
if (-not $changes) {
    Write-Host "[deploy] 새로 커밋할 변경사항이 없습니다. 이미 최신 상태입니다!" -ForegroundColor Green
    exit 0
}

if (-not $Message) {
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm"
    $Message = "Update blog posts ($stamp)"
}

Write-Host "[deploy] 3/4 변경사항 커밋 중: $Message" -ForegroundColor Cyan
git add -A
git commit -m $Message
if ($LASTEXITCODE -ne 0) { throw "git commit 실패" }

# 4. Push to GitHub -> Cloudflare Pages auto-deploy + sync for other PC
Write-Host "[deploy] 4/4 GitHub 푸시 및 Cloudflare Pages 자동 배포 트리거 중..." -ForegroundColor Cyan
git push origin main
if ($LASTEXITCODE -ne 0) { throw "git push 실패" }

Write-Host "[deploy] 완료! 약 20~30초 뒤 https://foodie-travel.pages.dev/ 에 자동 반영됩니다." -ForegroundColor Green
