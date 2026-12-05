# 个人服务器部署与 CI/CD

## 架构和入口

目标：Ubuntu 22.04 x86_64、4 vCPU / 16 GB RAM，公网 IP `121.43.242.50`。使用 `https://121.43.242.50`；Nginx 提供 HTTPS，Certbot 申请并自动续期 Let's Encrypt shortlived 公网 IP 证书（约六天有效期）。无需在 iPhone 安装根证书。证书签发和续期依赖 80/443 入站与 ACME 出站可达；IP 变化需重新配置。证书成功不代表云平台免除网站接入/备案要求，以阿里云实际规则为准。

- Nginx 是唯一公网 Web 入口，后端只监听 `127.0.0.1:8000`。
- API 和 worker 以 `ownwords` 系统用户运行，systemd 启动、自动重启，不使用 root 处理学习请求。
- 证书保存在 `/etc/letsencrypt`，由 root 管理，应用用户不能读取私钥。`ownwords-cert-renew.timer` 每十二小时检查续期并重载 Nginx。
- 浏览器写请求验证精确 Origin；仅信任回环代理的 HTTPS/客户端地址头。
- 页面、API、服务配置和录音都需要先配对，只有登录页和固定主屏幕图标公开。
- 本产品仍是单用户：配对后的设备共享所有资料及 API 设置，没有多用户权限隔离。

## API 自定义与语音

「设置 → AI 与语音服务」保留地址、模型、密钥配置。密钥只保存在服务器 `service-settings.json`（0600），响应只返回已配置状态；空密钥保留已有值，显式清除才删除。发布不会覆盖此文件。

请求从服务器访问用户填写的服务地址，因此配置的供应商必须从杭州服务器可达，并支持本项目兼容的接口。首次部署不复制电脑的 API 密钥，用户登录后自行配置；没有真实 AI 配置时不会伪造生成/反馈成功。

语音沿用 whisper.cpp，最终转写 small.en-q5_1，近实时预览 base.en-q5_1；模型放 `/opt/ownwords/models`，不进 GitHub/发布包。FFmpeg 处理浏览器音频，电脑原路径不再适用于 Linux。录音/本地模型在服务器处理；用户确认后的文字仍可能发往所配置的文本 AI。

## 目录

- `/opt/ownwords/releases/<commit SHA>`：程序与各版本虚拟环境。
- `/opt/ownwords/current`：当前版本符号链接。
- `/var/lib/ownwords`：数据库、录音、API 设置、服务器配对会话、备份。
- `/etc/ownwords/app.env`：运行配置；`public-ip`：入口 IP；`auto-update` 文件存在时允许自动发布。
- `/var/lib/ownwords-deploy`：root 管理的发布状态和失败版本标记。
- `/usr/local/sbin/ownwords-admin`、`ownwords-deploy`：root 拥有的运维工具，应用代码不能自行更改 root 发布逻辑。

## 日常使用

服务器执行（通过 SSH 或阿里云 Workbench）：

```sh
sudo ownwords-admin pair     # 生成十分钟、仅一次有效的配对码
sudo ownwords-admin status   # 当前 commit 与数据库/worker 健康状态
sudo ownwords-admin backup   # 数据库、引用录音、API 设置和会话配置
sudo ownwords-admin revoke   # 立即使全部服务器会话失效
```

本机专用 SSH 密钥位于被 Git 忽略的 `outputs/deploy/ownwords-admin`，主机指纹保存在同目录 `known_hosts`，不要提交/分享私钥。首次部署后的本机可使用：

```sh
npm run server:status
npm run server:pair
npm run server:backup
npm run server:revoke
```

手机 Safari 打开 HTTPS 地址，输入配对码，再「分享 → 添加到主屏幕」。主屏幕与 Safari 可能需要各配对一次；会话固定 30 天。录音仍需前台使用，强制挂起时不能保证保留最后片段。

## CI/CD：测试后发布，服务器主动拉取

`.github/workflows/server.yml`：

