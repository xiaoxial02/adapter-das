# SGLang Router 0.3.2交付补丁

## 用途与归属

按MiniMax交付要求，将独立Rust Router的修改作为**显式构建补丁**在adapter-das维护。
这不是HCU算子桥，也不证明问题为HCU专属；不修改adapter/plugin运行时注册、
平台语义或原生MR。安装hcu-adapter或sgl-kernel wheel不会自动应用这些补丁。
宿主Python源码零写回约束不变，不新增运行时text patch白名单。

入口为`patches/sglang-router/0.3.2/manifest.json`和
`tools/prepare_sglang_router.py`。版本、原始sdist、每份patch、修改前后文件逐项绑定SHA256；
不接受其他版本、预先改写的sdist或对已有安装目录原地覆盖。

## 补丁范围

`0001-multimodal-fields.patch`：

- ChatCompletionRequest保留thinking字段，交给worker按实际模型策略校验。
- image_url/video_url通过serde flatten保留扩展字段，包括FPS、尺寸及媒体参数；
  不把fps=0等非法值静默删掉，合法性由原worker校验链决定。
- 更新因Rust结构体新增字段受影响的构造器，新增六项字段保真Rust回归。
- 不扩大到所有未知顶层参数或所有协议；字段透传不等于参数已被worker消费或功能验收。

补丁按manifest顺序应用；这些Router问题与plugin的请求/媒体策略是不同层次，
不能只交付plugin或只安装本仓wheel就宣称完整修复。

`0002-pd-error-response.patch`：

- 保留Decode工作端HTTP错误状态，包括原先可能退化为500的413/422。
- 优先读取error.message，回退顶层message，再回退原始响应体的UTF-8有损解码；
  统一输出合法JSON错误，保留引号、换行、中文及长消息。
- 对stream=true的失败也输出实际HTTP错误和JSON，不再拼接单引号伪SSE。
  成功请求的流式路径不变；不承诺透传全部上游响应头。
- 增加两个Rust回归，覆盖七种状态、三种JSON结构以及无效UTF-8文本。
  这不是上游错误体大小限制；Router仍需读取错误体，worker有界摘要修复另在plugin。

`0003-dp-routing-fields.patch`：

- ChatCompletionRequest显式保留SGLang worker的`routed_dp_rank`和
  `disagg_prefill_dp_rank`可选整数。原先类型化反序列化会丢弃这些字段，
  PD Router重新序列化后worker无法收到指定rank，不能据此宣称固定DP的受控对照。
- 保留rank=0；缺失/null不注入新字段。只增加两个公开字段，不开放任意顶层字段，
  客户端bootstrap字段仍不可信。rank范围、实际调度及头部优先级仍由worker决定；
  此补丁不构成gRPC调度支持或worker范围校验的证明。
- 增加六项真实协议类型Rust回归：非零、零、缺失/null、独立可选、非法类型和未知字段隔离。
  该补丁已在独立诊断PD验证rank=0，但单独使用会将Decode非零rank误传Prefill；
  必须结合下述角色隔离，不能把原生字段保真当成两端实际调度正确。

`0004-pd-role-local-ranks.patch`：

- PD HTTP分支将请求体`routed_dp_rank`用于Decode；Prefill仅用显式
  `disagg_prefill_dp_rank`作为自身`routed_dp_rank`，缺省/null则不注入Prefill固定rank。
  原Decode字段和KV位置提示保持不变。IFB/regular路径不变。
- 解决PF仅一个DP、D有八个DP时，固定D1误使PF收到rank1并返回400的问题。
  reqwest构建Prefill请求体后恢复Decode字段，只修改顶层标量，不深拷贝整个媒体请求。
- 范围仅请求体；现有高优先级路由头语义未扩展，不宣称gRPC、dp-aware worker选择、
  任意PF拓扑自动发现或非零PF实机已验收。新增真实PDRouter角色隔离Rust回归。

`0005-pd-fail-fast-errors.patch`：

