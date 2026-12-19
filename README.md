# AceTranslatePro Revived

AceTranslatePro **v1.1.0 GPU 版**的修复改版。

本项目**不是**新程序，而是对原作者 [tianclll/Ace-Translate](https://github.com/tianclll/Ace-Translate) 发布的 `AceTranslatePro_v1.1.0_win64_gpu` 程序包做的兼容性修复与依赖升级。本仓库只包含**改造说明、兼容层源码、构建脚本和自编的 `llama.dll`**，不包含原作者的 exe、引擎 DLL 和模型权重——那些请从原作者处获取。

- 上游项目：https://github.com/tianclll/Ace-Translate （MIT）
- 改造对象：`AceTranslatePro_v1.1.0_win64_gpu`
- 验证环境：i7-12700KF（12 核，无 AVX-512）+ RTX 3080 10 GB + Windows 11

---

## 一、原版有哪些问题

原包在本机能启动，但换一台电脑就大概率不可用。实测整理了四个层次的故障，按发现顺序：

| # | 现象 | 根因 |
|---|---|---|
| 1 | 双击打不开，或启动即退出 | 程序目录缺 8 个 `cudnn*_9.dll`；`cudart64_12.dll` / `cublas64_12.dll` / `cublasLt64_12.dll` 与后端编译所用 CUDA 版本不配套，混用直接崩 |
| 2 | 换到 i7-12700KF 等消费级 CPU 上一执行翻译就崩 | 作者的 `ggml-cpu.dll` 用 `-march=native` 编译，内含 **894 条 AVX-512 指令**；Intel 12 代及以前的消费级 CPU 不支持 AVX-512，一进入计算路径就非法指令 |
| 3 | 语音识别崩溃 | `models/ASR/am.mvn` 缺失（模型仓库未提供该文件） |
| 4 | 无法跟随 llama.cpp 升级 | 作者的 `llama.dll` 按 llama.cpp **b10290** 编译，而上游之后改了 ABI；同时 `ggml.dll` 硬编码按文件名加载 `ggml-cpu.dll`，换后端就必须换主库 |

问题 2 是"这台能用、那台不能用"的根源：`-march=native` 把编译机的指令集固化进了 DLL。

---

## 二、本改版做了哪些修复

### 1. 运行库层（解决"打不开"）

| 文件 | 原状态 | 现状态 |
|---|---|---|
| `cudart64_12.dll` `cublas64_12.dll` `cublasLt64_12.dll` | 与后端不配套 | 换成官方 CUDA 12.4 运行库 |
| `cudnn*_9.dll`（8 个） | **完全缺失** | 补 cuDNN 9.11.1，供 onnxruntime 的 CUDA 加速使用 |
| `config.json` | 曾被写成所有引擎全开 | 改为实测可用的引擎 / GPU 开关组合 |

### 2. 指令集兼容层（解决"换电脑就崩"）

| 文件 | 原状态 | 现状态 |
|---|---|---|
| `ggml-cpu.dll` | `-march=native` 编译，含 894 条 AVX-512 指令 | **删除**，改为 14 个微架构变体 |
| `ggml-cpu-*.dll` × 14 | 不存在 | 新增，从纯 x64 基线到 Sapphire Rapids AMX 全覆盖 |
| `ggml.dll` | 硬编码按文件名 `ggml-cpu.dll` 加载 | **扫描式加载**：遍历目录内 `ggml-*.dll`，调用 `ggml_backend_init` 与 `ggml_backend_score`，按 CPU 特性打分择优 |

现在 14 个变体里包含 AVX-512 的那些，只会在真正支持该指令集的 CPU 上被选中。老机器自动落到 `ggml-cpu-x64.dll` 或 `sse42` 变体。

变体与适用 CPU：

| 变体 | 适用 | 指令集门槛 |
|---|---|---|
| `ggml-cpu-x64.dll` | 任意 x86-64 | 基线（无 AVX） |
| `ggml-cpu-sse42.dll` | Nehalem / K10 及以后 | SSE4.2 |
| `ggml-cpu-sandybridge.dll` `ivybridge` `piledriver` | Intel 2–3 代 / AMD Bulldozer | AVX |
| `ggml-cpu-haswell.dll` | Intel 4–9 代 | AVX2 / FMA3 |
| `ggml-cpu-alderlake.dll` | Intel 12–14 代（P 核） | AVX2 + AVX-VNNI |
| `ggml-cpu-skylakex` `cascadelake` `cooperlake` `icelake` `cannonlake` `sapphirerapids` | 对应服务器平台 | AVX-512 系列 |
| `ggml-cpu-zen4.dll` | AMD Zen4 / Zen5 | AVX-512 |

### 3. 模型层

- 按上游仓库要求的结构把模型归位到 `models\{translation,summary,VLM,ASR,layout,uvdoc,orientation,ocr\{tiny,small,medium}}`
- 补 `models/ASR/am.mvn`（11 KB，取自 SenseVoiceSmall 官方仓库）

### 4. llama.cpp 升级层（b10290 → b13489）

**先纠正一个常见误解**：作者**没有改过 llama.cpp 源码**。上游仓库的 `build_all.bat` 里就是原版 `cmake -B build_gpu -DGGML_CUDA=ON`。b10290 里那些 C++ 修饰名符号，是内部函数随共享库构建被一并导出的结果。真正的障碍是上游的 ABI 演进。

`include/llama.h` 的差异（b10290 → b13489）：

| 项目 | b10290 | b13489 | 后果 |
|---|---|---|---|
| `llama_model_params` | 16 字段 | 17 字段（中插 `lazy_mode`） | 按值传参错位 |
| `llama_context_params` | 36 字段 | 38 字段（插入 `n_outputs_max_per_seq`、`moe_cache_size`、`moe_cache_cpu_share`，删除 `defrag_thold`） | 按值传参错位 |
| `llama_load_model_from_file` / `llama_free_model` | 存在 | 已移除 | 符号缺失 |
| 9 个内部函数（nextn / layer_inp / target_layer_ids 等） | 以 C++ 修饰名导出 | 改为公开 C API 或不再导出 | 符号缺失 |

另外验证过：**没有任何官方中间版本可以零改动直接替换**（b10400 起 `llama_context_params` 就已变化）。

程序的调用方式帮了大忙——`deps/translator`、`deps/vlm`、`deps/summarizer` 都是「`*_default_params()` 取默认 → 改 1~3 个字段 → 传回」，从不手工初始化结构体。因此只要在库侧做布局转换，程序完全不用动。

**兼容层做法**（源码见 `patches/`）：

1. **源码改名**：`llama_model_default_params`、`llama_context_default_params`、`llama_model_load_from_file`、`llama_init_from_model` 四个入口加 `_x` 后缀，全库统一替换，把旧名字腾出来。
2. **新增 `src/ac_abi_compat.cpp`**：按 b10290 头文件逐字段复刻 `ac_model_params_10290` / `ac_context_params_10290`；旧名入口接收旧布局 → 字段级转换 → 调用 `_x` 版本；补回 `llama_load_model_from_file`、`llama_free_model`、`llama_new_context_with_model`。
3. **`src/ac_abi_compat.def`**：给 9 个旧 C++ 修饰名挂导出别名。`llama_get_ctx_other` 在新版源码里其实仍存在（`src/llama-context.cpp`），只是没导出，直接映射到 C 符号即可。

**换入的组件**：

| 文件 | 原状态 | 现状态 |
|---|---|---|
| `llama.dll` | 作者 b10290，2.12 MB | **自编 b13489 + ABI 兼容层**，3.58 MB，见 `prebuilt/` |
| `ggml-base.dll` | 作者 b10290 | 官方 b13489（709 个导出，全覆盖自编 `llama.dll` 的 320 个依赖，缺失 0） |
| `ggml-cuda.dll` | 作者 b10290，126 MB，CUDA 后端初始化失败 | 官方 b13489，796 MB，含全算力架构 |
| `libomp.dll` | **缺失**（目录里只有旧名 `libomp140.x86_64.dll`） | 新增 0.82 MB。缺它时 `ggml-base.dll` 加载失败，一调用推理进程就静默退出，无任何弹窗提示 |
| `llama-common.dll` | 作者 b10290 | **保留未换**。程序只导入它 3 个符号，新版全部具备 |

### 5. `mtmd.dll` 的导入符号修补（换库后才暴露的连带问题）

换完 `ggml-base.dll` 后，图片 / PDF 的 VLM 路径一加载 `mtmd.dll`（作者的 b10290 构建）就弹：

> 无法定位程序输入点 `ggml_flash_attn_ext_set_prec` 于动态链接库 `mtmd.dll` 上

原因：`mtmd.dll` 从 `ggml-base.dll` 导入两个精度设置函数——

- `ggml_flash_attn_ext_set_prec`
- `ggml_mul_mat_set_prec`

b13489 把它们合并成了通用的 `ggml_prec_set_acc(tensor, prec)`，内部按 op 类型自动分派（`MUL_MAT` → `op_params[0]`，`FLASH_ATTN_EXT` → `op_params[3]`），旧名字不再导出。语义完全等价。

修法（`patches/fix_mtmd.py`）：**原地改写 `mtmd.dll` 导入表里的两个符号名**为 `ggml_prec_set_acc`。新名字更短，剩余字节用 `\0` 补齐，文件长度、节表、所有 RVA 都不变，属于最小侵入修补。

签名兼容：旧函数是 `void (ggml_tensor *, enum ggml_prec)`，新函数多一个 `bool` 返回值。x64 调用约定下返回值走 `eax`，调用方不读取即无害。

> 这一步不做的话，程序主界面和文本翻译照常可用，但一旦触发图片 / PDF 翻译就会弹窗并中断——很容易误判成模型问题。

---

## 三、没有改动的部分

`AceTranslatePro.exe`、六个引擎 DLL（`translator` / `vlm_visual` / `summarizer` / `ocr` / `doclayout` / `asr`）、`DocumentImageProcessor.dll`、`onnxruntime*`、Qt 全套、`opencv_world480.dll`、`pdfium.dll` —— 全部作者原版，未做任何修改。

`mtmd.dll` 是唯一例外：只改写了导入表里两个符号名的字符串，代码段一行未动（见上文第 5 小节）。

累计：程序目录 56 个 DLL 中，替换 8 个、新增 22 个、删除 1 个（`ggml-cpu.dll`）；另有 1 个（`mtmd.dll`）做了导入表字节修补。

---

## 四、实测结果

| 场景 | 结果 |
|---|---|
| 启动与文本翻译（GPU） | 0.49–0.65 s（纯 CPU 约 1.0–4.3 s） |
| 图片翻译（GPU OCR + 翻译 + 回填） | 0.8–4.1 s，中文渲染位置正确 |
| 图片翻译（VLM / `mtmd.dll` 路径） | 1.06 s，中文→英文回填位置正确 |
| 加载 `mtmd.dll` | `LoadLibrary` 成功，全部导入解析通过 |
| 语音识别（SenseVoice + am.mvn） | 3.9 s 音频 →「你好这是一段语音识别测试」 |
| 仅保留 `ggml-cpu-x64.dll`（模拟最老 x64 机器） | 正常启动，翻译成功 |
| 完全移除 `ggml-cuda.dll`（纯 CPU 部署） | 正常启动，翻译成功 |
| 移除 `cudart64_12.dll`（模拟无 CUDA 环境） | 正常启动，自动降级 CPU |
| CUDA 是否真在用 | `nvidia-smi --query-compute-apps` 可见进程显存占用 |
| 独立 ABI 复现程序 | 模型/上下文创建、tokenize、decode(rc=0)、采样全通过 |
| 翻译引擎显存 | 约 2.8 GB / 10 GB |

---

## 五、下载模型（20 个文件，约 4.4 GB）

原作者的模型仓库只能逐个点网页手动下，而且 `huggingface.co` 在国内基本连不上。这里提供一键脚本和全部直链。

### 5.1 一键下载

```powershell
.\scripts\download_models.ps1 -TargetDir "D:\FY\AceTranslatePro_v1.1.0_win64_gpu (1)"
```

脚本行为：

- 自动探测 `huggingface.co`，不通就切到国内镜像 `hf-mirror.com`
- 用 `curl.exe` 下载，支持**断点续传**（中断后重跑接着下）
- 每个文件下完按精确字节数校验，不符会明确报出来
- `-Include translation,VLM` 只下指定部分；`-SkipExisting` 跳过已完整的文件

### 5.2 文件清单

| 目标路径（`models/` 下） | 大小 | 用途 | 直链 |
|---|---|---|---|
| `translation/Hy-MT2-1.8B-Q4_K_M.gguf` | 1080.6 MB | 翻译引擎（核心） | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/translation/Hy-MT2-1.8B-Q4_K_M.gguf) |
| `summary/qwen2.5-1.5b-instruct-q3_k_m.gguf` | 881.6 MB | 摘要引擎 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/summary/qwen2.5-1.5b-instruct-q3_k_m.gguf) |
| `VLM/PaddleOCR-VL-1.6-GGUF.gguf` | 892.4 MB | 图片翻译的主模型 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/VLM/PaddleOCR-VL-1.6-GGUF.gguf) |
| `VLM/PaddleOCR-VL-1.6-GGUF-mmproj.gguf` | 840.9 MB | 同上，多模态投影层 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/VLM/PaddleOCR-VL-1.6-GGUF-mmproj.gguf) |
| `ASR/model_quant.onnx` | 230.0 MB | 语音识别主模型 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ASR/model_quant.onnx) |
| `ASR/tokens.json` | 0.3 MB | ASR 词表 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ASR/tokens.json) |
| `ASR/am.mvn` | 11 KB | ASR 归一化参数，**原作者仓库缺失**，单独从 SenseVoiceSmall 取 | [下载](https://hf-mirror.com/FunAudioLLM/SenseVoiceSmall/resolve/main/am.mvn) |
| `layout/pp_doclayoutv2.onnx` | 204.1 MB | 版面分析 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/layout/pp_doclayoutv2.onnx) |
| `orientation/rapid_orientation.onnx` | 6.5 MB | 页面方向校正 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/orientation/rapid_orientation.onnx) |
| `uvdoc/UVDoc_grid.onnx` | 30.2 MB | 文档去扭曲（拍照/扫描件） | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/uvdoc/UVDoc_grid.onnx) |
| `ocr/ppocrv6_dict.txt` | 73 KB | OCR 字典（标准） | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/ppocrv6_dict.txt) |
| `ocr/ppocrv6_tiny_dict.txt` | 27 KB | OCR 字典（tiny 档） | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/ppocrv6_tiny_dict.txt) |
| `ocr/tiny/det/det.onnx` | 1.7 MB | OCR tiny 检测 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/tiny/det/det.onnx) |
| `ocr/tiny/rec/rec.onnx` | 4.3 MB | OCR tiny 识别 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/tiny/rec/rec.onnx) |
| `ocr/tiny/cls/cls.onnx` | 0.6 MB | OCR tiny 方向分类 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/tiny/cls/cls.onnx) |
| `ocr/small/det/det.onnx` | 9.4 MB | OCR small 检测 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/small/det/det.onnx) |
| `ocr/small/rec/rec.onnx` | 20.2 MB | OCR small 识别 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/small/rec/rec.onnx) |
| `ocr/medium/det/det.onnx` | 59.2 MB | OCR medium 检测 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/medium/det/det.onnx) |
| `ocr/medium/rec/rec.onnx` | 73.0 MB | OCR medium 识别 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/medium/rec/rec.onnx) |
| `ocr/medium/cls/cls.onnx` | 131 B | OCR medium 方向分类 | [下载](https://hf-mirror.com/tianclll/AceTranslatePro-models/resolve/main/models/ocr/medium/cls/cls.onnx) |

上表全部指向 `hf-mirror.com`。要用官方源，把域名换成 `huggingface.co` 即可（前提是网络能通）。

`config.json` 里的默认组合只用到 `translation`（必装）；`summary`、`VLM`、`ASR`、`ocr`、`layout` 按需安装，缺哪个就在设置里关掉对应引擎。

## 六、怎么用

### 方式 A：直接使用改造后的程序目录

1. 从原作者处获取 `AceTranslatePro_v1.1.0_win64_gpu` 程序包
2. 按下表替换 / 新增文件
3. 模型按上一节的清单放到 `models\` 对应子目录（或直接跑 `download_models.ps1`）
4. 双击 `AceTranslatePro.exe`

| 目标位置 | 从哪来 |
|---|---|
| `llama.dll` | 本仓库 `prebuilt/llama-b13489-abi.dll`，改名后覆盖 |
| `mtmd.dll` | 跑 `patches/fix_mtmd.py` 就地修补。**不改则图片 / PDF 翻译一触发就弹窗** |
| `ggml.dll` `ggml-base.dll` `ggml-cuda.dll` `ggml-cpu-*.dll`（14 个）`libomp.dll` | 官方 release：`llama-b13489-bin-win-cuda-12.4-x64.zip` |
| `cudart64_12.dll` `cublas64_12.dll` `cublasLt64_12.dll` | 同上压缩包内的 CUDA 运行库 |
| `cudnn*_9.dll`（8 个） | NVIDIA cuDNN 9.11.1 for CUDA 12 |
| `models/ASR/am.mvn` | SenseVoiceSmall 官方仓库 |

改前请务必备份原目录，回滚就是把备份复制回去。

### 方式 B：自己重新编译 `llama.dll`

```powershell
# 1. 装工具链（无 VS 的机器）
winget install Microsoft.VisualStudio.2022.BuildTools `
  --override "--add Microsoft.VisualStudio.Workload.VCTools --includeRecommended" --silent

# 2. 一键重建：下载源码 → 打补丁 → 编译
.\scripts\build_llama_ac.ps1 -WorkDir D:\build\llama-ac -OutDir .\prebuilt
```

脚本会依次完成：下载 b13489 与 b10290 源码 → 运行 `patches/patch_ac.py` 注入兼容层 → Ninja 构建 `llama` 目标 → 输出带 ABI 兼容层的 `llama.dll`。

**不需要编译 CUDA 后端**——`ggml-cuda.dll` 是独立动态库，直接用官方 b13489 包里的即可，可省下约 4 GB 的 CUDA Toolkit 下载。

---

## 七、已知限制

1. **CPU 下限受官方主库约束**：CPU 后端本身能降到 SSE2，但官方 `ggml.dll` 内仍编译有 53 条 AVX2 指令（内部辅助函数，非导出）。2011 年前的机器仍可能崩，与上游 README「需支持 AVX2」的声明一致。要彻底消除需自行用 `-march=x86-64` 重编 ggml 层。
2. **无 NVIDIA 显卡的电脑**：建议在设置中关闭全部 GPU 开关，避免 onnxruntime 反复尝试初始化 CUDA。实测缺 CUDA 不崩，但无人值守场景下关掉更稳。
3. 本改造针对 **GPU 版**程序包，作者未提供 v1.1.0 的 CPU 版包。
4. ABI 兼容层是**针对 b10290 → b13489 这一对版本**写的。上游再升级（b13490+）时，需先检查两个结构体是否又增删字段、旧符号是否再被移除，再决定要不要重新生成兼容层。

---

## 八、仓库结构

```
.
├── README.md                      # 本文件
├── LICENSE                        # MIT（沿用上游）
├── docs/
│   └── 兼容性说明.md              # 完整改造文档，含逐项实测与回滚方法
├── patches/
│   ├── patch_ac.py                # 自动打补丁脚本（改名 + 注入兼容层 + 改 CMakeLists）
│   ├── ac_abi_compat.cpp          # ABI 兼容层实现：b10290 布局 ↔ b13489
│   ├── ac_abi_compat.def          # 9 个旧 C++ 修饰名的导出别名
│   └── fix_mtmd.py                # 修补 mtmd.dll 的导入符号（自动备份 + 校验）
├── scripts/
│   ├── download_models.ps1        # 一键下载全部模型（镜像 / 续传 / 字节校验）
│   └── build_llama_ac.ps1         # 一键重建 llama.dll
└── prebuilt/
    ├── llama-b13489-abi.dll       # 自编 llama.dll（3.58 MB）
    └── SHA256SUMS.txt
```

---

## 九、致谢与声明

- 原程序 [AceTranslatePro](https://github.com/tianclll/Ace-Translate)，作者 tianclll，MIT 许可
- `llama.cpp` / `ggml` 为 [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) 上游项目，MIT 许可
- 本仓库仅分发**改造层**（兼容层源码、构建脚本、文档、自编 DLL），不分发原作者的闭源程序本体与模型权重。使用前请遵守原项目与各模型的使用条款。
- 改造基于作者发布的二进制包与其公开源码做 ABI 适配，未对原作者代码做反向工程以外的修改。
