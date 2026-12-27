@echo off
setlocal
pushd "%~dp0"
"%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ /out:Pathologic3-ZH.exe /resource:translations\English.tsv,English /resource:translations\English_Dialogs.tsv,English_Dialogs /resource:translations\English_Subtitles.tsv,English_Subtitles /resource:translations\video-ru.sha256,VideoRuHash /resource:translations\lookups.map,Lookups Installer.cs
set result=%errorlevel%
popd
exit /b %result%
