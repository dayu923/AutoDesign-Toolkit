# AutoDesign 3D

本地多领域概念建模工具，支持住宅建筑与室内、办公商业、庭院展陈、产品与家具。Python 负责图纸、参数、几何拆分与验收。Blender 4.5 后台使用 Cycles，生成可编辑对象和 GLB。无需在线模型或 API key。

## 从源码安装

克隆仓库后，在仓库根目录使用 Python 3.12 运行 `python3 install_skill.py --project /目标项目路径`，将 Skill 安装到目标项目的 `.agents/skills/auto-design`。安装器会保留已有的同名目录。也可运行 `python3 release.py` 生成宿主可安装的 Skill ZIP。GitHub 的源码 ZIP 需要先解压再执行上述步骤。

## 直接调用

在支持本地脚本的 Agent 中安装 Skill 后，附上图纸并输入 `$auto-design 帮我复核这份住宅平面图，通过后用 Blender 建模`。仅下载了 ZIP 时，请让宿主安装这个本地 Skill，或将其解压到独立的 `~/.agents/skills/auto-design/`，确保 SKILL.md 位于这一层。不要覆盖同名工具。仅下载文件不会触发执行。

首次调用按需准备 uv 0.12.6、Python 3.12 和 uv.lock 中的依赖。复核平面无需 Blender。首次建模或 doctor 优先使用 BLENDER 指定的程序、已安装的便携版本、本仓库 Blender、系统应用或 PATH 中的 Blender 4.5。缺少时从 Blender 官网下载并验证 4.5.3。自动安装到用户目录，不写系统应用目录。请允许宿主访问网络、写入用户目录和运行本地程序。下载过程中无需发送图纸。

macOS 与 Linux 使用 ~/.local/share/auto-design-3d，Windows 使用 %LOCALAPPDATA%/AutoDesign-3D。uv 另有自己的缓存及 Python 目录。重试同一命令可继续复用已准备好的环境。macOS Apple 芯片已实测，另有 macOS Intel、Windows x64 和 Linux x64（glibc）入口，未做对应设备实测。Linux 中文图表需要 Noto Sans CJK 或通过 AUTODESIGN_FONT 指向本地中文字体。Windows 若系统阻止脚本执行，请联系设备管理员，勿关闭安全策略。

保留 input 原件，请将客户项目放在 Skill 目录以外。命令在本机处理文件，宿主对话和附件如何传输取决于所选 Agent。

## 每个项目只保存一个成果文件夹

默认保存至 `~/AutoDesign作品/项目名 - 概念稿/`。预览版标作“预览”。同名自动加 (2)、(3)，不覆盖旧版本。直接告诉 Agent 希望保存的位置即可。只需带走这个文件夹，内含按需求选择的图纸及可选图册、模型、视频。无需保存日志、JSON 或重复压缩包。概念稿仍需人工复核。

新任务由 Agent 调用 `begin` 创建独立临时目录，返回 project。只在其 input 放副本。依次完成复核、`run --preset standard` 和 `finish`，每次都传 `--project` 和返回的路径。图册和模型在 run 时加 `--pdf`、`--edit`。录制完成后在 finish 时加 `--video`。用 `finish --output` 指定成果父目录。完成时校验文件内容，成功后清理一次性项目，包括输入副本。保留参数以供后续修改请用 `finish --keep-work`。中断、失败或阻塞时可用原路径重试。已有工程不会被清理。不要把唯一原件或无关文件放入临时目录。

## V0.3.2 日光、环境与图纸方向

住宅、室内、立面、办公、商铺、餐饮、庭院、展陈、产品与家具共用材质和前台绘制逻辑。表面按材质设置粗糙度、金属度、清漆和织物光泽。实时视口使用材质预览、短距离环境遮蔽和纹理。实时视口使用场景灯光和场景世界，关闭阴影抖动。住宅分层建模时保留近处明暗，进入外观阶段后启用日光投影。建筑周围自动呈现铺地、草坪和远景过渡。庭院草地和树冠使用独立材质，草叶细节通过程序纹理和凹凸表现。画面仍取决于输入几何和材质，简单体块不会自动变成雕塑。若显卡性能有限，可在启动前设置环境变量 AUTODESIGN_VIEWPORT=solid 使用轻量模式。

