# Run after build.cmd. Only the public translation files and local build are read.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$assembly = [Reflection.Assembly]::Load([IO.File]::ReadAllBytes((Join-Path $root 'Pathologic3-ZH.exe')))
$method = $assembly.GetType('Patch').GetMethod('AddLookups', [Reflection.BindingFlags]'Static,NonPublic')
$utf = [Text.UTF8Encoding]::new($false, $true)
$map = [IO.File]::ReadAllLines((Join-Path $root 'translations\lookups.map'), $utf)
$translations = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
foreach ($row in [IO.File]::ReadAllLines((Join-Path $root 'translations\English.tsv'), $utf)) {
    $key, $value = $row.Split("`t")
    $translations.Add($key, $value)
}
$original = [Text.StringBuilder]::new()
$extra = [Text.StringBuilder]::new()
[void]$original.Append([char]0xfeff)
foreach ($row in $map) {
    $dst, $src = $row.Split("`t")
    if (!$translations.ContainsKey($src) -or $translations.ContainsKey($dst)) { throw "Unexpected key: $dst" }
    [void]$original.Append("{$src} $($translations[$src])`r`n")
    [void]$extra.Append("{$dst} $($translations[$src])`r`n")
}
if ($map.Count -ne 25) { throw 'Unexpected mapping count' }
function Test-Lookup([string]$Sample, [bool]$Valid) {
    $params = [object[]]::new(1)
    $params[0] = $utf.GetBytes($Sample)
    try { $result = $method.Invoke($null, $params) }
    catch {
        if ($Valid -or $_.Exception.GetBaseException() -isnot [IO.InvalidDataException]) { throw }
        return
    }
    if (!$Valid -or !$utf.GetString($result).Equals(($Sample + $extra.ToString()), [StringComparison]::Ordinal)) {
        throw 'Unexpected lookup result'
    }
}
$sample = $original.ToString()
Test-Lookup $sample $true
Test-Lookup $sample.Substring(1) $false
Test-Lookup $sample.TrimEnd() $false
foreach ($row in $map) {
    $dst, $src = $row.Split("`t")
    Test-Lookup ($sample + "{$dst} TEST`r`n") $false
    Test-Lookup $sample.Replace("{$src}","{$src.missing}") $false
    Test-Lookup $sample.Replace("{$src} $($translations[$src])", "{$src} TEST") $false
}
'PASS: 25 exact lookups; rejected missing BOM, bad ending, collisions and missing or untranslated sources'