- 两端发送保持并发，先收到的网络/HTTP失败立即生成错误响应，不再因`tokio::join!`
  等待另一端KV/响应而把PF400表现为客户端超时；丢弃尚在等待的另一发送future。
- PF错误与D错误共享JSON消息提取，并保留PF的413/422等真实状态；原Decode错误码和
  正常流式/非流式路径不变。新增PF七状态的JSON/Unicode Rust回归。
- CPU原生双mock覆盖角色字段6项、PF错误14项、慢对端下错误快速返回4项：
  原三补丁产物3/24，新五补丁标准诊断wheel24/24；原Decode错误18/18仍通过。
  四项慢对端测试在约0.003–0.005秒返回，未等待对端3秒；此处不是GPU取消清理验收。

上述五补丁固定官方sdist回放、29项准备工具测试及L0通过。新wheel是显式构建的
cp38-abi3-linux_x86_64、dev/debug0诊断产物，不是manylinux兼容/发布性能验收；
独立安装并绑定SHA，不覆盖共享安装。2026-12-11在独立nmz16/nmz18 PD上，两条固定
PF0/D0、PF0/D1原green112请求均HTTP200/stop且颜色正确，随后DP2..7六条也通过；
逐DP累计decode-step计数仅目标rank增长。短请求无周期batch日志，不伪称日志证明；
此结果不是全部视觉验收。固定PF0/D0的18例RGB也通过，但画布比例仍有语义失败，
不得将路由修复宣称为所有视觉问题修复。
真实根锁协议集6+6及lib定向角色隔离1项、错误3项通过。额外完整lib测试958通过、
1失败：未修改的上游load-counter性能门槛要求每秒超过100万操作，本次CPU限额容器
实测980982；保留失败，不调整断言，不宣称完整根包全绿或断言已证明与补丁无关。
线上两态无效PF rank请求约0.327/0.352秒返回正确400、后置健康/空队列通过；
D同时有无效PF hint导致bootstrap404的预期握手失败，故并未证明在飞GPU计算被取消回收。
真正GPU取消机理等未完成项目不得由CPU mock替代。证据位于验证工作区
continue_pd_20261211T1706/followup_pd及routing_followup。补丁仍未提交，
不自动部署到其他节点。

12月10日前三补丁的历史离线验证包含固定sdist三补丁回放、27项准备工具测试及L0、真实协议
六项新回归与六项原多模态回归。完整Python原生Router库已编译，CPU-only双mock
worker的六组PF/D路由字段转发及18项HTTP/流式错误回归通过；没有GPU/model请求。
额外完整根包Rust测试使用独立根锁重新编译依赖，在有界窗口超时，未记为通过。
这些历史结果不是可发布wheel、实际worker调度或PD线上验收，不自动部署或恢复评分。

## 独立源码准备

使用已经取得的官方`sglang_router-0.3.2.tar.gz`；本工具不下载、不访问服务、不构建或安装。
原始sdist SHA256为`bdbea1d54cce879fb83d2885d01ee3c006f242d0adbbac806f2fb2b91a5fe73d`。

```bash
ADAPTER=/path/to/adapter-das
SDIST=/path/to/sglang_router-0.3.2.tar.gz
BUILD_ROOT=/path/to/owned-build-directory
python3 "$ADAPTER/tools/prepare_sglang_router.py" \
  --sdist "$SDIST" --output "$BUILD_ROOT/router-0.3.2-patched"
```

要求Python3.10+、git及已存在且自有的BUILD_ROOT，输出目录必须不存在且位于adapter仓外。
工具限制归档大小/解压总量/数量，拒绝链接、设备文件、越界路径及重复成员；
仅在新目录解包，逐份git apply --check、应用及前后SHA核验。
patch数据禁止换行自动转换，仅允许diff上下文空行的空格；应用时使用--whitespace=error，
不豁免实际新增Rust代码的空白错误。
错误时保留独立失败目录，不自动清理/重试/覆盖；成功才写hcu-router-preparation.json，
其中native_built/installed/services_changed均为false。

