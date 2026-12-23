# DST Web Panel

在一台 Linux 机器上运行《饥荒联机版》专用服务器，并通过网页管理森林、洞穴、玩家、Mod、存档和系统配置。

面板支持从空环境开始部署：没有 SteamCMD、没有游戏文件、没有存档时，也可以通过首次向导完成安装、创建空存档、配置 Klei Token 和首次启动。

## 主要功能

| 模块 | 功能 |
| --- | --- |
| 首次部署 | 自动安装缺失的 SteamCMD 和 DST；创建并配置第一个空存档；配置 Token；生成并启动森林与洞穴 |
| 运行状态 | 分片与整机 CPU、内存、负载、运行时长、天数、季节和在线人数；资源图表与世界日志 |
| 服务器控制 | 启动、保存并停止、保存并重启；支持单个分片或整个集群 |
| 定时重启 | 每天按服务器本地时间执行，支持提前 0–30 分钟公告；服务器原本停止时跳过，不会自动开服 |
| 游戏更新 | 检查本地与 Steam 公开分支 Build ID，后台安装、更新或检查文件完整性，显示重试进度和 SteamCMD 日志 |
| 世界规则 | 按森林、洞穴可视化编辑规则；官方选项和中文名称从当前游戏脚本提取 |
| 规则兼容 | 规则目录与 Build ID 绑定并原子更新；外部更新后自动刷新；保留旧配置，明确标记已失效的选项值 |
| 生效状态 | 全局显示各存档的待生效修改；与最近一次完整启动的配置快照比对，改回已生效参数后自动撤销提示 |
| 控制台 | 执行 Lua 指令，提供保存、公告、回档、玩家救援等预设；每个账号可保存自己的快捷按钮 |
| Mod 管理 | 按创意工坊 ID 或链接添加、移除、批量启停和编辑配置；双分片同步；展示工坊详情；开服时由 DST 准备 Mod |
| 玩家管理 | 在线玩家、踢出、封禁、备注和三类名单；按存档记录历史玩家、首次见到和最后在线时间 |
| 存档管理 | 新建空存档、从备份新建、下载、上传替换、手动备份、恢复和删除；删除后可保留 ZIP 备份 |
| 配置迁移 | 在存档间迁移集群、世界、Mod 和名单配置；差异预览、名单合并、模板导入导出 |
| 服务器设置 | 按存档编辑名称、简介、密码、模式、人数、PVP 和无人暂停；管理 Klei Token 凭证库；生成直连代码 |
| 用户权限 | 唯一最高权限“服务器”身份，可转让；最多 5 个分组、19 项权限；登录限流、首次登录强制改密 |
| 运维记录 | 记录写操作的用户、时间、类型和结果；页面可查看、搜索最近 200 项，不保存密码、Token 或 Lua 指令正文 |

## 功能边界

- 面板同时只有一个“当前开服存档”，但可创建并编辑多个离线配置存档。总览、控制台和玩家管理始终作用于当前开服存档。
- 当前提供的是**世界规则**编辑器。地图大小、分支、任务集等**世界生成参数**尚未提供独立可视化编辑；新建世界使用存档中的现有配置或默认预设。
- 修改世界规则通常需要重启；世界生成参数不能用“重启后重新生成地图”理解。
- 创意工坊信息来自 Steam 公开接口。站内搜索、评论、收藏和订阅账号同步不在当前范围内。工坊更新时间不能直接证明本地 Mod 已过期。
- `ServerModSetup(...)` 由面板根据当前开服存档生成，DST 在开服时负责下载或更新创意工坊 Mod。本地 Mod 仍需自行放置到游戏 Mod 目录。
- 面板 ZIP 备份/恢复是整目录替换；控制台回档使用游戏自己的快照。配置模板不包含世界进度。
- 上传 ZIP 会检查文件结构、大小、路径安全及 `cluster.ini`，但不会完整证明它是可运行的 DST 世界。上传前应确认来源，重要存档建议先停止服务器并创建备份。
- 没有“下载完整存档”权限的分组，下载的 ZIP 不含 Klei Token 和进服密码，并使用新的分片密钥。

## 环境要求

- 推荐 Ubuntu 24.04 LTS，x86-64；其他使用 systemd 的 Debian/Ubuntu 版本需自行验证
- 建议至少 2 核、4GB 内存
- Python 3.10+
- Node.js 22+ 与 npm，用于从源码构建前端
- 约 10GB 初始磁盘空间；游戏、Mod、日志和备份增长后需要更多空间

`setup_root.sh` 会安装游戏运行库、tmux、curl、unzip 和 Python venv，但不会安装 Node.js。构建前端前需要自行准备 Node.js 22+。

## 目录结构

```text
dst-server/
├── setup_root.sh                  # root 环境准备与 systemd 安装
├── download_dst.sh                # 可选：通过命令行安装 SteamCMD 与 DST
├── steamcmd/                      # 运行期下载，不纳入 Git
├── dst/                           # DST 安装目录，不纳入 Git
└── panel/
    ├── dst-panel.service.example  # systemd 模板
    ├── backend/                   # FastAPI 源码、测试与规则提取工具
    ├── frontend/                  # Vue 3、Element Plus 与构建产物
    └── data/                      # SQLite、备份、规则目录和运行配置，不纳入 Git
```

存档位于 `~/.klei/DoNotStarveTogether/<存档目录>/`。游戏分片运行在独立 tmux 会话中；systemd 使用 `KillMode=process`，重启或停止面板不会结束游戏分片。

## 首次安装

### 1. 克隆仓库并准备系统环境

