# Run before starting Blender. Only this process and its children inherit the paths.
# Setting OPTIX_CACHE_PATH does not enable the OptiX render backend.
$ErrorActionPreference = 'Stop'
$cacheRoot = Join-Path (Split-Path -Parent $PSScriptRoot) '.cache'
$cudaPath = Join-Path $cacheRoot 'CUDA'
$optixPath = Join-Path $cacheRoot 'OptiX'
foreach ($path in @($cacheRoot, $cudaPath, $optixPath)) {
    $directory = [System.IO.Directory]::CreateDirectory($path)
    if ($directory.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
        throw "Expected a local project cache directory, found a link at $path"
    }
}
$env:CUDA_CACHE_PATH = $cudaPath
$env:OPTIX_CACHE_PATH = $optixPath
Write-Verbose "CUDA_CACHE_PATH=$cudaPath OPTIX_CACHE_PATH=$optixPath" -Verbose
