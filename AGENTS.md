# 开发约定

- 不修改 input，不提交真实图纸、原始任务书或含敏感内容的本地证据。示例来自本机，分享仓库前清理私有案例目录。
- 原文、建议和待确认项分开。新 handler 必须有独立文件解析校验、失败路径测试，不能凭后缀或状态通过。
- 更新模型同步 schemas，更新依赖同步 uv.lock。运行 .venv/bin/pytest -q、.venv/bin/ruff check src scripts tests，记录环境、跳过项和已知限制到 docs/IMPLEMENTATION_STATUS.md。
- 输出使用 UTF-8，外部命令使用参数数组和超时。专业合规、真实资料和人工复核不可由程序自行确认。
