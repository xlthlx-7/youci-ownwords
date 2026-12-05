# 外出使用：Tailscale + 有词

适用设备：家中的 Mac + iPhone 13 mini / iOS 26。学习数据和识别服务继续留在电脑，手机通过私有网络访问。不需要域名、路由器端口映射、付费服务器或 Apple 开发者账号。

## 1. 你需要完成的安装与登录

1. Mac 安装官方 [Tailscale Standalone 客户端](https://tailscale.com/download/mac)（官方推荐），按引导允许网络扩展/VPN 配置，并登录自己的个人账号。如命令找不到，可在客户端设置中启用 CLI integration。项目也能识别 `/Applications/Tailscale.app/Contents/MacOS/Tailscale`。
2. iPhone 在 App Store 搜索官方 Tailscale，安装后**登录同一个账号**，允许添加 VPN 配置并开启连接。这里的 VPN 用于连接自己的设备，不需要设置出口节点。
3. 在 [Tailscale 设备列表](https://login.tailscale.com/admin/machines)确认 Mac 和 iPhone 都在线。个人使用选择 Personal 方案。
4. 保持 Mac 的 Tailscale 连接。如果没有 `.ts.net` 设备域名，在 [DNS 设置](https://login.tailscale.com/admin/dns)启用 MagicDNS。首次 Serve 启动如要求启用 HTTPS，打开它输出的官方授权链接，在自己的后台完成确认。HTTPS 证书的设备完整域名会进入公开证书透明度日志，使用中性的设备名即可；这不代表应用内容公开。

账号登录、系统 VPN 授权和 HTTPS 后台确认需要你操作，不要把密码、登录凭证或授权密钥发到聊天中。

## 2. 启动电脑服务

在项目根目录，Node 24：

```sh
nvm use
npm run remote:check
npm run remote
```

`remote:check` 是启动前检查：确认连接和域名，并拒绝覆盖已有 Serve/Funnel 配置。检测失败会说明原因，不会自动清空其他服务。

`remote` 自动构建、迁移数据库、复用健康的 worker（没有则启动一个），启动受保护的本地后端 `127.0.0.1:8765`，然后以前台模式启动：

```sh
tailscale serve --https=443 http://127.0.0.1:8765
```

以 Tailscale 自己输出的 HTTPS 启动成功信息为准。手机访问地址为 `https://你的电脑.你的网络.ts.net`（以实际输出为准），不加本地 8765/8443 端口。不要直接代理开发环境的 8000/5173，它们不是这个受保护的远程入口。

**无需安装先前的个人根证书。** Tailscale Serve 自动管理受信任的 HTTPS 证书。只使用 Serve，不启用向公网开放的 Funnel；应用还会拒绝带 Funnel 标记的请求。

如电脑已有其他 Serve 配置，启动会停止并说明原因；先手动核对 `tailscale serve status`，不要盲目执行全局 reset。确认某个旧入口已不用后，可按官方文档用原命令加 `off` 关闭对应入口。

## 3. 配对和主屏幕入口

电脑另开终端，在项目根目录执行：

```sh
npm run remote:pair
```

手机开启 Tailscale，用 Safari 打开启动输出的 **.ts.net HTTPS 地址**，输入新配对码。配对码仅用一次、10 分钟有效，不需要每次打开都输入。

连接后，Safari「分享 → 添加到主屏幕」，名称为「有词」。旧局域网主屏幕入口不会自动变成新地址，请用新域名重新添加。主屏幕模式可能需要单独配对一次。

远程配对与局域网配对分开存储（`data/mobile-tailscale/` 与 `data/mobile/`），不会互相覆盖。学习数据、录音、AI 配置和 worker 则共用现有电脑数据。

```sh
npm run remote:revoke
```

此命令只撤销远程会话；如曾配对局域网入口，使用 `npm run mobile:revoke` 单独撤销。手机设置页「断开连接」只退出当前浏览器会话。

## 4. 外出前和日常使用

- Mac 接通电源、保持开盖和联网，Tailscale 保持连接。
- `npm run remote` 需要持续运行，不要关闭该终端窗口。启动器在运行期间使用 `caffeinate -i` 阻止闲置休眠；不会更改永久电源配置，合盖/关机仍会中断。
- Ctrl+C 会停止本次后端、前台 Serve、防休眠进程及由本次启动的 worker；不会结束之前已存在的开发服务/worker。
- 重启电脑后，先打开/连接 Tailscale，再重新执行 `npm run remote`。目前没有安装登录自启动服务。
- 手机使用时开启 Tailscale。其他 VPN 可能冲突，遇到问题先检查其连接状态。
- 需要重启或停用时，先确认没有正在录音或识别的任务。

## 5. iPhone 13 mini / iOS 26 真机验收

以下必须实际使用手机完成，不能用桌面测试代替：

- [ ] **关闭 Wi-Fi，仅用蜂窝网络**，保持 Tailscale 开启，打开新 HTTPS 地址，无证书警告。
- [ ] 未配对时看不到个人学习资料，配对后能打开表达库和服务设置。
- [ ] 新的主屏幕图标与独立窗口正常，小屏幕无横向溢出、底部按钮不遮挡。
- [ ] 允许麦克风，录 10 秒英文；回听正常、实时字幕结束后保留、最终转写成功。
- [ ] 录 30–60 秒，核对开头结尾和最终文本。记录上传耗时与转写耗时，网络质量会影响它们。
- [ ] 录音中切后台/锁屏再返回：检查片段是否保留、只提交一次；iOS 强制挂起时不保证最后片段，优先在前台正常结束录音。
- [ ] 上传中暂时断网后有提示，恢复网络可重试，不重复计次。
- [ ] 关闭 Tailscale 后无法连接，重新开启后恢复；撤销会话后需重新配对。

## 排查与隐私

- 无法连接：检查两端 Tailscale 在线、Mac 没休眠、remote 终端仍在运行、手机蜂窝网络允许 Tailscale/Safari。
- `NeedsLogin` / `NeedsMachineAuth`：完成登录或后台设备批准。设备密钥过期后需重新认证；在官方设备后台管理，不在项目内自动关闭密钥过期。
- `502`：Serve 有入口但本地后端未运行，重新检查 remote 终端。服务启用前等待后端就绪，启动失败不自动切换到未保护的 API。
- `HTTPS_REQUIRED`：请求未经过 HTTPS Serve 或代理头异常；不要关闭校验。
- `.ts.net` 域名变化：重启 remote，旧远程会话会撤销，用新域名重新配对和添加主屏幕。
- 服务仅监听回环地址，只有本机可信代理转发的 HTTPS 协议头被接受；浏览器写请求还要匹配精确 Origin。配对设备具有全部个人资料和服务设置权限，没有多用户角色隔离。
- 仍需保护自己的 Tailscale 账号和设备。如果共享 tailnet，其他成员可能到达登录页；应用配对仍是额外的一道访问控制。

官方参考：[macOS 安装](https://tailscale.com/docs/install/mac)、[iOS 安装](https://tailscale.com/docs/install/ios)、[Serve](https://tailscale.com/docs/features/tailscale-serve)、[Serve CLI](https://tailscale.com/docs/reference/tailscale-cli/serve)。
