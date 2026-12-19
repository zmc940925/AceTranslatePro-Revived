# download_models.ps1
# 一键下载 AceTranslatePro 所需全部模型（约 4.4 GB，20 个文件）
#
# 用法：
#   .\download_models.ps1 -TargetDir "D:\FY\AceTranslatePro_v1.1.0_win64_gpu (1)"
#   .\download_models.ps1 -TargetDir . -Source mirror      # 强制用国内镜像
#   .\download_models.ps1 -TargetDir . -Include translation,summary,VLM
#   .\download_models.ps1 -TargetDir . -SkipExisting       # 跳过已完整的文件
#
# 说明：
#   - 默认 auto：先探测 huggingface.co 是否可达，不通自动切到 hf-mirror.com
#   - 使用 curl.exe 下载，支持断点续传（中断后重跑即续传）
#   - 下载完成后逐文件校验字节数，不符会明确报出来
#   - models/ASR/am.mvn 不在原作者的模型仓库里，单独从 SenseVoiceSmall 取

[CmdletBinding()]
param(
    [string]$TargetDir = '.',
    [ValidateSet('auto', 'mirror', 'official')]
    [string]$Source = 'auto',
    [string[]]$Include,
    [switch]$SkipExisting
)

$ErrorActionPreference = 'Stop'

# ---------------------------------------------------------------- 文件清单
# P = 仓库内路径（同时是本地相对路径）  S = 精确字节数
# R = 仓库；省略则为 tianclll/AceTranslatePro-models      F = 仓库内文件名（当与 P 不同时）
$FILES = @(
    @{ P = 'models/translation/Hy-MT2-1.8B-Q4_K_M.gguf';                 S = 1133080448 }
    @{ P = 'models/summary/qwen2.5-1.5b-instruct-q3_k_m.gguf';           S = 924455968  }
    @{ P = 'models/VLM/PaddleOCR-VL-1.6-GGUF.gguf';                      S = 935769056  }
    @{ P = 'models/VLM/PaddleOCR-VL-1.6-GGUF-mmproj.gguf';               S = 881770560  }
    @{ P = 'models/ASR/model_quant.onnx';                                S = 241216270  }
    @{ P = 'models/ASR/tokens.json';                                     S = 352064     }
    @{ P = 'models/ASR/am.mvn';                                          S = 11203; R = 'FunAudioLLM/SenseVoiceSmall'; F = 'am.mvn' }
    @{ P = 'models/layout/pp_doclayoutv2.onnx';                          S = 213969660  }
    @{ P = 'models/orientation/rapid_orientation.onnx';                  S = 6783084    }
    @{ P = 'models/uvdoc/UVDoc_grid.onnx';                               S = 31684089   }
    @{ P = 'models/ocr/ppocrv6_dict.txt';                                S = 74947      }
    @{ P = 'models/ocr/ppocrv6_tiny_dict.txt';                           S = 27156      }
    @{ P = 'models/ocr/tiny/det/det.onnx';                               S = 1780590    }
    @{ P = 'models/ocr/tiny/rec/rec.onnx';                               S = 4462639    }
    @{ P = 'models/ocr/tiny/cls/cls.onnx';                               S = 582663     }
    @{ P = 'models/ocr/small/det/det.onnx';                              S = 9880512    }
    @{ P = 'models/ocr/small/rec/rec.onnx';                              S = 21159378   }
    @{ P = 'models/ocr/medium/det/det.onnx';                             S = 62032837   }
    @{ P = 'models/ocr/medium/rec/rec.onnx';                             S = 76554979   }
    @{ P = 'models/ocr/medium/cls/cls.onnx';                             S = 131        }
)

$TOTAL = ($FILES | Measure-Object -Property S -Sum).Sum

# ---------------------------------------------------------------- 前置检查
$curl = (Get-Command curl.exe -ErrorAction SilentlyContinue).Source
if (-not $curl) { throw "未找到 curl.exe（Windows 10 1803 及以上自带）" }

$TargetDir = (Resolve-Path -LiteralPath $TargetDir).Path
Write-Host "目标目录：$TargetDir"
Write-Host ("待下载 ：{0} 个文件，共 {1:N2} GB" -f $FILES.Count, ($TOTAL / 1GB))

