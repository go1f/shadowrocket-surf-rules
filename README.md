# Shadowrocket Surf Rules

适用于 iOS Shadowrocket 的轻量配置。主解析使用腾讯 DNSPod 和阿里两家 DoH，备用使用腾讯另一 DoH 地址，以及阿里、腾讯的 DoT，以及经默认代理连接的 Cloudflare、Quad9 DoT。主配置包含 25 条广告域名规则，另有哔哩哔哩、微博、豆瓣、网易云音乐、QQ 音乐、高德地图开屏增强。

## 导入和选节点

1. 在 Shadowrocket 首页打开私人订阅的 `ⓘ → 过滤`，粘贴整行正则（保留两端的 `/`），保存后刷新该订阅。 [私人过滤规则](#私人过滤规则)
2. 在「配置」粘贴链接或导入下载好的文件，选择「使用配置」，并把「全局路由」设为「配置」。文件内已包含广告规则。 [go1f-surf.conf](https://raw.githubusercontent.com/go1f/shadowrocket-surf-rules/release/go1f-surf.conf)
3. 在首页选择一个筛选后保留的节点。`PROXY` 使用首页当前节点，ChatGPT 和其他代理流量共用它。若要固定使用当前节点，在全局路由设置中关闭「启用回退」。节点地区以实际出口为准。

如需更新 `GEOIP,CN` 使用的国家库，在 Shadowrocket 打开「设置 → GeoLite2 数据库 → 国家」，粘贴下载链接后点「更新」。默认可用客户端内置库。 [Hackl0us GeoIP2-CN Country.mmdb](https://raw.githubusercontent.com/Hackl0us/GeoIP2-CN/release/Country.mmdb)

常用国内服务和局域网直连，其余流量由 `FINAL,PROXY` 处理。加密 DNS 端点都使用 IP 地址，可以直接建立 TLS 连接。配置关闭系统 DNS 回退，覆盖 Shadowrocket 接管的 DNS 请求。代理服务端解析和 App 自带解析取决于各自的环境。

`*.local` 和 `*.xiaopeng.*` 使用当前网络的系统解析器。

微信图片上传、图片 CDN 和朋友圈视频的已知域名优先直连。直接连接腾讯全球网络 `AS132203` 的流量也可命中直连，匹配时使用连接已有的目标 IP。

阿里云、腾讯云和百度智能云的公共服务域名按后缀直连，覆盖这些域名下的海外节点。飞书 Rooms 的文件、会议域名和信令直连，两条新增的校时规则仅匹配对应主机的 UDP 123。 [阿里云 OSS 端点](https://help.aliyun.com/en/oss/user-guide/regions-and-endpoints) · [飞书 Rooms 网络清单](https://www.feishu.cn/hc/en-US/articles/921458789503-ensure-feishu-rooms-runs-smoothly-on-the-company-intranet)

小红书、京东、淘宝、飞书和国内影音服务按业务域名及 CDN 直连。扩大覆盖时参考 NetAPI 的中国市场前 100 样本（2026 年 11 月 20 日页面快照）。NetAPI 以中国地区 Chrome 流量数据和自身热度信号排序。主配置选取可直连的国内服务域名，广告匹配优先于这些直连规则。榜单来源 NetAPI，CC BY 4.0。 [中国市场榜单](https://netapi.com/top-websites/cn/) · [NetAPI](https://netapi.com/) · [飞书网络说明](https://www.feishu.cn/hc/en-US/articles/921458789503-ensure-feishu-rooms-runs-smoothly-on-the-company-intranet)

App Store、Apple Music、iCloud、TestFlight、DeepSeek 网页和 API、迅雷业务域名和常用下载 CDN 均走直连。目标已知的 Apple `17.0.0.0/8` 连接也走直连。局域网设备发现的 mDNS 组播由本地网络处理。 [Apple 网络说明](https://support.apple.com/en-euro/101555) · [DeepSeek API](https://api-docs.deepseek.com/api/responses) · [迅雷域名参考](https://github.com/blackmatrix7/ios_rule_script/blob/master/rule/Shadowrocket/Xunlei/Xunlei.list)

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

- GitHub Actions 在 `main` 更新时、每周一北京时间 08:17，以及手动触发时，验证并发布已审核的规则。稳定地址位于 `release` 分支。相同内容跳过发布，验证失败保留上一版。
- 通过同一地址重新下载主配置即可获取 DNS 和广告规则的变更。开屏模块按需更新。回滚时从对应的历史发布提交下载配置和所需模块。
- 本地运行 `python3 scripts/build.py` 生成 `dist/go1f-surf.conf` 和模块。运行 `python3 -m unittest discover -s tests -v` 进行离线测试。

[概要设计](DESIGN.md)记录了调研和验收范围，本文为当前实现的使用说明。

## 覆盖审计与本机日志

运行 `python3 scripts/build.py` 后，执行 `python3 scripts/audit_coverage.py`，可检查 `tests/chinaz-coverage.json` 中 250 个网站位置的域名策略。语料来自[站长之家综合榜单](https://top.chinaz.com/all/)，于 2026-12-02 采集，包含子域名和国际服务，共 234 个不同主机名。各页面可能有不同的更新时间；该语料用于覆盖检查，流量排名与实际访问性能仍需独立验证。输出保存在 `.private/performance/website-coverage.json`。

本机日志可从 Finder 前往 `~/Library/Group Containers/group.com.liguangming.Shadowrocket/Library/Caches/Logs`，复制整个目录到项目 `.private/Logs`，保留 SQLite 的 `.db-wal` 与 `.db-shm` 文件。执行 `python3 scripts/analyze_logs.py` 会通过 SQLite backup 生成一致性快照，再分析过去 24 小时的去重记录。采集时若 Shadowrocket 正在写入数据库，复制得到的多文件集合可能发生变化，应核对最新时间，必要时重新采集。原始日志与分析报告仅保存在 Git 忽略的本机目录。

`tests/app-services.json` 是暂定的 30 个主流应用业务域名检查清单，`audit_coverage.py` 同时输出 `.private/performance/app-coverage.json`。清单尚未核验为同一统计月份的市场前 30 名；域名命中直连仅证明规则覆盖，应用登录、支付、媒体播放和网络性能需要结合设备日志验证。拼多多、钉钉、快手域名分类参考 blackmatrix7 的相应应用规则，WPS 域名参考其官方帮助文档。
