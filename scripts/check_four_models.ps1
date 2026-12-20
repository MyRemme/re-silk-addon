param(
    [string]$Blender = 'D:\3D\Blender\blender-5.2.2-windows-x64\blender.exe',
    [ValidateSet('CYCLES')][string[]]$Engines = @('CYCLES'),
    [string]$Package,
    [switch]$Closeups,
    [switch]$TearSequence,
    [switch]$ReuseExisting,
    [string]$Run = (Get-Date -Format 'yyyyMMdd-HHmmss')
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/check_blender_startup.ps1"
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root '测试模型/丝袜测试-1.blend'
$box = Join-Path $root "handoff_assets/four/$Run"
if (Test-Path -LiteralPath $box) { throw "Choose a fresh run name. $box exists" }
if (!(Test-Path -LiteralPath $source -PathType Leaf)) { throw "Missing test project $source" }
New-Item -ItemType Directory -Path $box | Out-Null
$hash = (Get-FileHash -LiteralPath $source).Hash
$oldResources = $env:BLENDER_USER_RESOURCES
$oldPackage = $env:RE_SILK_PACKAGE_DIR
$oldTemp, $oldTmp, $oldTmpDir = $env:TEMP, $env:TMP, $env:TMPDIR
$oldCudaCache, $oldOptixCache = $env:CUDA_CACHE_PATH, $env:OPTIX_CACHE_PATH
try {
    & "$PSScriptRoot/set_gpu_cache.ps1"
    $env:TEMP = (New-Item -ItemType Directory -Path "$box/tmp").FullName
    $env:TMP = $env:TMPDIR = $env:TEMP
    $env:BLENDER_USER_RESOURCES = (New-Item -ItemType Directory -Path "$box/probe").FullName
    & $Blender --version *> "$box/startup.log"
    if ($LASTEXITCODE -ne 0 -or !(Select-String -LiteralPath "$box/startup.log" -Pattern '^Blender 5\.2\.' -Quiet)) {
        throw "Blender 5.2 startup check failed. See $box/startup.log"
    }
    Test-SilkBackgroundStartup $Blender $box '5.2'
    if (!$Package) {
        $Package = Join-Path $box 'pkg'
        python "$PSScriptRoot/build_release.py" --out-dir $Package *> "$box/build.log"
        if ($LASTEXITCODE -ne 0) { throw "Package build failed. See $box/build.log" }
    }
    $env:RE_SILK_PACKAGE_DIR = (Resolve-Path -LiteralPath $Package).Path
    foreach ($engine in $Engines) {
        $dir = Join-Path $box $engine
        $env:BLENDER_USER_RESOURCES = (New-Item -ItemType Directory "$dir/profile").FullName
        $options = @()
        if (!$ReuseExisting) { $options += '--fresh' }
        if ($Closeups -or $TearSequence) { $options += '--close' }
        if ($TearSequence -and $engine -eq 'CYCLES') { $options += '--sequence' }
        & $Blender -b --factory-startup --disable-autoexec --offline-mode -t 4 --python-exit-code 1 $source -P "$PSScriptRoot/check_four_models.py" -- $dir $engine @options *> "$dir/test.log"
        if ($LASTEXITCODE -ne 0 -or !(Select-String -LiteralPath "$dir/test.log" -SimpleMatch "PASS FOUR $engine" -Quiet) -or
            (Select-String -LiteralPath "$dir/test.log" -Pattern 'uses too many attributes|gpu.shader.*ERROR|RE tear geometry update failed' -Quiet)) {
            throw "$engine failed. See $dir/test.log"
        }
        Assert-SilkBlenderLog "$dir/test.log"
        if (Select-String -LiteralPath "$dir/test.log" -SimpleMatch 'unresolved evaluated foot clearance' -Quiet) {
            Write-Warning "Foot clearance needs review. See $dir/test.log"
        }
        Write-Output "PASS FOUR $engine $dir"
    }
    python "$PSScriptRoot/report_four_models.py" $box
    if ($LASTEXITCODE -ne 0) { throw "Review page generation failed in $box" }
    Write-Output "Review $box/review.html"
} finally {
    $env:CUDA_CACHE_PATH, $env:OPTIX_CACHE_PATH = $oldCudaCache, $oldOptixCache
    $env:TEMP, $env:TMP, $env:TMPDIR = $oldTemp, $oldTmp, $oldTmpDir
    $env:BLENDER_USER_RESOURCES = $oldResources
    $env:RE_SILK_PACKAGE_DIR = $oldPackage
    if ((Get-FileHash -LiteralPath $source).Hash -ne $hash) { throw "Source file changed during test" }
}