## 构建与回退边界

在匹配工具链、Python ABI、protoc及依赖缓存的自有构建环境中，从准备后的目录构建：

```bash
cd "$BUILD_ROOT/router-0.3.2-patched"
cargo build --locked --offline --manifest-path bindings/python/Cargo.toml
cargo generate-lockfile --offline
cargo test --locked --offline --test minimax_field_preservation
cargo test --locked --offline --test dp_routing_preservation
cargo test --locked --offline --lib test_decode_error_response
```

五补丁还需执行`cargo test --locked --offline --test dp_routing_preservation`、
`cargo test --locked --offline --lib test_pd_body_ranks_are_role_local`和
`cargo test --locked --offline --lib test_prefill_error_response_json_and_status`。

官方sdist的wheel布局另需显式处理：从`PKG-INFO`正文恢复根目录与
`bindings/python/README.md`，在`bindings/python/pyproject.toml`使用官方项目元数据、
`python-source="src"`、`module-name="sglang_router.sglang_router_rs"`及
`manifest-path="Cargo.toml"`，移除不存在的`../../README.md`引用。
仅对独立打包副本执行，保留原sdist、patch、Cargo manifest及锁字节，并记录配置SHA；
准备工具不自动执行这些打包步骤。实际Linux构建的cargo metadata可显式指定
`--filter-platform x86_64-unknown-linux-gnu`以免要求无关平台缓存；编译本身仍为
固定原特性和`--locked --offline`，不得借此删除或更新依赖。

sdist携带bindings/python/Cargo.lock，但没有根Cargo.lock；第二条会为Rust根测试
生成锁文件。发布流水线必须另行固定并审查该根锁、Rust/maturin/protoc、编译特性、
Python ABI和产物SHA，不将仅源码固定称为完整依赖可复现构建。缺缓存应失败，
不得静默去网下载或移除--locked掩盖漂移。本工具不修改锁文件或执行上述构建命令。

构建结果需要按既有Router wheel流程打包，不能仅替换一个未知ABI的.so。
部署前记录原包/二进制身份、启动参数和回退资源，再在自有停止/新建容器中显式安装，
通过健康、字段透传、HTTP/流式错误语义及真实PD验证后放行。
卸载/回退是回到已核验的原Router包和配置，不依赖Python适配层快关。
不修改共享镜像、运行中服务或系统网络/RDMA。

## 验证方法与状态

```bash
HCU_ADAPTER_HOST=none python3 -m pytest -q tests/adapter/test_sglang_router_patches.py
HCU_ADAPTER_HOST=none python3 ci/l0_gate.py
```

CPU回归覆盖patch SHA/git语法、路径和解压安全、已有输出拒绝、错误源/错误patch/错误
前后SHA拒绝、隔离git环境及独立输出应用。固定真实sdist的逐文件回放另作离线验证。
这些不是Rust编译、原生Router网络行为、真实worker参数消费、GPU/PD或完整精度验收。

历史构建记录曾使用Rust1.90与独立CPU环境，本次归仓不把历史执行冒充新编译；
rustfmt及完整Router CI仍须正式构建环境补齐。原测试断言不修改，失败证据保留。
历史同一PD错误候选含两项Rust测试及18/18原生Router mock通过，不等于本轮重跑或新机验收；
本轮以两份原patch SHA不变及真实sdist前后源码SHA一致证明归仓没有悄悄改写候选。

## Skill与后续维护

本任务使用`skills/hcu-adapter-dev/SKILL.md`，输入为Router原始sdist及SHA、
补丁顺序、逐文件前后SHA、目标ABI和原部署组合；输出为可审阅patch、独立源码准备记录、
离线/编译/部署分层结果和回退方案。新增版本不得放宽现有SHA；应另建版本目录，
重做基线/契约/编译与PD验证。不要在sitecustomize或Python桥自动触发本工具。
