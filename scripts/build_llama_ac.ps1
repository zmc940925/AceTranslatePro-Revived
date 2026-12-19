# build_llama_ac.ps1
# 重建带 b10290 ABI 兼容层的 llama.dll（基于官方 llama.cpp b13489）
#
# 用法：
#   .\build_llama_ac.ps1
#   .\build_llama_ac.ps1 -WorkDir D:\build\llama-ac -OutDir .\prebuilt -NewTag b13489
#
# 前置：Python 3、Visual Studio 2022 Build Tools（含 C++ 工作负载）
# 说明：不需要 CUDA Toolkit —— ggml-cuda.dll 是独立动态库，用官方 release 包里的即可。

[CmdletBinding()]
param(
    [string]$WorkDir = (Join-Path (Split-Path $PSScriptRoot -Parent) 'build\llama-ac'),
    [string]$OutDir  = (Join-Path (Split-Path $PSScriptRoot -Parent) 'prebuilt'),
    [string]$NewTag  = 'b13489',
    [int]$Jobs       = 0,
    [switch]$ForceDownload
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent
$patchPy  = Join-Path $repoRoot 'patches\patch_ac.py'

function Step($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }

# ---------------------------------------------------------------- 0. 前置检查
Step "检查前置条件"
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { throw "未找到 python，请先安装 Python 3 并加入 PATH" }
Write-Host "python : $py"
Write-Host "workdir: $WorkDir"

if ($Jobs -le 0) { $Jobs = [Math]::Max(2, [Environment]::ProcessorCount - 4) }

# ---------------------------------------------------------------- 1. 下载源码
$srcDir = Join-Path $WorkDir "llama.cpp-$NewTag"
if ($ForceDownload -or -not (Test-Path (Join-Path $srcDir 'include\llama.h'))) {
    Step "下载 llama.cpp $NewTag 源码"
    New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
    $zip = Join-Path $WorkDir "$NewTag.zip"
    if (-not (Test-Path $zip)) {
        $url = "https://github.com/ggml-org/llama.cpp/archive/refs/tags/$NewTag.zip"
        Write-Host "GET $url"
        Invoke-WebRequest $url -OutFile $zip -UseBasicParsing
    }
    Write-Host ("解压 {0:N1} MB ..." -f ((Get-Item $zip).Length / 1MB))
    Expand-Archive -LiteralPath $zip -DestinationPath $WorkDir -Force
    if (-not (Test-Path (Join-Path $srcDir 'include\llama.h'))) {
        throw "解压后未找到 $srcDir\include\llama.h"
    }
} else {
    Write-Host "已存在源码，跳过下载：$srcDir"
}

# ---------------------------------------------------------------- 2. 打补丁
Step "注入 ABI 兼容层"
if (Test-Path (Join-Path $srcDir 'src\ac_abi_compat.cpp')) {
    Write-Host "检测到已打过补丁，跳过（如需重打请重新解压源码）"
} else {
    & $py $patchPy --root $srcDir
    if ($LASTEXITCODE -ne 0) { throw "patch_ac.py 执行失败" }
}
foreach ($f in 'src\ac_abi_compat.cpp', 'src\ac_abi_compat.def') {
    if (-not (Test-Path (Join-Path $srcDir $f))) { throw "补丁不完整，缺少 $f" }
}

# ---------------------------------------------------------------- 3. 定位工具链
Step "定位 MSVC 工具链"
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vcvars = $null
if (Test-Path $vswhere) {
    $vs = & $vswhere -latest -products * `
        -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
        -property installationPath
    if ($vs) { $vcvars = Join-Path $vs 'VC\Auxiliary\Build\vcvars64.bat' }
}
if (-not $vcvars -or -not (Test-Path $vcvars)) {
    foreach ($p in 'C:\BuildTools\VC\Auxiliary\Build\vcvars64.bat',
                   'C:\Program Files\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat',
                   'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat') {
        if (Test-Path $p) { $vcvars = $p; break }
    }
}
if (-not $vcvars) {
    throw "未找到 vcvars64.bat。请安装 VS 2022 Build Tools（含 VCTools 工作负载）"
}
Write-Host "vcvars : $vcvars"

# ---------------------------------------------------------------- 4. 构建
$buildDir = Join-Path $srcDir 'build_cpu'
if (Test-Path $buildDir) {
    if (-not (Test-Path (Join-Path $buildDir 'CMakeCache.txt'))) {
        Remove-Item $buildDir -Recurse -Force
    } else {
        $gen = (Select-String -Path (Join-Path $buildDir 'CMakeCache.txt') `
                -Pattern '^CMAKE_GENERATOR:INTERNAL=(.+)$').Matches.Groups[1].Value
        if ($gen -and $gen -ne 'Ninja') {
            Write-Host "检测到旧的生成器 '$gen'，删除以改用 Ninja"
            Remove-Item $buildDir -Recurse -Force
        }
    }
}

Step "配置 CMake（Ninja / Release / 仅 llama 目标）"
$cmakeArgs = @(
    '-S', $srcDir, '-B', $buildDir, '-G', 'Ninja',
    '-DCMAKE_BUILD_TYPE=Release',
    '-DBUILD_SHARED_LIBS=ON',
    '-DGGML_CUDA=OFF',
    '-DGGML_NATIVE=OFF',
    '-DLLAMA_BUILD_TESTS=OFF',
    '-DLLAMA_BUILD_EXAMPLES=OFF',
    '-DLLAMA_BUILD_TOOLS=OFF',
    '-DLLAMA_BUILD_SERVER=OFF'
)
$cmd = 'call "{0}" >nul && cmake {1}' -f $vcvars, ($cmakeArgs -join ' ')
$out = cmd /c $cmd 2>&1
$out | Select-Object -Last 15 | ForEach-Object { Write-Host "  $_" }
if ($out -match 'CMake Error|Does not match the generator') {
    throw "CMake 配置失败，请检查上方输出"
}

Step "编译 llama 目标（-$Jobs 并行）"
$cmd = 'call "{0}" >nul && cmake --build "{1}" --target llama -- -j {2}' -f $vcvars, $buildDir, $Jobs
$out = cmd /c $cmd 2>&1
$out | Select-Object -Last 25 | ForEach-Object { Write-Host "  $_" }
if ($LASTEXITCODE -ne 0) { throw "编译失败，请检查上方输出" }

# ---------------------------------------------------------------- 5. 收集产物
Step "收集产物"
$candidates = @(
    (Join-Path $buildDir 'bin\llama.dll'),
    (Join-Path $buildDir 'src\Release\llama.dll'),
    (Join-Path $buildDir 'src\llama.dll')
)
$dll = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $dll) {
    $dll = Get-ChildItem $buildDir -Recurse -Filter 'llama.dll' -File |
           Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $dll) { throw "未找到编译产物 llama.dll" }

New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
$dest = Join-Path $OutDir "llama-$NewTag-abi.dll"
Copy-Item $dll $dest -Force
$hash = (Get-FileHash $dest -Algorithm SHA256).Hash

Write-Host ""
Write-Host "完成：$dest" -ForegroundColor Green
Write-Host ("大小：{0:N2} MB" -f ((Get-Item $dest).Length / 1MB))
Write-Host "SHA256：$hash"
Write-Host ""
Write-Host "部署：把该文件改名为 llama.dll，覆盖到 AceTranslatePro 程序目录，"
Write-Host "      并确认同目录有官方 $NewTag 的 ggml**.dll 与 libomp.dll。" -ForegroundColor Yellow
