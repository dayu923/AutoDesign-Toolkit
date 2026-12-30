# AutoDesign Toolkit 0.1.0

## SkillPay 买断版快速开始

适用于 Apple Silicon Mac、可运行本地命令的 Agent 与可写的独立安装目录。工具按 AGPLv3 开源销售，独立 GPL 组件及再分发权见 [许可说明](docs/NOTICE.md)。购买不含商业 CAD、第三方付费服务或云端算力。请勿将图纸放入安装目录。

在本机准备 Python 3、uv、Xcode Command Line Tools 和含头文件的 LibreDWG 0.15。首次安装需要网络、磁盘空间和编译权限。检查脚本并允许下载依赖后，在新解压的根目录运行：

```sh
python3 scripts/setup_mac.py
```

安装器分别创建 Python 3.12 与 3.13 环境，编译标注工具，再执行中文 PDF、DWG 往返和 Blender 渲染自检。三项 ready 方可使用全流程。已有环境会保留并停止，请在全新目录重试。SkillPay 已加载根 SKILL.md 时无需重复安装入口。若宿主只支持纯文本或不允许外部命令，无法运行 CAD 和渲染。与本地 Agent 交互时，请核对其数据处理政策。

五张效果图示例使用同源模型。透视场外林带为氛围示意，非实测现状。AI 宣传概念图应另列，不能代替模型图。正式提交需人工审核。仅实测 Apple Silicon macOS，未验证其他平台或周期付费云端运行。


Codex 读取任务书并作设计决策，本地 Python CLI 负责校验、执行和归档。当前适合交付规划和概念景观试作。正式工程与专业合规须独立审核。

## 保存项目和交付

新任务运行 `autodesign begin`，默认在用户文档目录下建立 `AutoDesign/设计-日期-随机编号/`。可用 `begin --project 父目录` 自选位置。其余指令的 `--project` 传返回的完整 project 路径。已有项目直接续作。禁止将工具安装目录用作项目。

项目中 input 是原件副本，workspace 是过程文件，reports 是核验记录，output 是通过后按合同归档的文件。运行 `autodesign finish --project 项目路径` 会重新核验，并返回可单独拷走的 delivery 文件夹。其位置是项目内的 `交付成果/正式交付-版本号/` 或 `交付成果/待复核-版本号/`，内含设计文件、报告和清单，正式版另含提交文件。报告中的证据路径相对于原项目。失败任务会阻止导出。待复核仍返回 5 或 6，不可正式提交。只保留成果不支持续作，需续作时保存整个项目。工具不会自动删除工作区。

## 在 Codex 使用

安装完成后，保留工具目录及虚拟环境，在新的作业目录放置 input/，仅放本次原件。打开新的 Codex 会话，输入

```text
$auto-design plan 读取 input 下的任务书和底图，先列出交付清单、来源、数量、格式和能力缺口。
```

确认后可输入 `$auto-design run`。check 只检查环境与资料，stage cad/render/board 分阶段执行，resume 续跑，repair 处理失效或失败项，validate 重验已有成果。不要把整个工具目录当作业目录。CLI 无独立模型，直接执行 run 需要已核对的合同与 agent 提交结果。

## 安装和卸载

从源码目录执行。macOS/Linux 用 python3，Windows 用 py -3 或 python。安装 uv，确保可用 Python 3.12。安装器通过符号链接发现 Skill，Windows 需具备创建符号链接的权限。CLI 依赖可编辑安装及仓库内的资源，移动仓库前先卸载入口。

```sh
uv sync --locked --python 3.12
python3 scripts/install.py --dry-run
python3 scripts/install.py --scope global
# 仅项目安装可改用
python3 scripts/install.py --scope project --project /path/to/assignment
# 更新源码和锁文件后执行
python3 scripts/install.py --upgrade
# 仅移除本工具的同目标入口，保留用户数据与软件依赖
python3 scripts/install.py --uninstall
```

macOS 可用 brew install libredwg。Linux/Windows 从 GNU LibreDWG 获取兼容的 dwg2dxf 和 dxf2dwg 并放入 PATH。可选 Blender 使用 PATH 中的 blender，或本项目专用 bpy，后者优先。以下是当前 Mac 实测方式，Windows 将 bin/python 换成 Scripts/python.exe。没有相应 wheel 时使用 Blender 可执行程序。两个后端缺失时仍可制作清单。

```sh
uv venv .bpy --python 3.13
uv pip install --python .bpy/bin/python --only-binary :all: -r requirements-blender.txt
```

## CLI 复现

在仓库根执行，Windows 用 .venv/Scripts/autodesign.exe。每个指令都接受 --project。作业目录内 workspace、reports 由工具管理，首次拒绝非空冲突。不要在其中手工替换生成文件。新旧项目分开保存，保留 input 原文件与输出历史。

