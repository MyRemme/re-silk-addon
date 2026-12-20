param(
 [string[]]$Versions=@('3.6.0','4.0.2','4.1.1','4.2.0','4.3.2','4.4.3','4.5.17','5.0.1','5.1.2','5.2.2','5.3.1'),
 [string]$Batch=('compat-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-'),
 [string]$Package='pkg17',
 [string]$BlenderRoot='D:\3D\Blender',
 [switch]$StartupOnly
)
$ErrorActionPreference='Stop'
. "$PSScriptRoot/check_blender_startup.ps1"
$PSNativeCommandUseErrorActionPreference=$false
$project=Split-Path -Parent $PSScriptRoot
$root=Join-Path $project 'handoff_assets/renders/v24_rework/dance52'
$BlenderRoot=(Resolve-Path -LiteralPath $BlenderRoot).Path
$env:RE_ORIGINAL_VMD='1'
$env:RE_SILK_PACKAGE_DIR=Join-Path "$root/original" $Package
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='2'
$env:PYTHONUTF8='1'
# Blender 4.0 compares this variable to "ARM" before parsing command line options.
if ([string]::IsNullOrWhiteSpace($env:PROCESSOR_IDENTIFIER)) {
    $env:PROCESSOR_IDENTIFIER=(Get-ItemProperty -LiteralPath 'HKLM:\HARDWARE\DESCRIPTION\System\CentralProcessor\0' -Name Identifier).Identifier
}
if ([string]::IsNullOrWhiteSpace($env:PROCESSOR_IDENTIFIER)) {throw "Missing processor identifier"}
# Child processes inherit the launcher's Windows error mode. Keep diagnostics
# in the batch folder and stop on the first failed start, even with empty logs.
if (-not ('SilkBatch.ErrorMode' -as [type])) {
    Add-Type -Namespace SilkBatch -Name ErrorMode -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern uint GetErrorMode();
[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern uint SetErrorMode(uint mode);
'@
}
function Assert-SilkBatchResult([string]$step, [int]$code, [string]$marker) {
    $log=Join-Path $box "$step.log"
    $statusFile = Join-Path $box "$step.status"
    Set-Content $statusFile $(if ($code -ne 0) { $code } else { 1 })
    if ($code -ne 0 -or !(Select-String -SimpleMatch $marker -LiteralPath $log -Quiet)) {
        $message="Blender $v $step failed (0x{0:X8}), expected '$marker'. See $log" -f $code
        Add-Content -LiteralPath $log -Value $message
        throw $message
    }
    if ($step -eq 'startup') { Test-SilkBackgroundStartup $bin $box $v }
    else { Assert-SilkBlenderLog $log }
    Set-Content $statusFile 0
    Write-Output "$step $v passed"
}
$oldMode=[SilkBatch.ErrorMode]::GetErrorMode()
$oldTemp, $oldTmp, $oldTmpDir = $env:TEMP, $env:TMP, $env:TMPDIR
$oldCudaCache, $oldOptixCache = $env:CUDA_CACHE_PATH, $env:OPTIX_CACHE_PATH
try {
& "$PSScriptRoot/set_gpu_cache.ps1"
[void][SilkBatch.ErrorMode]::SetErrorMode($oldMode -bor 3)
foreach($v in $Versions){
    $name="blender-$v-windows-x64"
    $bin=Join-Path $BlenderRoot "$name/blender.exe"
    if(!(Test-Path -LiteralPath $bin -PathType Leaf)){throw "Missing Blender $v at $bin"}
    $run="$Batch$v"
    $box=Join-Path $root $run
    if(Test-Path $box){throw "use a new batch for $v"}
    New-Item $box -ItemType Directory|Out-Null
    $env:TEMP=(New-Item (Join-Path $box 'tmp') -ItemType Directory).FullName
    $env:TMP=$env:TEMP
    $env:TMPDIR=$env:TEMP
    $env:BLENDER_USER_RESOURCES=$box
    $env:BLENDER_USER_CONFIG=Join-Path $box 'config'
    $env:BLENDER_USER_SCRIPTS=Join-Path $box 'scripts'
    $env:BLENDER_USER_EXTENSIONS=Join-Path $box 'extensions'
    $opts=@('-b','--factory-startup','--disable-autoexec','-t','2','--python-exit-code','1')
    if([version]$v -ge [version]'4.2.0'){$opts+='--offline-mode'}
    $opts+='-P'
    & $bin --version *> "$box/startup.log"
    Assert-SilkBatchResult startup $LASTEXITCODE "Blender $v"
    if($StartupOnly){continue}
    & $bin @opts "$PSScriptRoot/check_install.py" -- "dance52/$run" *> "$box/install.log"
    Assert-SilkBatchResult install $LASTEXITCODE 'PASS INSTALL'
    & $bin @opts "$PSScriptRoot/check_pmx52.py" -- $run 0 compat $Package fit 1 14 17 88 227 *> "$box/motion.log"
    Assert-SilkBatchResult motion $LASTEXITCODE 'PASS COMPAT'
}
} finally {
    $env:CUDA_CACHE_PATH, $env:OPTIX_CACHE_PATH = $oldCudaCache, $oldOptixCache
    $env:TEMP, $env:TMP, $env:TMPDIR = $oldTemp, $oldTmp, $oldTmpDir
    [void][SilkBatch.ErrorMode]::SetErrorMode($oldMode)
}

