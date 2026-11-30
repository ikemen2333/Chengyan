$ErrorActionPreference='Stop'
$projectRoot=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$installedKey='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{7495DC4D-1854-4F7F-A1D9-21D966A6F50C}_is1'
if(Test-Path -LiteralPath $installedKey){
    Write-Output 'An installed edition is registered. Its installer manages desktop and Start shortcuts; rerun the installer to repair them.'
    return
}
$target=Join-Path $projectRoot 'app\Chengyan.exe'
if(-not (Test-Path -LiteralPath $target)){throw 'Build/deploy app\Chengyan.exe first.'}
$displayName=([string][char]0x6F84)+[char]0x8A00
$desktop=[Environment]::GetFolderPath('Desktop')
$shell=New-Object -ComObject WScript.Shell
$path=Join-Path $desktop ($displayName+'.lnk')
if(Test-Path -LiteralPath $path){
    if($shell.CreateShortcut($path).TargetPath -ne $target){throw 'An unrelated application uses this shortcut name.'}
}
$link=$shell.CreateShortcut($path); $link.TargetPath=$target
$link.WorkingDirectory=Join-Path $projectRoot 'app'; $link.IconLocation=$target+',0'
$link.Description=$displayName+' - offline conversations'; $link.WindowStyle=1; $link.Save()
$oldTarget=Join-Path $projectRoot 'app\LineTutor.exe'
foreach($old in Get-ChildItem -LiteralPath $desktop -Filter 'LineTutor*.lnk'){
    if($shell.CreateShortcut($old.FullName).TargetPath -eq $oldTarget){
        $backup=[IO.Path]::GetFullPath((Join-Path $projectRoot 'build\LineTutor-old-shortcut.lnk'))
        if(-not $backup.StartsWith($projectRoot+'\build\')){throw 'Invalid backup path'}
        Copy-Item -LiteralPath $old.FullName -Destination $backup -Force
        Remove-Item -LiteralPath $old.FullName
    }
}
Write-Output $path
