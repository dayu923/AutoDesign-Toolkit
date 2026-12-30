"""Local stdio MCP bridge. Only the prepared project and fixed controls are exposed."""

import asyncio
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Literal
from .scene import blender
from .data import read, save

Action = Literal["record", "start", "pause", "resume", "replay", "status"]


def status(folder):
    file = folder / "status.json"
    if file.exists():
        state = read(file)
        if time.time() - state["heartbeat"] < 5:
            return state
    return {"state": "offline"}


def control(project: Path, action: Action):
    folder = project.resolve() / "workspace/live"
    if folder.is_symlink() or folder.parent.is_symlink():
        raise ValueError("unsafe workspace")
    folder.mkdir(parents=True, exist_ok=True)
    if any(p.is_symlink() for p in folder.iterdir()):
        raise ValueError("unsafe session")
    primary = folder
    target = primary / "active-take"
    if action != "record" and target.exists():
        take = uuid.UUID(target.read_text()).hex
        active = primary / "takes" / take
        if active.is_symlink() or active.parent.is_symlink():
            raise ValueError("unsafe recording")
        if status(active)["state"] != "offline":
            folder = active
    if action in ("start", "record", "replay", "resume"):
        from .check import check_orientation, stair_conflicts

        path = primary.parent / "planned.json"
        if path.is_file() and not path.is_symlink():
            planned = read(path)
            if stair_conflicts(planned["tasks"]["base"]["build"]):
                raise ValueError(
                    "历史模型存在楼梯冲突，先执行 check 并修订平面，再重新生成模型"
                )
            if not planned.get("domain"):
                check_orientation(planned, read(path.parent / "design/building.json"))
    current = status(folder)
    if action == "status":
        return current
    if action in ("start", "record"):
        if action == "start" and current["state"] != "offline":
            return current
        job = folder.parent / "planned.json"
        if not job.is_file() or job.is_symlink():
            raise ValueError("run the project first")
        if action == "record":
            folder = primary / "takes" / uuid.uuid4().hex
            folder.mkdir(parents=True)
        from .appearance import prepare

        prepare(folder)
        token = uuid.uuid4().hex
        script = Path(__file__).with_name("viewport.py").resolve()
        args = [
            *(
                ["-p", "18", "65", "1360", "810"]
                if action == "record" and sys.platform == "darwin"
                else []
            ),
            "--factory-startup",
            "--disable-autoexec",
            "--python",
            str(script),
            "--",
            "solid" if os.getenv("AUTODESIGN_VIEWPORT") == "solid" else "material",
            str(job),
            str(folder),
            token,
        ]
        binary = Path(blender()).resolve()
        if not binary.is_file():
            raise FileNotFoundError(binary)
        if sys.platform == "darwin" and binary.parents[2].suffix == ".app":
            subprocess.run(
                ["open", "-n", str(binary.parents[2]), "--args", *args],
                check=True,
                timeout=10,
            )
        else:
            with (folder / "viewport.log").open("a") as log:
                subprocess.Popen(
                    [str(binary), *args],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                )
    else:
        if current["state"] == "offline":
            raise RuntimeError("Blender offline")
        if action not in ["pause", "resume", "replay"]:
            raise ValueError(action)
        token = uuid.uuid4().hex
        tmp = folder / (token + ".tmp")
        save(tmp, dict(session=current["session"], action=action, token=token))
        os.replace(tmp, folder / "command.json")
    for _ in range(300):
        reply = status(folder)
        if reply.get("ack") == token:
            if action == "record":
                target.write_text(folder.name)
            return reply
        time.sleep(0.1)
    raise TimeoutError("Blender did not acknowledge command")


def server():
    from mcp.server.fastmcp import FastMCP

    app = FastMCP("autodesign-blender")
    project = Path(sys.argv[1]).resolve()

    @app.tool()
    def blender_draw(action: Action) -> dict:
        """Start visible Blender construction, read progress, pause, resume or replay the prepared project."""
        return control(project, action)

    app.run(transport="stdio")


async def client(project, action):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        cwd=str(Path(__file__).resolve().parents[1]),
        args=["-m", "autodesign.live", str(project.resolve())],
        env={
            **{
                k: os.environ[k]
                for k in ["PATH", "HOME", "TMPDIR", "AUTODESIGN_VIEWPORT"]
                if k in os.environ
            },
            "BLENDER": blender(),
        },
    )
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            result = await session.call_tool("blender_draw", {"action": action})
            if result.isError:
                raise RuntimeError(result.content[0].text)
            return result.structuredContent or json.loads(result.content[0].text)


def request(project, action):
    return asyncio.run(client(project, action))


if __name__ == "__main__":
    server()
