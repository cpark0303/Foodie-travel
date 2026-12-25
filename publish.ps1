param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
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

$py = Resolve-Python
& $py "$PSScriptRoot\scripts\publish_inbox.py" @ExtraArgs
