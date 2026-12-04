# SGLang v0.5.23 MiniMax F03构建补丁

## 归属与基线

按用户指定，F03归档到adapter-das，作为显式、离线的上游构建差异，
不是adapter算子桥或plugin功能，不证明HCU专属根因。
它会改变交付候选中的上游Python文件，不能将该候选称为“社区源码零修改”验收；
adapter运行时仍不写回宿主源码，安装wheel不会自动应用此补丁。
不新增注册项、环境变量或text patch白名单。

最终指定基线为sgl-project/sglang **v0.5.23**，不是先前撤回的v0.5.12。
tag对象为`7df5dd09bc2f0e7e1509a1f7c2a40dff00ad8a01`，解引用commit为
`297e54fd105e974cdf401e5b4d20253a22c16f90`。
目标文件为`python/sglang/srt/multimodal/processors/minimax_m3_vl.py`；
源码、patch及候选SHA256固定在`patches/sglang/0.5.23/manifest.json`。
本次已分别读取tag与commit版本，两者字节一致；旧会话的prefill/decode两份patch
也字节一致，原样归仓，不携带trace、缓存或其他历史改动。

## 问题与最小修改

原`_compute_aligned_size`在长边未超cap且短边不足112时，使用
`min(112 / short_side, cap / long_side)`，可能无法把短边放大到112。
F03仅将这一比例改为`112 / short_side`，并移除已失效的cap优先注释。
长边已超cap时仍优先缩小；倍率对齐、极端宽高比拒绝及参数校验均不改变。
例如输入56×224、factor=28、cap=224，原输出56×224，候选输出112×448。
这确认了尺寸契约差异，不能直接确认任何视觉答案错误都由它导致。

**边界风险**：短边放大分支允许结果长边超过请求cap；它不是全局同时满足
短边下限与长边上限的算法，也不改变总像素预算等后续校验。
新候选可能增加视觉token、内存或触发后续预算拒绝，需按客户尺寸契约验证。
不要放宽已有断言或据纯函数通过宣告线上图片/视频验收通过。

## 独立候选准备

先按团队流程在自有目录取得并核对上述commit的原始目标文件，不以部署中的
带instrumentation文件代替。工具只读输入、无网络、不导入SGLang/Torch：

```bash
python3 /path/to/adapter-das/tools/prepare_sglang_f03.py \
  --source-file /path/to/v0.5.23/python/sglang/srt/multimodal/processors/minimax_m3_vl.py \
  --output /path/to/owned-build-directory/f03-candidate
```

要求Python3.10+、git，输出父目录已存在、输出目录不存在且位于adapter仓外。
工具仅在新目录生成目标路径下的一个候选文件和`hcu-sglang-f03-preparation.json`，
不复制完整源码树，不构建或安装；不能直接将输出当作可运行SGLang。
源/patch SHA校验失败不创建输出；应用/候选SHA失败保留独立失败目录，
不自动清理、重试或覆盖。已有输出及重复应用候选输入均拒绝。
使用隔离git环境、严格git apply检查和编译语法检查；不执行候选模块。

发布流水线应另行固定完整SGLang checkout、依赖、adapter/plugin和部署镜像身份，
在自有离线构建树中显式集成同一patch并核对目标文件候选SHA，再构建/打包。
未修改的其他文件应对照基线审计；此工具只固定一个文件，不证明完整依赖可复现。
部署前记录原包与回退方式，仅在明确授权的自有服务维护窗口操作；
不要对现有安装、共享镜像、权重或运行中服务执行原地patch。
回退使用完整、已核验的原包/镜像，而不是在线改回单个函数。

## 分层验证与遗留项

```bash
HCU_ADAPTER_HOST=none python3 -m pytest -q tests/adapter/test_sglang_f03_patch.py
HCU_ADAPTER_HOST=none python3 ci/l0_gate.py
```

离线测试使用上游纯函数节选fixture，覆盖尺寸分支、1536组投影、倍率对齐、
宽高比拒绝，以及工具的SHA、路径、重复输出、git环境和失败保护。
真实官方原文件的独立回放另在验证会话保存；fixture不是完整processor执行。
2026-12-04归仓检查：Python3.12隔离CPU环境中F03共19项、与Router联合45项通过，
L0 GREEN零警告；真实原文件独立应用后的SHA与manifest一致。
归仓不代表processor真实导入、图像变换/归一化、真实视觉embedding、IFB/PD、
RGB/几何语义或正式精度验收通过；完整服务层验证与资源/token风险仍待补齐。

维护使用`skills/hcu-adapter-dev/SKILL.md`：输入为精确commit/源文件/patch SHA、
尺寸契约和部署组合，输出为独立候选、离线证据及线上验证/回退记录。
新版本必须另建目录、重新核对来源和测试，不放宽本版本哈希来接受漂移文件。
