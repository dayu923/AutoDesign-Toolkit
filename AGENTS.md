# AutoDesign
- 使用 Python 3.12，运行 .venv/bin/pytest -q 和 .venv/bin/ruff check autodesign tests。
- input/ 只读。private/ 为本地图纸及其衍生物，不得提交或上传。样例使用 examples/demo。
- 平面来源、风格决策与 Blender 几何分离。新增设计规则要比较 base 投影、洞口、楼梯以及每个变体的基础对象。
- Blender 只运行仓库内审查过的脚本，关闭自动执行。改 backend.py 后用真实样例重开模型，检查渲染结果。
- 不将预览、自动验收或未确认的工程假设写为正式交付。