```bash
git clone https://github.com/TotemDrY/dst-server-panel.git dst-server
cd dst-server
sudo bash setup_root.sh
```

脚本会创建 `steam` 用户（若不存在）、配置 2GB swap、安装并启用 `dst-panel` systemd 服务。需要调整 swap 大小时，请在执行前修改脚本。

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

### 4. 启动面板

```bash
sudo systemctl restart dst-panel
sudo systemctl enable dst-panel
```

防火墙和云安全组需要按实际访问范围放行：

- TCP `8080`：网页后台
- UDP `10999`：森林
- UDP `10998`：洞穴

### 5. 登录并完成首次向导

打开 `http://<服务器IP>:8080`。

- 初始账号：`host`
- 初始密码：首次启动且无用户时随机生成，保存在 `panel/data/INITIAL_ADMIN.txt`
- 首次登录后必须修改密码；修改后建议删除初始密码文件

```bash
cat panel/data/INITIAL_ADMIN.txt
# 修改密码并完成初始配置后：
rm panel/data/INITIAL_ADMIN.txt
```

面板启动时不会自动创建默认存档。首次向导按以下顺序执行：

1. **安装服务端**：自动下载缺失的 SteamCMD 和 DST，并生成世界规则目录。
2. **创建空存档**：设置名称、进服密码、最大玩家数和游戏模式。
3. **配置凭证**：粘贴从 [Klei 游戏服务器页面](https://accounts.klei.com/account/game/servers) 获取的 Token。
4. **启动世界**：生成并启动森林与洞穴，等待两个分片报告就绪。

如果游戏已经安装，安装步骤会自动标记完成。世界规则可在启动前进入“世界设置”继续调整。

### 可选：通过命令行预装游戏

希望在打开面板前下载游戏时，可执行：

```bash
./download_dst.sh
cd panel/backend
.venv/bin/python tools/extract_settings_catalog.py
cd ../..
```

`download_dst.sh` 会自动准备 SteamCMD，并安装或校验 app `343050`。游戏文件约 4GB。

## 日常使用

### 当前开服与配置存档

- “总览、控制台、玩家”操作当前开服存档。
- “世界设置、模组、服务器设置”编辑页面顶部选中的配置存档。
- 切换配置存档不会切换开服目标；开服目标在“存档”页面更改，并要求服务器停止。
- 全局横幅会显示哪些存档存在待生效修改。只有森林与洞穴完整启动或重启成功后才清除；单分片操作不会误清除。
- 配置比对基线来自最近一次完整启动。现有运行服务器需要先完成一次完整启动或重启，之后“修改再改回”才能通过快照比对自动撤销提示。

### 游戏更新与规则兼容

- 游戏更新或完整性检查成功后，面板重新提取世界规则，然后才将任务标记为完成。
- 新目录通过临时文件原子替换；生成失败时保留旧目录，并在世界设置页显示错误。
- 面板启动和打开世界设置页时会比较游戏与目录的 Build ID，因此外部 SteamCMD 更新也能被检测并刷新。
- 新增规则使用默认值；已有覆盖值优先；删除的规则和 Mod 自定义键不会被自动清除。
- 当前版本已删除的选项值显示为“旧值”，需要用户主动选择新值。
- 目录元数据包含解析警告；未能识别的规则不会被静默视为已完整支持。

### 定时重启

在“设置 → 定时重启”中配置每日执行时间和提前公告。定时任务只重启正在运行的服务器；停服、正在更新或已有启动/重启任务时会跳过并留下运维记录。

### 玩家历史

当前开服存档的在线玩家会按 Klei ID 记录。后台每分钟采样，打开玩家页也会更新。历史记录按存档隔离，支持名称或 ID 搜索、备注以及加入白名单或黑名单。

### 运维记录

具有用户管理权限的账号可以打开“记录”页面。普通登录、退出和只读查询不记录；写操作记录结果，但不保存请求正文。

## 日常维护

```bash
systemctl status dst-panel            # 查看面板服务状态
journalctl -u dst-panel -f            # 查看面板日志
tmux ls                               # 查看游戏分片会话
sudo systemctl restart dst-panel      # 重启面板，不停止游戏分片
```

前端源码修改后：

```bash
cd panel/frontend
npm ci
npm run build
```

后端源码修改后：

```bash
sudo systemctl restart dst-panel
```

运行后端测试：

```bash
cd panel/backend
.venv/bin/python -m unittest discover -s tests
```

## 公网 HTTPS

面向公网时，建议使用 Nginx 或 Caddy 提供 HTTPS，并反向代理到 `127.0.0.1:8080`。代理需要传递 `Host` 和 `X-Forwarded-Proto`；面板会在 HTTPS 请求下为会话 Cookie 添加 `Secure` 属性。

建议仅对本机或内网开放面板端口，由反向代理承担公网访问。不要在公网长期使用明文 HTTP 管理后台。

## 版本控制与迁移

`panel/data/`、DST、SteamCMD、虚拟环境、`node_modules`、前端 `dist`、日志和本地管理脚本不纳入 Git。迁移到新机器时，需要重新安装依赖并构建前端，再通过存档 ZIP 恢复世界和配置。

## 许可证与第三方素材

项目原创代码使用 [MIT License](LICENSE)。本项目是免费的非官方工具，与 Klei Entertainment 无隶属或背书关系。

Klei 素材依据其 [Mod & Player Creation Policy](https://www.klei.com/mod-player-creation-policy) 用于免费的公开 Player Creation，不随 MIT 许可证授权。字体和其他第三方组件见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