可编辑模型默认使用 AgX 和 Cycles 降噪，视口采样上限为 64，手动渲染上限为 256，批量出图按所选预设执行。macOS 检测到可用 Metal 设备时优先使用 GPU。Skill 不改写用户的 Blender 全局偏好。

PDF 中的毫米数以墙体外包左上角为原点，X 向右、Y 向下。模型、导出与前台在转换到 Blender 世界坐标时将 Y 取负，仍按原图数字填写家具、楼梯、洞口和相机。读取 PDF 时计入页面旋转。平面、轴测与实时建模保持图纸左右关系。入口外观从室外面向建筑，核对左右请使用平面图。若来源坐标或相机方向检查失败，先核实图纸与 cameras.json，再重新运行。常规手工 building.json 和其他领域保留原坐标。升级后旧 PDF 项目重新 run 和录制，以更新模型、渲染与实录。

## V0.3 多领域设计

用自然语言说明用途、尺寸、约束及想看的视角。Agent 负责把需求整理为任务参数。住宅按下节准备平面，其他领域可直接在独立项目目录写 brief.json。可从 examples/concepts.json 取一个对象，完整字段见 schemas/Concept.json。下列例子会输出工位布局和轴测图。

```json
{"project_id":"创意工作室","domain":"office","size":[9600,7600,3200],"style":"natural","count":6,"columns":3,"aisle":900,"views":["layout","axon"]}
```

| 设计任务 | domain | 输入及建模特点 |
|---|---|---|
| 自建房、别墅、公寓 | architecture | 逐层墙体、门窗、楼梯、开洞与楼层尺寸 |
| 住宅室内、外观 | interior、facade | 按房间取景，比较立面候选 |
| 办公 | office | 工位、显示器、座椅、服务区 |
| 商铺 | retail | 多层货架、商品、接待台 |
| 餐厅 | restaurant | 双人桌组、餐具、吊灯、吧台 |
| 庭院园林 | landscape | 树池、铺地、长凳、水景或廊架 |
| 展厅展台 | exhibition | 展架、展品、顶部横梁与展台 |
| 产品 | product | 台灯 lamp、音箱 speaker、瓶器 bottle 或 custom |
| 独立家具 | furniture | 桌 table、椅 chair、柜 cabinet 或 custom |

非住宅的 size 为宽、深、高，单位毫米。空间为单层矩形概念布置，前左下角为原点，向右、后、上为正。宽深 2 至 60 米，高 2.2 至 12 米。单体三向尺寸各 30 至 10000 毫米。style 可选 natural、industrial、gallery、warm，accent 支持六位十六进制色值。材料和布置仍需按实际项目复核。

空间按 count 和 columns 自动布置，或以 positions 逐个指定中心坐标。需要混合功能时用 modules 代替这三个字段，例如 `[{"kind":"desk","center":[2000,2300]},{"kind":"bench","center":[5200,2200]}]`。内置模块的平面宽深如下，单位毫米。

| desk | shelf | dining | tree | plinth | pond | bench | counter | pergola |
|---|---|---|---|---|---|---|---|---|
| 1400×1350 | 1300×650 | 1850×1200 | 1200×1200 | 850×850 | 2200×1500 | 1800×650 | 1800×800 | 2400×2000 |

aisle 默认 800，表示模块间及前后留距，用作试排假设。左右各留 250，后侧按办公、餐厅、商铺、展台、庭院分别预留 1000、1500、1100、600、500。检查仅覆盖模块包围框与尺寸。交通、消防、无障碍、结构、植物生长和制造装配需另行审核。

独立单体可令 kind 为 custom。components 可用于补充已有方案或完整描述单件产品。每个部件有英文或数字名称（字母开头）、材料、形状及六个边界坐标。形状可选 box、cylinder、sphere，后两者沿包围盒缩放。示例为桌面收纳件的形体研究。

