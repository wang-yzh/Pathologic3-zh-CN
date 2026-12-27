# Offline tests for the opt-in log summary in the local installer. No game or real logs needed.
$ErrorActionPreference = 'Stop'
$installer = Join-Path (Split-Path -Parent $PSScriptRoot) 'Pathologic3-ZH.exe'
if (!(Test-Path -LiteralPath $installer -PathType Leaf)) { throw 'Build the local installer first (build.cmd).' }
$assembly = [Reflection.Assembly]::Load([IO.File]::ReadAllBytes($installer))
$summary = $assembly.GetType('Patch').GetMethod('LogSummary', [Reflection.BindingFlags]'Static,NonPublic')
$log = [IO.Path]::Combine([IO.Path]::GetTempPath(), 'astra-' + [Guid]::NewGuid().ToString('N') + '.log')
function Assert-Summary([string]$Expected, [datetime]$Cutoff = [DateTime]::MinValue) {
    $argsForMethod = [object[]]@($log.PSObject.BaseObject, $Cutoff.PSObject.BaseObject)
    $text = $summary.Invoke($null, $argsForMethod)
    if ($text -notmatch $Expected -or $text -match 'PRIVATE|U\+4E09|The character with Unicode' -or $text.Contains($log)) {
        throw "Unexpected diagnostic summary: $text"
    }
}
Assert-Summary '未找到'
$created = $false
try {
    $stream = [IO.File]::Open($log, 'CreateNew', 'Write', 'None')
    $created = $true
    $stream.Dispose()
    $lines = @(
        'PRIVATE',
        'LocalizationService : Load language : Russian , time : 42 ms',
        'LocalizationService : Load language : English , time : 13 ms',
        'ComputeEnable : InputActionRebindingsWindow',
        'ComputeDisable : InputActionRebindingsWindow',
        'ComputeEnable : InputActionRebindingsWindow'
    )
    foreach ($i in 1..9) {
        $lines += 'The character with Unicode value \u4e0' + $i + ' was not found in the [Chianti-test] font asset'
    }
    $lines += 'The character with Unicode value \u4e01 was not found in the [PRIVATE] font asset'
    [IO.File]::WriteAllLines($log, [string[]]$lines)
    $bytes = [IO.File]::ReadAllBytes($log)
    Assert-Summary '(?s)English（补丁槽）.*改键页打开记录：2 次；缺字警告：10 次（Chianti：9 次）。.*U\+4E08$'
    Assert-Summary '日志早于' ([IO.File]::GetLastWriteTimeUtc($log).AddMinutes(1))
    if ([Convert]::ToBase64String($bytes) -ne [Convert]::ToBase64String([IO.File]::ReadAllBytes($log))) { throw 'Log modified' }
    [IO.File]::WriteAllText($log, 'LocalizationService : Load language : Russian , time : 1 ms')
    Assert-Summary 'Russian（请切到 English）'
    [IO.File]::WriteAllText($log, 'LocalizationService : Load language : PRIVATE , time : 1 ms')
    Assert-Summary '其他（请切到 English）'
    [IO.File]::WriteAllText($log, 'PRIVATE')
    Assert-Summary '(?s)未记录.*缺字警告：0 次'
    $stream = [IO.File]::OpenWrite($log)
    try { $stream.SetLength(16777217) } finally { $stream.Dispose() }
    Assert-Summary '超过 16 MiB'
    'PASS: missing, stale, oversized and synthetic logs; language, rebindings, glyph counts and redaction.'
} finally {
    if ($created) { [IO.File]::Delete($log) }
}
