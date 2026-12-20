# Shadowrocket Surf Rules

适用于 iOS Shadowrocket 的轻量配置。**默认直连，只有 `rules/proxy.list` 里的外网关键应用走代理。** DNS 首选阿里公共 DNS 的 DoQ（QUIC/UDP 853），不可用时退回阿里 DoT 与腾讯 DNSPod DoH。主配置包含广告域名规则，另有哔哩哔哩、微博、豆瓣、网易云音乐、QQ 音乐、高德地图六个可选开屏增强模块。

## 为什么默认直连

社区主流配置是「国内直连 + 国外代理」，最后一行写 `GEOIP,CN,DIRECT` 和 `FINAL,PROXY`：除了国内 IP，其余全部进节点。Hackl0us/SS-Rule-Snippet、ithtelab/sr-adblock 都是这个结构；Johnshall/Shadowrocket-ADBlock-Rules-Forever 同时提供两种版本，`sr_proxy_banad.conf` 是 `FINAL,proxy`，`sr_direct_banad.conf` 就是 `FINAL,direct`。

本项目原先也是默认代理。设备日志显示这种模式的维护成本落在国内这一侧：国内业务域名只要漏一条规则就会被送进节点，测试期两天里出现的就有微信统计 `badjs.weixinbridge.com`、夸克和通义 `*.qianwen.com`、字节上报 `*.ibytedapm.com`、阿里云盘、`*.mmstat.com`，还有 iCloud 私密中继的 OHTTP 流量（`ohttp-relay*.fastly-edge.com` 两天 1878 次），相当于把已加密的中继再套一层代理。这些都要靠每天补直连规则来收口，而漏掉一条的后果是「某张图慢」「某个页面显示异地内容」，不容易发现。

反过来的风险小得多：直连模式下漏配一个被墙域名，表现为一次打不开，补一条规则就好，而且被墙的服务集中在几十个已知大站。所以默认值改为直连，代理名单按服务分组、可以逐条审计，失败面是「已知的、可枚举的」那一侧。

`GEOIP,CN,DIRECT` 和局域网规则仍然保留在 FINAL 之前，把最后一行改回 `FINAL,PROXY` 就能恢复「境外全走代理」，国内和本地流量不受影响。

社区把这两种模式叫「白名单」和「黑名单」，方向容易读反：白名单是「名单里的境外域名直连，其余全部代理」（`FINAL,PROXY`），黑名单是「只有名单里的域名代理，其余全部直连」（`FINAL,DIRECT`）。本项目是后者。

默认直连最大的反对意见是「漏一个域名就打不开」。项目用两道检查收口：设备日志里「落到默认直连、但近期有过连接」的主机，以及把这些主机和 `Loyalsoldier/clash-rules` 的 GFW 清单做交叉核对。2026-12-12 首次交叉核对就从历史流量里补出了 `naver.com`、`deezer.com`、`ampproject.org`、`gravatar.com`、`linux.do` 和 `global.ssl.fastly.net`。

这台设备在大陆使用：GFW 清单收录的站点直连就是打不开，所以核对出来的缺口当天补进名单，不做「先观察」。列表里同时有香港银行、八达通、票务和运营商 App，它们需要香港出口，走日本节点反而失败，因此保持直连（见下一节）。

如果改到境外或想临时「境外全走代理」，把 `FINAL,DIRECT` 改成 `FINAL,PROXY` 即可，`GEOIP,CN,DIRECT` 继续兜住国内 IP。

## 路由顺序

| 顺序 | 内容 | 动作 |
| --- | --- | --- |
| 1 | `.cn`、Google 校时主机 | `DIRECT` |
| 2 | `rules/ads.list` 生成的广告主机（只允许精确主机名） | `REJECT` |
| 3 | `rules/proxy.list` 的外网关键应用：ChatGPT、Google/YouTube、GitHub 与开发工具、其他 AI 服务、社交资讯、短视频（TikTok）与 Steam 社区、影音、新闻、Tailscale/Raycast | `PROXY` |
| 4 | 本机、局域网、加密 DNS 端点 | `DIRECT` |
| 5 | `GEOIP,CN,DIRECT,no-resolve` | `DIRECT` |
| 6 | 其余全部 | `DIRECT` |

