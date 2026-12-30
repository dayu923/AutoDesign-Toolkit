# 工具与依赖

Python 版本、下载位置和校验值见 uv.lock。以下为 macOS arm64 本次实测直接依赖。Blender 另用 requirements-blender.txt。第三方包均按各自许可使用，本工具采用开源销售，许可范围见 [NOTICE](NOTICE.md)。

|组件|版本与许可|用途与检查|
|---|---|---|
|[Pydantic](https://github.com/pydantic/pydantic)|2.14.4 MIT|合同、IR、pytest|
|[ezdxf](https://github.com/mozman/ezdxf)|1.4.5 MIT|DXF 解析、模型空间、SVG 预览|
|[Shapely](https://github.com/shapely/shapely)|2.2.0 BSD-3-Clause，GEOS LGPL|边界拓扑、pytest|
|[PyMuPDF](https://github.com/pymupdf/PyMuPDF)|2.3 AGPL-3.0 或商业许可|A0 生成与重开、内置 CJK 字体；doctor pdf|
|[Pillow](https://github.com/python-pillow/Pillow)|13.0.0 MIT-CMU|图像解码与尺寸|
|[defusedxml](https://pypi.org/project/defusedxml/)|0.7.1 PSFL|DOCX/XML 解析|
|[filelock](https://pypi.org/project/filelock/)|4.7.0 MIT|项目互斥|
|[LibreDWG](https://github.com/LibreDWG/libredwg)|0.15 GPL-3.0，外部命令|doctor dwg 与 scripts/verify_dwg.py|
|[Blender bpy](https://pypi.org/project/bpy/)|5.3.1 GPL，独立 Python 3.13|doctor blender 和场景回归。几何体由脚本生成，无外部素材|
|[Codex Skills](https://developers.openai.com/codex/skills/)|CLI 0.180.0|个人和项目 .agents/skills 符号链接，quick_validate 与新目录试跑|

未接入第三方 CAD 技能、MCP、商业 AutoCAD、ODA 或插件打包。上游候选项目未全部审计，未证实其他平台和版本可用。
