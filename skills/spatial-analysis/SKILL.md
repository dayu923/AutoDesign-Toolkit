---
name: spatial-analysis
description: AutoDesign Toolkit 专用 spatial-analysis 阶段。核对分区多边形、连续交通面、植物和灯位。
---
核对分区多边形、连续交通面、植物和灯位。平面图层表达不能证明可达性、照度、风场或日照。缺地形、时间、北向、经纬度或遮挡数据时列缺口。

景观 SVG 的 subtype 支持 plan、zoning、traffic、sight、sunwind、elevation_data、green、lighting、detail、context0 至 context3、planting、paving、ecology、human。existing_features 的每条线用 points，每个标签用 point 和 label，坐标须先与设计对齐并附原图 handle。elevations 按坡向断面顺序给 point 与 z。views 为视点名到 [相机 xyz,目标 xyz] 的映射。analysis_notes 按 subtype 给简短图例。context2 是人群假设，context3 是概念推演，必须提供项目专属说明。仅以配置和现场证据支持的程度描述分析深度，检查可视范围、入口断面、铺装归类及图例。