```sh
A=.venv/bin/autodesign
P=/path/to/assignment
$A init --project "$P"
$A check --project "$P"
# 查看 workspace/evidence，按 schemas/contract.json 填写 workspace/contract.json
$A contract validate --project "$P"
$A plan --project "$P"
$A task ready --project "$P"
# 以下步骤需要有依据的场地与设计，示例任务 ID 要按实际合同替换
$A task record --project "$P" --id DESIGN --result workspace/draft.json
$A task record --project "$P" --id desc --result workspace/说明.txt
$A task run --project "$P" --id cad
$A run --project "$P"
$A status --project "$P"
$A validate --project "$P"
$A package --project "$P"
```

task ID 区分大小写。合同来源取 inventory 的 file、sha256、type，全部原件都要列入。每个 requirement 对应验收规则，deliverable 引用两者。子图用 contains，格式任选用 formats.allowed 和 target。图件 pages 用从 1 开始的页号，单值给整组，多个值逐张分配。board 项 dimensions 填 A0，board_pdf 文件项数量为 1 或与页数一致。每个 file 项按目标数量给出不含目录的 filenames。图层使用 ASCII ID，中文可以放名称、说明及文件名。景观设计以实际 CAD 直线闭合 LWPOLYLINE 句柄为准，坐标按原点等比例换算为米，详见 [IR schema](schemas/design.json) 和 [合成用例](tests/test_tool.py)。

审定时逐项阅读 reports/validation.json、预览与原件。仅收到明确的复核结论后，在 workspace/review.json 记录当前 fingerprint、reviewer 和 evidence 对象，键为每个规则 ID，值为实际观察和依据位置。复核文件是本地自述记录，不提供身份认证。原件、产物或合同有变需重新核对。validate 和 package 返回 0 表示 PASS，2 输入异常，3 阻塞，5 部分完成，6 待复核。run 命令成功只表示调度完成。通过后归档到 output/指纹前16位，检查报告留在 reports。可用 CLI registry 查看能力。

## 架构和扩展

- 主入口负责调度，按阶段读取十份指南（源码为 SKILL.md，SkillPay 包为 GUIDE.md）。注册表位于 capabilities/*.json，按领域、subtype 与目标格式匹配。新增领域可复用同名操作，复制对应 manifest 对象，换唯一 id、domain 和 skill_path，保持 handler 和兼容 subtype，再用两份不同样本验证。未知类型保留为能力缺口。
- src/autodesign/models.py 定义合同和 IR。io.py 管证据、底图与几何，plan.py 生成清单和依赖图，runner.py 管锁内执行、状态失效、验收与打包，art.py 管技术文件输出及重开，scene.py 在独立 Blender 进程执行。新操作需登记白名单、实现后端及独立校验、增加负向样例。manifest 不允许 shell。
- 运行日志在 workspace/logs/events.jsonl。状态写入使用临时文件替换。输入变化时必须重新核对合同，重新 record 受影响的 agent 成果。自动重试仅限临时执行错误，确定性输入问题需要实际修正。
- [依赖、来源与许可](docs/DEPENDENCIES.md)。全局安装只链接主入口，不向远程服务上传图纸。

## DWG 与验收

本地需提供 dwg2dxf、dwgread、dxf2dwg。LibreDWG 0.15 存在线性标注角度错位风险。安装匹配的开发头文件和 C 编译器后，用 .venv/bin/python scripts/build_dimensions.py 构建本机辅助程序，必要时设置 LIBREDWG_PREFIX 与 SDKROOT。模型空间的单栏 MTEXT 在转换副本去掉冗余栏属性，多栏保持阻塞。若 DXF 缺少匿名标注块，从原 DWG JSON 恢复受支持的线、点、填充和文字并保留实体句柄。遇到未知类型或冲突中止。

用 .venv/bin/python scripts/audit_dwg.py 原图.dwg 结果.dwg 对照模型与标注块。非模型数量减少或选定字段改变均会返回 5。此检查未覆盖全部应用扩展、代理对象和显示属性，正式交付仍须原生复核。草稿可运行 .venv/bin/python scripts/draft.py 作业目录 打包，包含私有图纸，不可用于分发工具。

## 分发

在干净源码目录执行 .venv/bin/python scripts/bundle.py，生成 auto-design-source.zip。打包脚本仅选择工具相关源码、锁文件、技能、说明、模式和合成测试。根入口供直接解压使用，安装器在分发版链接根目录，在开发版链接 skills/auto-design。工具依赖本地 Python 和外部程序，未验证任何特定商城的执行环境。分发遵循 [开源许可说明](docs/NOTICE.md)。

## 分层展板

使用 `autodesign finish --psd --project 项目路径` 对每份单页竖向 A0 PDF 附加一份同名分层 PSD，需另外预留每页约 300 MB。输出为 144 dpi、8 位 RGB 像素图层，题头、页脚与每个图件可单独移动替换。分图小标题在底版上。文字、线条在 PSD 内栅格化，保留矢量 PDF、SVG 和说明文本用于修改。仅作为额外导出，未改变合同任务计数与审批要求。未验证原生 Photoshop 和印刷打样。