# ---------------------------------------------------------------- 选源
function Test-Base([string]$b) {
    $code = & curl.exe -s -m 6 -o NUL -w '%{http_code}' "$b/api/models/tianclll/AceTranslatePro-models" 2>$null
    return ($code -eq '200')
}

switch ($Source) {
    'mirror'   { $base = 'https://hf-mirror.com' }
    'official' { $base = 'https://huggingface.co' }
    'auto' {
        Write-Host "探测 huggingface.co 连通性 ..." -NoNewline
        if (Test-Base 'https://huggingface.co') {
            $base = 'https://huggingface.co'; Write-Host " 可达"
        } else {
            $base = 'https://hf-mirror.com'; Write-Host " 不可达，改用 hf-mirror.com"
        }
    }
}
Write-Host "下载源 ：$base"

# ---------------------------------------------------------------- 过滤
if ($Include) {
    $FILES = $FILES | Where-Object {
        $p = $_.P
        $Include | Where-Object { $p -like "*$_*" } | Select-Object -First 1
    }
    if (-not $FILES) { throw "Include 未匹配任何文件" }
    Write-Host ("已筛选：{0} 个文件" -f $FILES.Count)
}

# ---------------------------------------------------------------- 下载
$ok = 0; $fail = @(); $skip = 0
$sw = [Diagnostics.Stopwatch]::StartNew()

for ($i = 0; $i -lt $FILES.Count; $i++) {
    $f    = $FILES[$i]
    $dest = Join-Path $TargetDir $f.P
    $dir  = Split-Path $dest -Parent
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }

    Write-Host ""
    Write-Host ("[{0}/{1}] {2}  ({3:N1} MB)" -f ($i + 1), $FILES.Count, $f.P, ($f.S / 1MB)) `
        -ForegroundColor Cyan

    if (Test-Path $dest) {
        $have = (Get-Item $dest).Length
        if ($have -eq $f.S) {
            Write-Host "  已完整，跳过" -ForegroundColor DarkGray
            $skip++; continue
        }
        if ($SkipExisting) {
            Write-Host ("  已存在但不完整（{0:N1} MB），按 -SkipExisting 跳过" -f ($have / 1MB)) -ForegroundColor Yellow
            $skip++; continue
        }
        Write-Host ("  已存在 {0:N1} MB，尝试续传" -f ($have / 1MB)) -ForegroundColor DarkGray
    }

    $repo = if ($f.R) { $f.R } else { 'tianclll/AceTranslatePro-models' }
    $name = if ($f.F) { $f.F } else { $f.P }
    $url  = "$base/$repo/resolve/main/$name"

    & curl.exe -L --fail --retry 5 --retry-delay 3 --retry-all-errors `
        -C - -o "$dest" --progress-bar $url
    if ($LASTEXITCODE -ne 0) {
        # 续传失败（服务器不支持 Range 或文件已完整）时，从头再试一次
        Write-Host "  续传失败，重新下载 ..." -ForegroundColor Yellow
        & curl.exe -L --fail --retry 5 --retry-delay 3 --retry-all-errors `
            -o "$dest" --progress-bar $url
    }

    if (Test-Path $dest) {
        $got = (Get-Item $dest).Length
        if ($got -eq $f.S) {
            Write-Host "  完成，字节数校验通过" -ForegroundColor Green
            $ok++
        } else {
            Write-Host ("  字节数不符：期望 {0}，实际 {1}" -f $f.S, $got) -ForegroundColor Red
            $fail += "$($f.P) (期望 $($f.S)，实际 $got)"
        }
    } else {
        $fail += "$($f.P) (未生成文件)"
    }
}

# ---------------------------------------------------------------- 汇总
$sw.Stop()
Write-Host ""
Write-Host ("===== 完成：成功 {0}，跳过 {1}，失败 {2}，用时 {3:N1} 分钟 =====" -f `
    $ok, $skip, $fail.Count, $sw.Elapsed.TotalMinutes) -ForegroundColor Green

if ($fail.Count) {
    Write-Host "以下文件未成功，重跑本脚本会续传：" -ForegroundColor Red
    $fail | ForEach-Object { Write-Host "  - $_" }
    exit 1
}
Write-Host "全部模型就位，可直接启动 AceTranslatePro.exe" -ForegroundColor Green