构建器会拒绝会让后续规则失效的写法：前面的规则不能覆盖后面规则的主机，广告规则不能是域名后缀、不能指向代理服务主机、不能落在 `.cn` 后面，同名规则不能出现在两个文件里。规则超过预算（代理 400 条、广告 500 条、配置 64 KiB）时直接失败。

## 导入和选节点

两种配置从同一套规则构建，分别选择一个导入：

- [兜底直连（原地址）](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/go1f-surf.conf)：未匹配规则的流量直连。
- [兜底代理](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/go1f-surf-proxy.conf)：未匹配规则的流量走当前节点；香港银行、交通及票务等已列出的本地服务保留直连。国内域名未必都能命中直连规则，使用时请留意。

1. 在 Shadowrocket 首页打开私人订阅的 `ⓘ → 过滤`，粘贴整行正则（保留两端的 `/`），保存后刷新该订阅。 [私人过滤规则](#私人过滤规则)
2. 在「配置」粘贴链接或导入下载好的文件，选择「使用配置」，并把「全局路由」设为「配置」。文件内已包含广告规则。 [go1f-surf.conf](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/go1f-surf.conf)
3. 在首页选择一个筛选后保留的节点。`PROXY` 使用首页当前节点，代理名单和 ChatGPT 共用它。若要固定使用当前节点，在全局路由设置中关闭「启用回退」。节点地区以实际出口为准。

如需更新 `GEOIP,CN` 使用的国家库，在 Shadowrocket 打开「设置 → GeoLite2 数据库 → 国家」，粘贴下载链接后点「更新」。默认可用客户端内置库。 [Hackl0us GeoIP2-CN Country.mmdb](https://raw.githubusercontent.com/Hackl0us/GeoIP2-CN/release/Country.mmdb)

加密 DNS 端点都使用 IP 地址：DoQ 与 DoT 先连 IP 再校验证书，冷启动不需要先解析解析器自己的域名。配置关闭系统 DNS 回退，覆盖 Shadowrocket 接管的 DNS 请求。

DoQ 是 2026-12-12 加上去的，端点是实测通过的：阿里 `223.6.6.6`、`223.5.5.5` 能完成 RFC 9250 标准的 `doq` ALPN 握手并正常应答（`scripts/probe_doq.py`，需 aioquic）；腾讯 `1.12.12.12`、`119.29.29.29` 以及 AdGuard、Google、Cloudflare 的 DoQ 从大陆网络握手都超时，所以它们没有进主配置。DoQ 排在 DoT/DoH 之前，只要它握手失败就自动回落到后面两个端点。`*.local` 和 `*.xiaopeng.*` 使用当前网络的系统解析器。

默认直连意味着这些以前要靠规则兜底的东西不再需要单独维护：微信图片与朋友圈、Apple/iCloud、国内银行与聚合支付、阿里云/腾讯云/百度云、小红书、京东、淘宝、飞书、DeepSeek、迅雷、国内影音与常用 App。名单里只在「必须经代理」时出现条目。

## 代理名单怎么维护

`rules/proxy.list` 是唯一需要日常追加的文件。每条规则必须能用日志或上游规则集解释：

- **从设备日志补。** `python3 scripts/daily_check.py` 会把「现在落到默认直连、但 24 小时内有过连接」的主机列出来，并标出它之前是否走过代理。明显被墙又没在名单里的，按服务分组补进去。
- **和 GFW 清单交叉核对。** 每日检查把近期访问过、当前直连的主机逐个对照 `gfw.txt`，命中就说明这条会打不开。这是默认直连模式下最直接的一道保险。
- **从上游规则集核对。** `tests/upstream-manifest.json` 登记了 blackmatrix7 等上游的 Shadowrocket 规则集，每日检查会报出「上游有、我们没有、并且本机近期访问过」的域名。上游只用来发现缺口，不直接分发内容。blackmatrix7 仓库已归档、多数清单停在 2025 年，所以检查会同时报出上游的陈旧程度，不能只依赖它。
- **共享第三方域名只精确到实际依赖的主机。** 例如 OpenAI 登录用的 `workos.com`、`challenges.cloudflare.com` 只写实际用到的子域，避免把别的服务一起带进代理。

## 手机 App 清单里的境外与香港服务

按「在这个手机上实际装了什么」把 App 分成三类，同一类走同一个策略：

| 类别 | 例子 | 策略 | 原因 |
| --- | --- | --- | --- |
| 地区受限或明显偏慢的境外服务 | ChatGPT、Claude、Gemini、Gmail、Google Maps、YouTube、X、Instagram、Facebook、Discord、Telegram、GitHub、TikTok、Steam 社区、Tailscale、eBay、Price.com.hk | `PROXY` | OpenAI / Anthropic 不支持香港出口，其余在跨境时会被拦或变慢 |
| 香港本地服务 | 汇丰香港、ZA Bank、八达通、Cityline、URBTIX、uutix、csl、Club Sim、麦当劳香港、Hotlink | 直连 | 需要香港出口 IP；大陆直连香港可用，走日本节点反而失败或触发风控 |
| 直连可用的境外服务 | App Store、TestFlight、Safari、Edge、Bose、Windy、Speedtest、GuitarTuna、Steam 商店、IKEA | 直连 | 大陆也能直连，绕代理只会更慢 |

TikTok 是唯一的取舍：它在港区本来能直连，但按出口 IP 决定内容地区。把它放进代理意味着看到节点所在地区的内容；如果只想看港区内容，从 `rules/proxy.list` 的「短视频与游戏平台」分组里删掉即可。

这三类的代表主机都写在 `tests/service-expectations.json` 里，测试会钉住「香港本地服务永远不走代理」，防止以后新增代理规则时误伤。

## 私人过滤规则

```text
/(?i)^(?!.*(?:免费|免費|下[载載]\s*[专專]用|香港|澳门|澳門|中国大陆|中國大陸|🇭🇰|🇲🇴|🇨🇳|(?:^|[^a-z])(?:hk|hkg|mo|mac|cn|chn|hong[ _-]*kong|macau|macao)(?![a-z])))(?=.*(?:日本|东京|東京|大阪|新加坡|狮城|獅城|美国|美國|🇯🇵|🇸🇬|🇺🇸|(?:^|[^a-z])(?:jp|jpn|japan|tokyo|osaka|sg|sgp|singapore|us|usa|united[ _-]*states)(?![a-z]))).+$/
```

## 六个 App 的开屏增强

默认配置无需安装证书。广告和业务共用主机的 App 可以按需导入下表中的模块。每个模块可单独开关，只改写列出的广告请求。使用模块需要打开 HTTPS 解密，并在设备上生成、安装及信任 Shadowrocket 自己的 CA。建议逐个启用，彻底退出 App 后做冷启动对照。不同版本可能调整接口，已缓存的广告也可能继续显示。

| App | 主配置 | 可选模块 |
| --- | --- | --- |
| 哔哩哔哩 | 广告接口域名 | [开屏列表和展示接口](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/modules/splash-bilibili.srmodule) |
| 微博 | 广告 SDK、素材和预载域名 | [微博主 App 广告预载接口](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/modules/splash-weibo.srmodule) |
| 豆瓣 | 基础通用广告拦截 | [豆瓣开屏下发、广告位和素材](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/modules/splash-douban.srmodule) |
| 网易云音乐 | 广告图片和视频域名 | [广告投放接口](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/modules/splash-netease-music.srmodule) |
| QQ 音乐 | 音乐广告平台域名 | [开屏图片路径](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/modules/splash-qq-music.srmodule) |
| 高德地图 | 广告接口域名 | [广告启动请求](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/modules/splash-amap.srmodule) |

豆瓣需要按需更新或导入模块，并在当前配置的「HTTPS 解密」内启用。模块的解密范围是列出的豆瓣 API、图片主机和一个京东联盟视频素材主机。只有两个豆瓣 API 的 QUIC 会受模块限制。

模块依据公开资料中的广告主机和接口独立编写，不引用远程脚本。App 版本覆盖以真机实测为准。 [哔哩哔哩、高德、网易云、微博端点](https://github.com/letswish/Shadowrocket-Module/blob/main/All-in-One-AdBlock.sgmodule) · [微博主 App 端点](https://github.com/xchenliu/shadowrocket-config/blob/master/Shadowrocket.conf) · [豆瓣开屏接口与素材](https://github.com/Thelongdarkorg/loon-plugins/blob/main/douban_splash_ad_block.plugin) · [QQ 音乐重写和域名](https://github.com/bai1zi/shadowrocket-surge-loon-qx/blob/main/ADs.sgmodule) · [QQ 音乐域名](https://github.com/vokins/ad/blob/main/ad.lsr)

## 更新、构建和回滚

- GitHub Actions 在 `main` 更新时、每天北京时间 06:17，以及手动触发时，验证并发布已审核的规则。稳定地址位于 `release` 分支。相同内容跳过发布，验证失败保留上一版。
- 通过同一地址重新下载主配置即可获取 DNS 和广告规则的变更。开屏模块按需更新。回滚时从对应的历史发布提交下载配置和所需模块。
- 本地运行 `python3 scripts/build.py` 生成 `dist/go1f-surf.conf` 和模块。运行 `python3 -m unittest discover -s tests -v` 进行离线测试。

[概要设计](DESIGN.md)记录了调研和验收范围，本文为当前实现的使用说明。

## 每日检查

```sh
python3 scripts/sync_logs.py              # 从本机 Shadowrocket 容器拉最新的日志快照
python3 scripts/build.py
python3 scripts/daily_check.py            # 自动先拉日志，再对照规则、GFW 清单和上游清单
python3 scripts/audit_coverage.py         # 国内榜单语料是否被误代理
python3 -m unittest discover -s tests -v
```

`sync_logs.py` 直接读 macOS 上的 `~/Library/Group Containers/group.com.liguangming.Shadowrocket/Library/Caches/Logs`。最新记录在 `-wal` 文件里，所以它用 SQLite 的 backup API 做一致性快照，一边写一边读也不会拿到半个事务；快照写成 rollback-journal 模式，之后可以用 `?mode=ro` 直接打开。同时它读取应用偏好，报告当前生效的配置、路由模式、节点、配置的编译时间，以及「设备是否已经用上最新的规则」——比较的是 `rules/` 和 `config/` 的修改时间，不是每次重新生成的 `dist/`。

DoQ 端点用 `scripts/probe_doq.py` 复核，环境放在 `.private/doqvenv`（`python3 -m venv .private/doqvenv && .private/doqvenv/bin/pip install aioquic`），避免被系统清理 `/tmp` 后失效。

`daily_check.py` 输出四件事：历史代理主机里哪些现在落到默认直连、哪些主机落到默认直连且近期有连接（名单候选）、哪些主机被 GFW 清单收录但当前直连（会打不开）、上游规则集里有而本项目没有的域名。报告写入 `.private/performance/daily-report-*.json`，只在本机保留。

## 覆盖审计与本机日志

运行 `python3 scripts/audit_coverage.py`，可检查 `tests/chinaz-coverage.json` 中 250 个网站位置的域名策略，确认它们没有被代理名单误伤。语料来自[站长之家综合榜单](https://top.chinaz.com/all/)，于 2026-12-02 采集，包含子域名和国际服务，共 234 个不同主机名。输出保存在 `.private/performance/website-coverage.json`。

本机日志不再需要手动复制：`python3 scripts/sync_logs.py` 会从上面的路径自动拉取并做一致性快照，存进 `.private/Logs`。早先手动复制得到的 `.db` 不含 `-wal` 里的最新记录，现在的快照把 `-wal` 一起合并进 `.db`，所以 `.private/Logs` 里只有 `.db` 文件。

iPhone 上的日志仍然无法从 Mac 直接读取：需要在 Finder 里从设备导出后放进 `.private/Logs`，文件名保持不变即可被同一套分析脚本读到。原始日志与分析报告仅保存在 Git 忽略的本机目录。

`tests/app-services.json` 是暂定的 30 个主流应用业务域名检查清单，`audit_coverage.py` 同时输出 `.private/performance/app-coverage.json`。拼多多、钉钉、快手域名分类参考 blackmatrix7 的相应应用规则，WPS 域名参考其官方帮助文档。
