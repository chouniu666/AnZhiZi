# 安知子 · AnZhiZi（非官方，非商业）

安知子是一个 QQ 群助手，由 **QQ 接入端**提供 OneBot v11 通信，由 [AstrBot](https://github.com/AstrBotDevs/AstrBot) 加载插件。**已有可用的 OneBot v11 连接时，只装插件即可**，不必再启动一个接入端。

```text
Linux QQ ↔ QQ 接入端 ── OneBot v11 反向 WebSocket ──→ AstrBot（aiocqhttp）
                                                   └─ astrbot_plugin_anzhizi
```

箭头表示 QQ 接入端主动连接 AstrBot，消息和动作走同一条双向连接。插件在 AstrBot 进程内按命令运行，不另起服务、后台工作线程、定时任务或数据库。命令不调用大模型；可选的「老安」人格只给 AstrBot 原本就要发出的模型请求追加固定提示，不会主动发起对话。

## 安装与接线

1. 准备 AstrBot **≥ 4.24.2**，在「机器人」中启用 **OneBot v11**（`aiocqhttp`）。让 `/` 成为可用的命令前缀，并确认适配器使用 OneBot v11 的数组消息格式（`message` 为 segment array）。在 QQ 接入端的「OneBot 配置」中添加可收发动作的反向 WebSocket 客户端，填入 AstrBot 的实际地址和双方一致的强令牌。例如两个容器在同一个私有网络中、AstrBot 服务名为 `astrbot` 且使用默认端口时，填 `ws://astrbot:6199/ws`。容器内的 `127.0.0.1` 指向自己，不能指代另一个容器。
2. 将本项目的 `astrbot_plugin_anzhizi/` 整个复制到 **AstrBot 的** `data/plugins/`，使入口位于 `data/plugins/astrbot_plugin_anzhizi/main.py`。同时保留同目录的 `metadata.yaml` 和 `_conf_schema.json`。不要复制整个项目，也不要放到 QQ 接入端的 `/data`。AstrBot 容器通常把数据卷挂在 `/AstrBot/data`，请在对应的宿主机目录操作。
3. 在 AstrBot 插件页重载并启用「安知子」，必要时重启 AstrBot。先保持默认配置，在测试群发送 `/安知 群况` 和 `/安知 身份`，两次命令间隔超过 2 秒。检查 AstrBot 日志中的适配器连接状态及 QQ 里的实际回复。

## 配置

在 AstrBot 插件配置页保存。以下示例只在一个测试群启用人格和查询，**不授权任何写操作**。将 `123456789` 换为机器人自己的 QQ 号，将 `987654321` 换为群号；不要填 AstrBot 平台实例名或管理员 QQ 号。

```json
{
  "persona_groups": ["123456789:987654321"],
  "query_groups": ["123456789:987654321"],
  "managed_groups": [],
  "member_query_enabled": true,
  "group_stats_enabled": true,
  "group_files_enabled": true,
  "group_files_manage_enabled": false,
  "query_limit": 10
}
```

- 三个名单默认都是 `[]`，互不授权。每项精确匹配 `机器人QQ号:群号`，用英文冒号，无空格、无通配符。同一群换了机器人须单独配置。`persona_groups` 只控制人格，不控制基础命令或 AstrBot 原有的聊天开关。
- `query_groups` 命中后，**全群成员**都可使用已开启的查询，结果发回群里，可能包含 QQ 号、群名片、文件名和文件 ID。三个查询开关默认均为 `true`，请按需关闭。`query_limit` 默认 `20`，整数限制在 1–20；只限制显示条数，不限制接口读取量或统计人数。
- 只有确需群管时，才在 `managed_groups` 添加相应的 `机器人QQ号:群号`。`group_files_manage_enabled` 默认 `false`。**关闭文件查询不等于关闭文件删除**；要停用删除，请明确保持此开关为 `false`，并撤销接入端相应动作权限。

## 群内命令

仅处理 `aiocqhttp` 群消息，忽略私聊和机器人自身的命令。表中方括号表示可选参数，不要输入括号；关键词限一个，不含空白，最多 64 个可打印字符。

| 命令 | 作用 | 插件权限 |
| --- | --- | --- |
| `/安知` | 查看帮助 | 基础 |
| `/安知 群况` | 群名、当前人数与人数上限，缓存 30 秒 | 基础 |
| `/安知 身份` | 查询发送者在本群的 QQ 身份 | 基础 |
| `/安知 问道` | 随机抽取一道预设问题 | 基础 |
| `/安知 掷骰` | 随机 1–6 点 | 基础 |
| `/安知 成员 [关键词]` | 按昵称、群名片或 QQ 号筛选，显示名片或昵称及 QQ 号 | 查询名单 + `member_query_enabled` |
| `/安知 统计` | 按本次返回的成员名单去重，统计总人数、群主、管理员、普通成员及未知身份人数；不是发言统计 | 查询名单 + `group_stats_enabled` |
| `/安知 文件 [关键词]` | 按名称筛选根目录文件与文件夹，显示可识别的文件 ID，不递归、不下载 | 查询名单 + `group_files_enabled` |
| `/安知 禁言 QQ号 分钟` | 禁言本群其他普通成员，整数 1–30 分钟 | 群管 |
| `/安知 解禁 QQ号` | 解除本群其他普通成员的禁言 | 群管 |
| `/安知 文件删 文件ID 确认` | **不可恢复**，仅删除本群根目录唯一匹配的文件 | 群管 + `group_files_manage_enabled` |

基础命令不要求进入任何名单，仍受 AstrBot 本身的消息和命令规则约束。插件不提供 AI 自动审核、自然语言处罚、LLM 工具、踢人、全群禁言、文件上传或移动、定时巡检和定时推送。

## 写操作的权限边界

1. 当前机器人与群必须命中 `managed_groups`。发令者须**同时**是 AstrBot 管理员和当前 QQ 群群主或管理员。插件通过 `get_group_member_info` 请求最新身份（`no_cache=true`），核对群号和用户号；无法核实就不发出写动作。禁言和解禁还须核实目标为普通成员，不能是本人或机器人。
2. 只接受原始事件与当前机器人、群、发令者一致的**单段纯文本**，以 `/安知` 开头，参数间用一个半角空格。不要引用、转发、@、附图或加多余空格。删除时必须在同一条命令末尾写 `确认`，不会再弹出第二次确认。插件重新读取根目录，用完整文件 ID 精确匹配并核实 `busid`，不接受用户指定的 `busid`、模糊名称、文件夹或重复匹配。
3. 机器人账号在 QQ 中也要有相应权限。在 QQ 接入端 2.3.3 中，禁言和解禁需要 `set_group_ban`（`group-admin`），删除需要 `delete_group_file`（`group-files`）。只读部署不需要开启这两组。需要写入时优先按单个动作授权，例如通过 `extraActions` 仅允许所需额外动作；修改动作配置后重启 QQ 接入端。若启用了节点严格模式，还需检查节点允许列表。插件名单不限制其他客户端或插件。
4. 写请求超时或返回异常，不自动重试，也不向群里转发底层异常。**未确认不代表没有执行，「已提交」也不是执行成功的证明**；先在 QQ 中核对实际状态，再决定下一步。

同一机器人、群、发送者有 2 秒冷却，期间重复命令可能无回复。需访问 OneBot 的命令每群同一时间最多 1 个、每个插件实例最多 4 个，忙时不排队，单次处理超时 6 秒。插件仅在内存中保留有限的群况摘要、冷却和进行中请求标记，不保存名单、文件列表或聊天记录；AstrBot、QQ 接入端与 QQ 自身仍可能保存消息、日志及登录凭据。

## 可选：自建 Docker / Unraid 接入端

本目录的 `Dockerfile` **只构建 QQ 接入端**，固定使用上游 2.3.3 的 Linux x64 发行包及 Docker 启动脚本，校验下载摘要。只适用于 Linux amd64；构建需要支持 `ADD --checksum` 的 BuildKit 和网络访问。镜像不含 QQ、AstrBot 或本插件，不提供 VNC，也不会自动设置 OneBot 连接。

1. 推荐直接使用公开 GHCR 镜像 `ghcr.io/chouniu666/anzhizi:latest`；Unraid 使用 `unraid/my-anzhizi.xml` 作为用户模板即可自动拉取。若要本地构建，再在本项目目录运行 `docker build -t anzhizi:local .` 并把模板的 Repository 改回本地镜像。事先准备名为 `anzhizi` 的自定义 Docker 网络，并将 AstrBot 加入同一网络；已有网络可相应修改模板。
2. 自行取得并解包官方 Linux QQ x64，将包含可执行文件 `qq` 的目录**只读**挂载到 `/opt/QQ`，不是挂载 `.deb`。为 `/data` 准备独立、可写、归容器用户 `1000:1000` 所有的持久目录。不要复用其他服务的数据目录；备份须按敏感数据保管。模板保留非特权运行、1 GiB 共享内存和 90 秒停止宽限期。
3. 启动后在受信任的终端运行 `docker exec -it AnZhiZi neronet-login-qr` 扫码。模板把管理端口映射到宿主机 `127.0.0.1:5099`；异机访问先做 SSH 本地端口转发，再打开 `http://127.0.0.1:5099/`。首次登录按提示修改初始密码（容器内 `/data/bot/webui-initial-password.txt`）。不要公开管理端口、令牌、二维码或数据卷。
4. `docker inspect --format '{{.State.Health.Status}}' AnZhiZi` 查看容器健康状态。探针只检查容器内 `127.0.0.1:5100/` 是否返回 HTTP 200；等待登录时可能未就绪。即使 `healthy` 也不能证明 AstrBot 连接、插件加载或 QQ 动作权限正常。继续按上面的安装步骤接线并验证。

### 远程 GHCR 镜像

推送到 `main` 或 `v*` 标签时，GitHub Actions 会构建并推送 `linux/amd64` 镜像到 `ghcr.io/chouniu666/anzhizi`，并更新 `latest` 标签。Unraid 无需本地构建，`docker run` 的镜像名可直接写成：

```text
ghcr.io/chouniu666/anzhizi:latest
```

镜像仍不包含 QQ；`/opt/QQ` 必须只读挂载宿主机上用户自行取得并解包的官方 Linux QQ 目录。

### 私有开发镜像（内置官方 QQ）

如果只在自己控制的 Unraid 或开发环境使用，可以用 `Dockerfile.private` 构建 `anzhizi-private:latest`。QQ 目录通过 BuildKit 命名构建上下文传入，不会写入 Git 项目，也不会被公开 Actions 构建。目录根部必须直接包含可执行文件 `qq`：

```sh
docker build \
  --pull \
  --build-context qq='/mnt/user/appdata/anzhizi/client/opt/QQ' \
  --file Dockerfile.private \
  --tag anzhizi-private:latest \
  .
```

私有镜像已经内置 QQ，运行时删除公开镜像命令中的 `/opt/QQ` 只读挂载，并将镜像改为 `anzhizi-private:latest`。不要把该镜像推送到公开 GHCR；如果需要远程拉取，请使用你自己控制的私有镜像仓库并按其权限登录。

## 验证清单

从本项目目录使用 Python 3.11+ 运行离线检查，无需登录 QQ 或安装 AstrBot：

```sh
python -B -m unittest discover -s tests -v
python -B -m tests.measure
```

第一条使用模拟事件和动作响应检查命令、权限及失败路径；第二条模拟群况缓存和成员、统计、文件查询，报告导入后的 Python 分配量，不是容器 RSS、真实延迟或整机资源占用。离线通过不等于已在 Docker、Unraid 或真实 QQ 群部署成功。

- [ ] 在受控测试群先验证基础命令。默认配置下 `/安知 统计` 应提示未授权。
- [ ] 仅添加测试群到查询名单，验证成员筛选、统计和根目录列表；在未授权群复查查询仍被拒绝。
- [ ] 保持删除关闭，确认普通群成员及仅具单边管理员身份的人不能写入。实际写入测试只在获准的隔离群开展，使用自愿测试账号及可丢弃文件，并在 QQ 中核对结果。

## 许可与来源

安知子采用上游 QQ 接入端的**非官方、非商业**发行方式，不代表上游认可或担保。上游项目地址：<https://github.com/RinkaSK/NeroNet>。该上游软件**不是开源许可**。本构建仅调整外层 Docker 启动方式，不修改 Native 组件，不捆绑 QQ。公开再发行须满足许可第 4.2 节的全部条件；商业使用或其他超出许可的用途须事先取得上游书面授权。

使用前请阅读 [上游中文许可全文](LICENSES/NeroNet/LICENSE.zh-CN.md)、[英文许可](LICENSES/NeroNet/LICENSE) 和 [第三方声明](LICENSES/NeroNet/THIRD_PARTY_NOTICES.md)，保留原版权和许可声明。QQ、AstrBot 及其他第三方组件分别遵守其自身条款。
