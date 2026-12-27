# Run after build.cmd. No game files or write access needed.
$ErrorActionPreference = 'Stop'
$installer = Join-Path (Split-Path -Parent $PSScriptRoot) 'Pathologic3-ZH.exe'
$assembly = [Reflection.Assembly]::Load([IO.File]::ReadAllBytes($installer))
$method = $assembly.GetType('Patch').GetMethod('RussianVideoTiming', [Reflection.BindingFlags]'Static,NonPublic')
$utf = [Text.UTF8Encoding]::new($false, $true)
function Test-Timing([string]$InputText, [string]$Expected) {
    $params = [object[]]::new(1)
    $params[0] = $utf.GetBytes($InputText)
    try { $result = $method.Invoke($null, $params) }
    catch {
        if ($Expected -or $_.Exception.GetBaseException() -isnot [IO.InvalidDataException]) { throw }
        return
    }
    if (!$Expected -or !$utf.GetString($result).Equals($Expected, [StringComparison]::Ordinal)) {
        throw 'Unexpected video timeline result'
    }
}
$sample = [char]0xfeff + (@(
    '{Videos.English.cutscene_intro_station.Name} stationEN',
    '{Videos.Russian.cutscene_simon2.Name} simonRU',
    '{Voiceover.English.cutscene_simon2.Name} unchanged',
    '{Videos.English.cutscene_simon2.Name} simonEN',
    '{Videos.Russian.cutscene_intro_station.Name} stationRU',
    '{Videos.English.other.Name} unchanged', ''
) -join "`r`n")
Test-Timing $sample ($sample.Replace('stationEN','stationRU').Replace('simonEN','simonRU'))
Test-Timing $sample.Substring(1) ''
Test-Timing $sample.Replace('stationRU','stationEN') ''
Test-Timing $sample.Replace('simonRU','') ''
foreach ($line in $sample.Substring(1).Split("`n")) {
    if (!$line.StartsWith('{Videos.') -or $line.Contains('other.')) { continue }
    Test-Timing ($sample + $line + "`n") ''
    Test-Timing $sample.Replace($line,'') ''
}
'PASS: both video timelines, BOM, untouched voice and unrelated rows, missing/duplicate keys and invalid values'
