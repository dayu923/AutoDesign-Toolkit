---
name: cad-io
description: AutoDesign Toolkit 专用 cad-io 阶段。核对 INSUNITS、候选边界句柄、外参、块、字体与转换警告。
---
核对 INSUNITS、候选边界句柄、外参、块、字体与转换警告。只有证据支持才选边界，保留原图。对照原生软件复核 DWG，失败保留 DXF 草稿。

带线性标注时先检查 T/.venv/bin/autodesign-dwg。LibreDWG 0.15 的 DXF 读入存在角度字段错位风险，按 README 构建辅助程序。用 T/.venv/bin/python T/scripts/audit_dwg.py 原件.dwg 结果.dwg 直接检查原始模型句柄和关键参数，保存 stdout。changes 非空时禁止归档，non_model_decrease 非空或 AcDs/对象警告时保持 unresolved，要求原生复核。CAD 预览跳过的 MTEXT 不能当作文字缺失证明。原始 DXF、转换副本和 DWG 分开检查。
