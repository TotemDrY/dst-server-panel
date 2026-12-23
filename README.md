# DST Web Panel — 饥荒联机版服务器 + 网页管理面板

在一台 Linux 机器上同时运行 DST 专用服务器（森林 + 洞穴双分片）和网页管理面板。

## 功能

| 模块 | 说明 |
| --- | --- |
| 运行状态 | 分片/整机 CPU、内存实时监控图表，天数/季节/在线人数，服务器日志查看 |
| 服务器控制 | 一键启动 / 停止（自动保存）/ 重启，支持单分片或整集群 |
| 游戏更新 | 检查本地与 Steam 公开分支 Build ID，停服后通过 SteamCMD 后台更新游戏或单独检查文件完整性 |
| 控制台 | 网页直接输入 Lua 指令；服务器管理、玩家远程救援与存档管理按钮（含森林/洞穴同步回档）；按账号保存自定义快捷按钮 |
| 世界设置 | 可视化编辑两个世界的世界设置，选项与官方中文名来自游戏脚本 |
| Mod 管理 | 按创意工坊 ID 或链接添加/移除，复选框批量启停并统一保存，可视化编辑 Mod 配置，启动时自动下载；展示工坊封面、简介、订阅数、版本标签与更新时间 |
| 玩家管理 | 在线列表（踢出/封禁/备注），白名单、黑名单、游戏内管理员名单维护 |
| 存档管理 | 打包下载、上传替换、手动备份、整档恢复、删除；从现有或已删除世界的备份直接新建存档 |
| 配置迁移 | 跨存档选择性同步集群、世界、Mod 和名单配置；差异预览、名单合并、配置模板导入导出 |
| 服务器设置 | 按存档编辑 `cluster.ini`，管理 Klei Token 全局凭证库与快速应用 |
| 设置 | 独立于存档的游戏更新、文件完整性检查与面板自动启动设置 |
| 用户权限 | 唯一服务器（全部权限、可改名、可转让）+ 最多 5 个可命名分组，按组配置 19 项权限；登录限流、首登强制改密 |

## 功能边界

- 面板同时只有一个“当前开服存档”，但可以创建并编辑多个离线工作存档；仪表盘、控制台和玩家管理始终作用于当前开服存档。
- 创意工坊信息来自 Steam 公开详情接口，按 ID 批量查询并缓存。站内搜索、评论、收藏和订阅账号同步不在当前范围内；工坊更新时间不能直接证明本地 Mod 已过期或兼容当前游戏版本。
- Mod 的启停与配置以本地 `modoverrides.lua` / `modinfo.lua` 为准，工坊接口不可用不会阻断这些本地操作。
- “面板备份/恢复”是整目录 ZIP 替换，“控制台回档”使用游戏自身快照；配置模板只迁移开服配置，世界进度仍通过存档 ZIP 迁移。
- 服务器身份全局唯一，只能通过转让产生；服务器组可重命名但权限固定。其他分组独立配置权限，等级仅用于排序。
- 没有“完整存档下载”权限的分组，下载的 ZIP 不含 Klei Token 和进服密码，并使用新的分片密钥；服务器默认拥有完整下载权限。

## 环境要求

- Ubuntu 24.04 LTS（其他使用 systemd 的 Debian/Ubuntu 版本需自行验证）
- x86-64，建议至少 2 核、4GB 内存，另准备约 10GB 磁盘空间
- Python 3.10+
- Node.js 22+ 与 npm
- 游戏存档和安装目录约需 5GB，后续 Mod 与备份需要额外空间

## 目录结构

```text
dst-server/
├── setup_root.sh                 # root 环境准备与 systemd 安装
├── download_dst.sh               # 自动准备 SteamCMD 并下载 DST
├── steamcmd/                     # 运行期下载，不纳入 Git
├── dst/                          # DST 安装目录，不纳入 Git
└── panel/
    ├── dst-panel.service.example # systemd 模板，安装时替换仓库路径
    ├── backend/                  # FastAPI 源码，.venv 在运行期创建
    ├── frontend/                 # Vue 3 + Element Plus，dist 在构建时生成
    └── data/                     # SQLite、备份与运行配置，不纳入 Git
```

游戏存档位于 `~/.klei/DoNotStarveTogether/<集群名>/`，分片运行在 tmux 会话中。systemd 单元配置了 `KillMode=process`，面板重启或停止不会结束游戏分片。

## 从 Git 克隆部署

以下命令在仓库根目录执行，脚本会自动使用实际仓库路径。

### 1. 准备系统环境

```bash
git clone https://github.com/TotemDrY/dst-server-panel.git dst-server
cd dst-server
sudo bash setup_root.sh
```

该脚本安装 32 位运行库、tmux、Python venv 等依赖，创建 `steam` 用户（若不存在）、2GB swap 和 systemd 服务。需要自定义 swap 大小时，请在运行前修改脚本。

### 2. 安装后端依赖

```bash
cd panel/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd ../..
```

### 3. 构建前端

```bash
cd panel/frontend
npm ci
npm run build
cd ../..
```

### 4. 下载 DST 并生成设置目录

```bash
./download_dst.sh

cd panel/backend
.venv/bin/python tools/extract_settings_catalog.py
cd ../..
```

`download_dst.sh` 会在缺少 SteamCMD 时自动下载，然后安装或校验 app `343050`。游戏文件约 4GB。

### 5. 启动面板

```bash
sudo systemctl restart dst-panel
sudo systemctl enable dst-panel
```

防火墙或云安全组需要放行：

- TCP `8080`：网页面板
- UDP `10999`、`10998`：森林与洞穴分片

打开 `http://<服务器IP>:8080`。初始账号为 `host`，初始密码见 `panel/data/INITIAL_ADMIN.txt`，首次登录后必须修改。随后在“服务器设置”页粘贴从 [Klei 服务器页面](https://accounts.klei.com/account/game/servers) 获取的 Token。

## 日常维护

```bash
sudo systemctl restart dst-panel      # 重启面板
systemctl status dst-panel           # 查看服务状态
journalctl -u dst-panel -f           # 查看面板日志
tmux ls                               # 查看游戏分片会话
```

前端源码修改后重新构建：

```bash
cd panel/frontend
npm ci
npm run build
```

后端源码修改后重启：

```bash
sudo systemctl restart dst-panel
```

## 公网 HTTPS 部署

面向公网时，建议使用 Nginx 或 Caddy 在面板前提供 HTTPS，并将请求反向代理到 `127.0.0.1:8080`。代理需要传递 `Host` 和 `X-Forwarded-Proto` 请求头；面板在 HTTPS 请求下会自动为会话 Cookie 添加 `Secure` 属性。面板端口可仅对本机或内网开放。

## 许可证与第三方素材

项目原创代码使用 [MIT License](LICENSE)。本项目是免费的非官方工具，与 Klei Entertainment 无隶属或背书关系。

Klei 素材依据其 [Mod & Player Creation Policy](https://www.klei.com/mod-player-creation-policy) 用于免费的公开 Player Creation，不随 MIT License 授权。字体和其他第三方组件的出处与许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 版本控制说明

`panel/data/`、DST 与 SteamCMD 安装文件、虚拟环境、`node_modules`、前端 `dist`、日志和本地管理脚本均不会纳入 Git。迁移到新机器时应重新安装依赖并构建前端，再按原部署流程恢复存档。