1. PR 和 main 执行锁定依赖的后端测试、部署安全测试、前端类型检查/测试、辅助脚本测试和构建。
2. 仅 main 测试通过后，按白名单打包后端与构建后的前端，生成 SHA-256 校验文件。
3. 发布不可变 `server-<完整 commit SHA>` GitHub Release。包里不含 `.env`、API 设置、数据库、录音、SSH 私钥或模型。
4. 服务器每十分钟主动检查 GitHub 最新 server Release，校验来源 URL、版本、SHA-256 和解包路径，再以应用用户安装依赖。Python 依赖默认使用阿里云 HTTPS 镜像；从原 uv.lock 导出精确版本和哈希，安装时强制校验哈希，不重写锁文件。可在 root 管理的 `/etc/ownwords/package-index` 中配置其他 HTTPS 软件源。
5. 停止 API/worker，备份旧数据库和引用录音，执行迁移，切换 current，启动并检查数据库和 worker。
6. 健康检查失败时恢复旧程序及升级前数据库，暂停自动更新，保留失败版本待排查。依赖下载失败发生在停机之前，不影响旧服务。

这里不向 GitHub 保存 SSH/root 密钥，不开放 GitHub Runner 到 22 端口。发布包校验基于受信任的 GitHub 仓库和 HTTPS；它不是一套独立的离线签名系统，仓库写权限也就是应用发布权限。

首次服务器引导由当前本机通过 SSH 完成；原 GitHub Pages 介绍页工作流继续独立运行。

```sh
sudo systemctl status ownwords-update.timer
sudo journalctl -u ownwords-update.service -n 80 --no-pager
sudo ownwords-admin update  # 立即检查一次，无需等十分钟
sudo rm -f /etc/ownwords/auto-update  # 暂停拉取；不停止当前应用
sudo touch /etc/ownwords/auto-update # 恢复允许拉取
```

自动更新通过 GitHub 官方资产 API 下载（Accept: application/octet-stream），同时核对发布包内校验文件与 GitHub API 提供的摘要，避免依赖较慢的发布页面下载连接。下载遇到连接中断或内容不完整时最多重试三次；仍失败则保留当前版本，下一轮定时检查再试。日志中可排查，不会退回未鉴权开发入口。首次安装不自动升级 root 运维脚本、Nginx/Certbot、Python 或 Whisper；这些基础设施更新要单独评审安装。

## 备份与回退

每天 03:30 运行一次数据备份，每次部署迁移前也备份。备份目前仍在同一块服务器磁盘上，不能防止整机/磁盘丢失，应另行复制到自己的受控存储；备份中的 configuration 含密钥和会话信息。

```sh
sudo ownwords-admin rollback
```

仅可回退到上次成功发布所记录的旧程序及对应数据库快照。回退后自动发布暂停；**快照之后新增的练习记录不在恢复后的数据库里**，手动回退前先做一次备份。不要只切代码而忽略数据库版本。

发布会有短暂停机，不承诺零停机。旧程序、虚拟环境和备份保留以便回退，需定期观察磁盘空间；当前没有自动删除备份，避免未经确认删除学习资料。

## 验收

自动测试/服务器测试不代替 iPhone 13 mini / iOS 26 真机验收：确认蜂窝网络 HTTPS、麦克风许可、10 秒和 60 秒录音、字幕保留、最终转写、网络失败重试以及主屏幕窗口布局。没有真实供应商配置时，文本 AI 联调仍待用户配置后完成。

## 下载链路与离线引导

国内镜像只替换包下载来源，不替换证书颁发机构。证书申请/续期仍访问 Let's Encrypt 官方 ACME 服务。GitHub 大文件慢并不表示服务器 CPU 或内存不足，也不能仅凭超时认定具体线路故障。

本机下载后 SSH 上传适用于公开模型和安装包，传输前后核对官方 SHA-256；不要使用来历不明的代理站下载可执行程序。此次 Whisper 模型经 SSH 传入，Nginx 使用 Ubuntu 软件源，Certbot/Python 包使用国内 HTTPS 镜像；不再依赖 Caddy 安装包。CI 发布包约数百 KB，不包含模型或工具安装包。若 GitHub 资产拉取暂时失败，现有服务继续运行，稍后重试。
