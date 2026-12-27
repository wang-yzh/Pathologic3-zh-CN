# Offline checks against the local installer, using synthetic labels only.
$ErrorActionPreference = 'Stop'
$installer = Join-Path (Split-Path -Parent $PSScriptRoot) 'Pathologic3-ZH.exe'
$assembly = [Reflection.Assembly]::Load([IO.File]::ReadAllBytes($installer))
$merge = $assembly.GetType('Patch').GetMethod('Merge', [Reflection.BindingFlags]'Static,NonPublic')
$utf = [Text.UTF8Encoding]::new($false)
function Test-Label([string]$Key, [string]$Source, [string]$Target, [bool]$Accept) {
    $raw = $utf.GetBytes("{$Key} TEST $Source`r`n")
    $stream = [IO.MemoryStream]::new($utf.GetBytes("$Key`t测试 $Target`n"))
    $reader = [IO.StreamReader]::new($stream, $utf)
    try {
        $parameters = [object[]]::new(2)
        $parameters[0] = $raw
        $parameters[1] = $reader
        $result = $merge.Invoke($null, $parameters)
        if (!$Accept -or $utf.GetString($result) -cne "{$Key} 测试 $Target`r`n") {
            throw "Unexpected merge: $Key"
        }
    } catch {
        if ($Accept -or $_.Exception.GetBaseException().Message -cne "控制符不匹配：$Key") { throw }
    } finally {
        $reader.Dispose()
    }
}
$cases = @(
    @('Notifications.HintOpenMM.Description', 'UI/Tags', 'UI/Mind', ''),
    @('Prologue.Notifications.Hints.Notification_Hint_Matches.Description', 'Weapon/Match', 'Inventory/UseSelectedSlot', ''),
    @('Prologue.Notifications.Tutorial.Notification_PrototypeFogTutorial_Gamepad_Prologue.Description', 'Movement/Look', 'UI/WeaponSelectorNavigation', '<InputActions/UI/WeaponSelector>')
)
foreach ($case in $cases) {
    $key, $before, $after, $prefix = $case
    $from = $prefix + "<InputActions/$before>"
    $to = $prefix + "<InputActions/$after>"
    Test-Label $key $from $to $true
    Test-Label $key $from $from $false
    Test-Label $key $from ($prefix + '<InputActions/UI/Map>') $false
    Test-Label $key $from $prefix $false
    Test-Label $key $from ($to + $to) $false
    Test-Label ($key + '.other') $from $to $false
    Test-Label ($key + '.other') $from $from $true
    if ($prefix) { Test-Label $key $from ("<InputActions/$after>" + $prefix) $false }
}
'PASS: three scoped corrections; unchanged unrelated actions, missing, wrong, duplicated and reordered tokens.'
