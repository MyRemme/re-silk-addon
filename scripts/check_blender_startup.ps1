# Dot-source from the test runners after creating a fresh batch directory.
function Assert-SilkBlenderLog([string]$Path) {
    $failure = Select-String -LiteralPath $Path -Pattern 'tempdir_session_create|Unable to delete file|Unable to remove directory' -List
    if ($failure) { throw "Blender temporary directory error. See $Path at line $($failure.LineNumber)" }
    if (!(Select-String -LiteralPath $Path -Pattern '^Blender quit\s*$' -Quiet)) {
        throw "Blender did not exit normally. See $Path"
    }
}

function Test-SilkBackgroundStartup([string]$Binary, [string]$Directory, [string]$Version) {
    $log = Join-Path $Directory 'background.log'
    $options = @('-b','--factory-startup','--disable-autoexec','-t','2','--python-exit-code','1')
    if ([version]$Version -ge [version]'4.2') { $options += '--offline-mode' }
    $probe = @'
import bpy, os
from pathlib import Path
root = Path(os.environ['TMPDIR']).resolve()
assert bpy.app.background and bpy.app.tempdir and Path(bpy.app.tempdir).resolve().is_relative_to(root)
print('READY', bpy.app.version_string, bpy.app.tempdir, flush=True)
'@
    & $Binary @options --python-expr $probe *> $log
    if ($LASTEXITCODE -ne 0 -or !(Select-String -LiteralPath $log -SimpleMatch "READY $Version" -Quiet)) {
        throw "Blender $Version background startup failed. See $log"
    }
    Assert-SilkBlenderLog $log
}