```json
{"domain":"product","project_id":"桌面展示座","size":[200,200,300],"kind":"custom","components":[{"name":"base","shape":"cylinder","material":"metal","bounds":[0,0,0,200,200,40]},{"name":"orb","shape":"sphere","material":"accent","bounds":[10,10,40,190,190,300]}]}
```

非住宅按需选用 layout（俯视与外包尺寸）、axon（轴测）、hero（主视）、front（正视）、side（侧视）、detail（细节）、night（夜景）。focus 为局部镜头中心 X、Y、Z 及取景跨度。limit 可缩减默认清单，显式指定的视角超限时停止。按 check、plan、run、finish 顺序调用。非住宅的 PDF 仅用于提取参考信息，暂不支持复杂异形图纸的自动还原、工程级曲面或生产加工图。

## 住宅按需选图

从仓库根目录用 `sh start.sh check --project examples/demo` 复核两层案例。楼梯与墙体或楼板相交时，建模前退出 2。有可定位的 PDF 时查看 reports/平面复核建议.pdf。先核对建模假设，确认布局冲突则先修订平面副本，通过复核后再执行 run 和 finish。需要传统 ZIP 时可改用 package，默认只打包精选图，--edit 加最终模型，--pdf 加图册，--full 生成全量工作视角。旧版概念图不代表本次复核结果。户型图中文字体默认使用 macOS 黑体，其他系统请用 AUTODESIGN_FONT 指向本地中文字体。用同一预设复跑。

可选项目根目录 brief.json。默认根据实际楼层、功能区选片。只要每层尺寸图时按层指定 views，例如 {"views":["plan_F1","plan_F2"]}。只做客厅用 {"domain":"interior","rooms":["living"]}。只做外观用 {"domain":"facade"}。可设 floors、limit，超量报错。选图约束作用于交付视角，不删除基础几何。技术数据保留在工作区。布局示意仅供概念交流。

录屏完成后 sh start.sh movie examples/demo 可导出视频，Blender-MCP.mp4 以 24fps 展示完整窗口操作帧，AutoDesign-20s.mp4 是 1920×1080 横屏无字版，16 秒视口实录加 4 秒项目渲染。光标在 Blender 内实时绘制，两版均直接使用录制帧，录制期间请勿重播或更改窗口。

## 可选的手动验证

在解压目录执行。Windows PowerShell 将 `sh start.sh` 换为 `& .\start.ps1`。以下 private 代表自建项目，命令示例中的 autodesign 代表同一启动器。运行项目时请传绝对路径。

```sh
sh start.sh doctor
sh start.sh check --project examples/demo
sh start.sh plan --project examples/demo
```

## 发行说明

