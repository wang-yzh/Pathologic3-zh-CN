# Read-only troubleshooting for the current checkout. No Steam, Unity or network calls.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true,Position=0)][string]$Game,
    [switch]$CheckLog
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $Game 'Pathologic3_Data'
$loc = Join-Path $root 'StreamingAssets\Localizations'
$translations = Join-Path (Split-Path -Parent $PSScriptRoot) 'translations'
$states = @()
function Read-State([string]$File,[string]$Original,[string]$Translated) {
    if (!(Test-Path -LiteralPath $File -PathType Leaf)) { return '缺失' }
    $hash = (Get-FileHash -LiteralPath $File -Algorithm SHA256 -ErrorAction Stop).Hash
    if ($hash -eq $Translated) { return '当前补丁' }
    if ($hash -eq $Original) { return '原版' }
    return '不匹配'
}
try {
    foreach ($name in 'English','English_Dialogs','English_Subtitles','sharedassets0.assets') {
        if ($name -eq 'sharedassets0.assets') {
            $path = Join-Path $root $name
            $original = '11228b43404d583b20830f81beb0f43e9c5ad40b4803038a9c4e939ca4f55d40'
            $target = '167cf6b8b5705c1ff22f7a2e1a1e4e4677ee6575dcd82c2ffb137c2dfe4fe719'
        } else {
            $path = Join-Path $loc ($name + '.txt')
            $tsv = Join-Path $translations ($name + '.tsv')
            $original,$target = (Get-Content -LiteralPath $tsv -Encoding UTF8 -TotalCount 1).Split("`t")
        }
        $state = Read-State $path $original $target
        if ($name -eq 'English_Subtitles') {
            $ru = (Get-Content -LiteralPath (Join-Path $translations 'video-ru.sha256') -Raw).Trim()
            if ($ru -notmatch '^[0-9a-f]{64}$') { throw 'Invalid subtitle digest' }
            if ($state -eq '当前补丁') { '过场时码：英配（车站开场、西蒙的信）。' }
            elseif ($state -eq '不匹配' -and (Read-State $path $original $ru) -eq '当前补丁') {
                $state = '当前补丁'
                '过场时码：俄配（车站开场、西蒙的信）。'
            }
        }
        if ($name -eq 'sharedassets0.assets' -and $state -eq '当前补丁') {
            '思绪与浮字主字库：Noto Sans SC（游戏内置）。'
        }
        $states += $state
        $backup = $path + '.astra-' + $original.Substring(0,12) + '.bak'
        $bak = Read-State $backup $original ''
        if ($bak -eq '缺失' -and $state -eq '原版') { $bak = '尚无需备份' }
        '{0}：{1}；备份：{2}' -f (Split-Path -Leaf $path),$state,$bak
        if ($name -eq 'English' -and $state -eq '当前补丁') {
            $rows = Get-Content -LiteralPath $path -Encoding UTF8
            $controls = @($rows -cmatch '^\{UI\.ControlsInfo\.[^}]+\} .*?[一-龥]').Count
            $hints = @($rows -cmatch '<InputActions/[^>]+>').Count
            $keys = @($rows -cmatch '<Key>').Count
            $map = Get-Content -LiteralPath (Join-Path $translations 'lookups.map') -Encoding UTF8
            $values = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
            foreach ($row in $rows) {
                if ($row -cmatch '^\{([^}]+)\} (.*)$') { $values.Add($Matches[1], $Matches[2]) }
            }
            $found = 0
            foreach ($pair in $map) {
                $dst,$src = $pair.Split("`t")
                if ($values[$dst] -cmatch '[一-龥]' -and $values[$dst] -ceq $values[$src]) { $found++ }
            }
            "补充文本引用：$found/$($map.Count)"
            "操作说明：$controls/63；动态提示：$hints/102；通用键位提示：$keys/7"
        }
    }
    $count = @($states -eq '当前补丁').Count
    "与本份源码的补丁一致：$count/4。旧版或其他改动也会显示为不匹配。"
} catch {
    '检查未完成。请核对游戏目录、源码是否完整、文件是否可读。'
    return
}
if ($CheckLog) {
    $dir = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) '..\LocalLow\Ice-Pick Lodge\Pathologic 3'
    foreach ($file in 'Player.log','Player-prev.log') {
        try {
            $log = Join-Path $dir $file
            if (!(Test-Path -LiteralPath $log -PathType Leaf)) { "${file}：未找到"; continue }
            $date = (Get-Item -LiteralPath $log).LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss')
            $codes = @(Select-String -LiteralPath $log -Encoding UTF8 -Pattern 'The character with Unicode value \\u([0-9A-Fa-f]{4,8}) was not found in the .*?font asset' | ForEach-Object {
                'U+' + $_.Matches[0].Groups[1].Value.ToUpperInvariant()
            })
            $sample = ($codes | Sort-Object -Unique | Select-Object -First 8) -join ' '
            "${file}（$date）：匹配缺字警告 $($codes.Count) 次。$sample"
        } catch { "${file}：无法读取" }
    }
    '日志可能早于本补丁。未匹配警告不代表游戏画面正常。'
}
'只读检查，不修改文件。若出现缺字或英文，请附上版本、场景和局部截图，勿上传完整日志。'
