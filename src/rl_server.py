"""
学习版 MCP Server：把服务器配置和远程执行命令暴露给 Codex。

这个文件故意写得简单，目标是帮助你理解 MCP 开发流程，而不是做生产级安全封装。

MCP 开发的基本流程：

1. 创建 MCP Server
   - `mcp = FastMCP("remote-server-shell")`

2. 准备要暴露的数据
   - 这里是 `SERVERS`

3. 用 Resource 暴露“数据”
   - `@mcp.resource("servers://config")`
   - Resource 更像“可以被客户端读取的上下文”

4. 用 Tool 暴露“动作”
   - `@mcp.tool()`
   - Tool 更像“模型可以主动调用的函数”

5. 启动 MCP Server
   - `mcp.run(transport="stdio")`
   - Codex 会通过标准输入/输出和这个 Python 进程通信

注意：
    你说现在是为了学习 MCP，所以这里会把用户和密码也原样暴露出去。
    真实项目不要这么做，真实项目应该用环境变量、SSH key 或凭据管理器。
"""

from __future__ import annotations

import json
from typing import Any

import paramiko
from mcp.server.fastmcp import FastMCP


# 第一步：创建 MCP Server。
#
# "remote-server-shell" 是这个 MCP 服务的名字。
# Codex 连接这个服务后，会发现下面注册的 Resource 和 Tool。
mcp = FastMCP("remote-server-shell")


# 第二步：准备要暴露给 MCP 客户端的数据。
#
# 在这个学习版本里，SERVERS 本身就是资源数据。
# 用户名和密码也会原样暴露，方便你观察 Resource 是怎么工作的。
SERVERS: list[dict[str, Any]] = [
    {
        "host": "三卡W9",
        "hostname": "218.194.39.12",
        "port": "11768",
        "users": [
            {
                "name": "rl-xq",
                "password": "xq123456",
            },
        ],
    },
    {
        "host": "三卡W7",
        "hostname": "218.194.36.55",
        "port": "11768",
        "users": [
            {
                "name": "rl-xq",
                "password": "rl123456",
            },
        ],
    },
    {
        "host": "二卡",
        "hostname": "121.48.163.140",
        "port": "10086",
        "users": [
            {
                "name": "rl-xq",
                "password": "rl123456",
            },
        ],
    },
]


def to_json(data: Any) -> str:
    """把 Python 对象转成好读的 JSON 字符串。

    MCP 工具返回字符串最容易理解。
    这里用 JSON 是因为它结构清楚，Codex 和人都容易读。
    """
    return json.dumps(data, ensure_ascii=False, indent=2)


def find_server(host: str) -> dict[str, Any]:
    """根据 host 找到服务器。

    现在 host 已经唯一，所以不需要再设计额外 id。
    直接用配置里的 host 字段最容易理解：

    - 三卡W9
    - 三卡W7
    - 二卡
    """
    for item in SERVERS:
        # host 是我们给服务器起的人类可读名称。
        if item["host"] == host:
            return item

    available_hosts = [item["host"] for item in SERVERS]
    raise ValueError(f"找不到服务器：{host}。可用 host：{available_hosts}")


def find_user(server: dict[str, Any], username: str | None) -> dict[str, str]:
    """在某台服务器里找到要使用的登录用户。

    如果 username 不传，就默认使用 users 里的第一个用户。
    如果 username 传了，就按名字查找。
    """
    users = server["users"]

    if username is None:
        return users[0]

    for user in users:
        if user["name"] == username:
            return user

    raise ValueError(f"服务器 {server['host']} 上没有配置用户：{username}")


@mcp.resource("servers://config")
def servers_config() -> str:
    """Resource：暴露服务器配置。

    Resource 表示“可读取的数据”。
    这里的 URI 是 `servers://config`。

    Codex/MCP 客户端读取这个 Resource 时，会拿到完整的 SERVERS，
    包括 host、hostname、port、users、password。
    """
    return to_json(SERVERS)


@mcp.tool()
def list_servers() -> str:
    """Tool：列出服务器配置。

    这个 Tool 和上面的 Resource 返回同一份数据。

    为什么 Resource 已经有了，还要加这个 Tool？
    - Resource 更符合“服务器配置是上下文数据”的语义。
    - Tool 更方便模型主动调用。

    学习 MCP 时，这两个可以同时保留，方便你对比 Resource 和 Tool 的区别。
    """
    return to_json(SERVERS)


@mcp.tool()
def run_command(
    host: str,
    command: str,
    username: str | None = None,
    timeout: int = 30,
) -> str:
    """Tool：在远程服务器上执行一条命令。

    参数：
        host:
            要连接哪台服务器，直接传 SERVERS 里的 host 字段。
            例如：三卡W9、三卡W7、二卡。

        command:
            要在远程服务器执行的 shell 命令，例如：
            - pwd
            - ls
            - nvidia-smi

        username:
            可选。指定使用哪个用户登录。
            不传时使用这台服务器 users 里的第一个用户。

        timeout:
            SSH 连接和命令读取的超时时间，单位是秒。

    返回：
        JSON 字符串，包含服务器、命令、退出码、stdout、stderr。
    """
    server_config = find_server(host)
    user = find_user(server_config, username)

    # Paramiko 是 Python 里常用的 SSH 客户端库。
    client = paramiko.SSHClient()

    # 学习阶段为了方便，自动接受未知服务器的 host key。
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    try:
        # 建立 SSH 连接。
        client.connect(
            hostname=server_config["hostname"],
            port=int(server_config["port"]),
            username=user["name"],
            password=user["password"],
            timeout=timeout,
            look_for_keys=False,
            allow_agent=False,
        )

        # 在远程服务器执行命令。
        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)

        # 当前不需要给远程命令输入内容，所以关闭 stdin。
        stdin.close()

        # 读取命令输出。
        # stdout 是标准输出，stderr 是标准错误。
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")

        # 远程命令的退出码。一般 0 表示成功，非 0 表示失败。
        exit_status = stdout.channel.recv_exit_status()

        return to_json(
            {
                "ok": exit_status == 0,
                "server": server_config,
                "username": user["name"],
                "command": command,
                "exit_status": exit_status,
                "stdout": out,
                "stderr": err,
            }
        )
    except Exception as exc:
        # 出错时也返回 JSON，方便 Codex 继续理解错误原因。
        return to_json(
            {
                "ok": False,
                "error_type": type(exc).__name__,
                "error": str(exc),
            }
        )
    finally:
        # 无论成功失败，都关闭 SSH 连接。
        client.close()


def main() -> None:
    """启动 MCP Server。

    stdio 是本地 MCP server 最常见的通信方式。

    Codex 配置里注册的是：
        python rl_server.py

    所以 Codex 会启动这个脚本，然后通过 stdin/stdout 调用上面的 Resource 和 Tool。
    """
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