本包为本地源码，未包含 Blender、Python 环境、客户图纸或第三方二进制文件。成果限于概念方案。购买前需了解 PDF 复核需要人工参与，自动检查不覆盖结构、净高和施工合规。使用的 PyMuPDF 提供 AGPL 与商业授权两种路径，商业分发前需确认适用条件，详见 [Artifex](https://artifex.com/licensing/)。third_party/dependencies.lock.yaml 记录本次 macOS 安装的依赖元数据，review 表示待核实。发行前另核对 PyMuPDF Layout、PyMuPDF4LLM 及视频编码器的实际许可。

## 住宅输入

每个项目使用独立目录。仅将原件和数据放在 input/。workspace/ 与 reports/ 由本工具管理，复跑会更新其衍生文件，需保留版本时先使用独立项目目录。不要在同一项目并发运行。

- 可直接提供 input/building.json。见 examples/demo/input 与 schemas。坐标以正面左角为原点，毫米，向右为 x，向后为 y，向上为 z。墙以无重叠正交多边形表达，门窗处预留缺口。开口为 [类型,x,y,X,Y]，房间为 [唯一ID,x,y,X,Y]，楼板按 size 矩形扣除 holes。楼梯支持右、后两跑（一个平台）和右、后、左三跑（两个平台）。两跑按各跑踢面数填写 runs，rise 使用层高除以总级数的未取整值。
- PDF 路径使用 autodesign architecture inspect --project private --input 'input/图纸.pdf'。核对 workspace/design/page*.png、raw.json。提供 review.json，沿用 Building 字段，逐层省略 walls 和 elevation，按页序提供宽深、房间、开口、楼梯与假设。每页一层，目标是深色正交实心墙，按总宽定标，深度偏差超过 5 mm 拒绝，坐标吸附到 10 mm。运行 architecture parse 后查看 overlay*.png。青色为墙，橙色为洞口。扫描图、复杂图框、细线和多户不能直接套用。DXF 仅提取单位和展开块后的 LINE；DWG 无转换器。
- input/style.json 按示例写配色、依据、模式和选择。参考图由 Codex 目读。模式 bands 为横檐，fins 为角格栅，portal 为门头和上层实墙木饰。depth 为毫米。装修配色和构件库有限。
- 可选 furniture.json 按房间列出 [类型,x,y,X,Y,高]，可用 bed、cabinet、table、chair、sofa、media、counter、sink、wc、shower、planter。未指定时根据 living、bed、master、bath、kitchen 加可选数字后缀试排。通道和门扇须人工复核。可选 cameras.json 以视角名覆盖 pos、target（米）和 lens（毫米）。
- 常用命令为 architecture build --stage base、architecture facade preview --all、architecture facade select --variant V02、architecture interior build、architecture compose、architecture render --preset standard、architecture export --formats blend,glb。每条附 --project 目录。run --select-variant V01 仅本次指定，持久选择用 facade select。切换后运行 run 统一更新方案和报告。
- preview 为 960×640、5 采样，standard 为 长边 2560、7 采样，high 为 3840×2560、48 采样。high 尚未实测。用同一 --preset 运行 run、resume、repair、package。候选保持预览。高档检查剩余空间，进程限时一小时。缺 Blender 时检查 BLENDER，Metal 初始化失败需在允许访问图形设备的本机环境运行。详细日志见 workspace/blender.log。

## 结果

reports/contract.json 列出视图。workspace 下有 design、models、renders、white、candidates、proposal.pdf。validate 对照上次完整运行，重开模型并检查原件、尺寸、投影、图像及嵌图页。resume 和 repair 按模型指纹与逐图哈希补跑，异常退出可从已登记的场景恢复。package 生成 reports/精选概念稿.zip，按私有资料管理。图像或模型失败不打包。BLOCKED、NEEDS_REVIEW 均不进入正式 output。

## 前台建模与 MCP 实录

先用 run 生成 workspace/planned.json。前台模式读取这个已生成的几何计划，独立创建可编辑网格与时间轴，不覆盖正式工程。启动器已包含前台与录制依赖。

```sh
autodesign live start --project private
autodesign live pause --project private
autodesign live resume --project private
autodesign live status --project private
autodesign live replay --project private
autodesign live record --project private
```

CLI 用官方 SDK 启动本地 stdio MCP 服务并调用 blender_draw，再通过项目内 JSON 指令与 Blender 主线程定时器通信。没有网络监听或任意脚本执行接口。也可让 MCP 客户端以 .venv/bin/python -m autodesign.live 项目绝对路径 启动，工作目录为本仓库。未改动全局 MCP 配置。

窗口左上方显示阶段和进度，Pause、Resume、Replay 控制时间轴。黑色白边箭头光标沿构件投影位置移动，按任务最多 15 条，错开起停，靠近时收缩避让。光标是操作轨迹可视化，模型按顺序生成。status 的 count/total 表示构件进度，captured/samples 表示取帧进度，小任务每个构件可有多帧。完成后可拖动时间轴，游标跟随自动播放。record 会新开窗口，逐步保存 Blender 窗口 PNG 和 cursor.jsonl 到 workspace/live/takes/独立编号，等待 status 显示 complete 再使用素材。录制中避免缩放窗口、切换工作区或重播。关闭该 Blender 窗口即可停止。场景是概念过程演示，渲染与交付请使用 models/house.blend。

## 许可证

项目源码采用 [MIT 许可证](LICENSE)。Blender 和第三方依赖遵循各自的许可证。
