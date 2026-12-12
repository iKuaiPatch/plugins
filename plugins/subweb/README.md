# subweb —— 订阅转换（爱快插件，离线可用）

把 [youshandefeiyang/sub-web-modify](https://github.com/youshandefeiyang/sub-web-modify) 前端 +
[subconverter-ng](https://github.com/Jungley8/subconverter-ng) 后端 + ACL4SSR 全套本地规则集，
打包成一个爱快 iKuai 插件。**转换后端、前端页面、外部配置 ini、规则集全部装在路由器上，同一端口同源提供**：
除了「拉取你自己的订阅链接」这一步，转换与规则拼装全程不访问外网。

- 插件名：`subweb`
- 版本：`3.2.5`
- 安装包：`plugin-subweb-v3.2.5-Build202612102324.ipk`（4,888,217 B / md5 `76127e95cbadfecf1a5f195319c741e2`）
- 后端：`subconverter-ng 0.11.0` + ng1..ng8 全栈补丁（md5 `3aca0dfdc7775b2d766de030bdf5953b`，8,568,992 B）
- 适用：iKuai 3.7.26 x64（其它带 `ikcommon` 插件框架的 3.x 同样适用；`arch=all`）

## 3.2.5 更新（修「转换出来的节点丢了 SNI，hysteria2 / tuic / anytls 连不上」）

GLaDOS 这类机场的订阅把 TLS SNI 写在 `peer=` 上（v2ray 早期写法，hysteria 家族一直沿用）。
后端原来只在 vless / trojan / hysteria1 里回退读 `peer`；hysteria2 / tuic / anytls 只认 `sni`，
vmess 的 JSON 只认 `sni`（再回退 `host`）。结果这类节点转换后没有 `servername`，客户端拿不到
SNI，TLS 与 reality 握手直接失败 —— 表现成「订阅转出一堆节点，全都连不上」。

现在的取值顺序统一为 `sni → servername → serverName → peer`（vless 生成的 `servername` 写法也认），
vmess 按 `sni → servername → peer → host` 回退；另外 vless 的 `skip-cert-verify` 补认 `insecure`
别名。改动全部在 `internal/parser/`，生成侧不动。

真机同一订阅的转换结果（`target=clash`，`diyua=mihomo/v1.19.33`）：

| 节点写法 | 0.11.0 原生 | 3.2.5 |
|---|---|---|
| vless reality `peer=` | ✓ | ✓ |
| vless ws-tls `peer=` | ✓ | ✓ |
| vmess JSON `peer=` | ✗（落 host 兜底） | ✓ |
| trojan `peer=` | ✓ | ✓ |
| hysteria2 `peer=` | ✗ 无 servername | ✓ |
| tuic `peer=` | ✗ 无 servername | ✓ |
| anytls `peer=` | ✗ 无 servername | ✓ |
| hysteria1 `peer=` | ✓ | ✓ |
| vless / trojan / hy2 `servername=` | ✗ | ✓ |
| 各家 `sni=` | ✓ | ✓（回归） |

补充两条顺手改掉的默认值：

- `script/service.sh` 的 `DEFAULT_MIRROR` 增加 `https://gh-proxy.com`（爱快上
  `raw.githubusercontent.com` 与 jsdelivr 都可能被 reset，多一档按序回退）；
  已有设备上的 `/etc/mnt/plugins/configs/subweb/github_mirror.conf` 不会被覆盖，需手改。
- `bin/app.template.yaml` 的 `github_mirror` 默认值与上保持一致。

## 3.2.4 更新（修「外部配置报 404，整单转换失败」）

现象是转换直接 502，响应体只有两行：

```
# subconverter-ng: 转换失败 / conversion failed
# fetch external config: fetch https://subapi.v1.mk/remoteconfig/2026/11/1105/…ini\: unexpected status 404
```

注意 URL 尾巴上那个 `\`。这不是短链失效：

- 在路由器上直取同一个短链是 `200`，响应 71 字节，内容是一行指向真 ini 的地址；
- 后端日志里 7 条同样的 ERROR 全部来自浏览器（`client_ip=192.168.11.20`），而
  路由器本机（ShellCrash 自己那条链路）同一时刻是 `200`；
- A/B 复现：`config=<链接>\` → 502，去掉反斜杠 → 200 / 863,655 B / 33 个策略组。

根因在「怎么把订阅串拷出来」。ShellCrash 的配置里，分隔符被写成转义形态 `\&`：

```
http://192.168.11.1:25500/sub?target=clash\&url=…\&config=https://…ini\&diydns=true…
```

从那里复制、或在页面里手工拼参时，按 `&` 切分而不清掉 `\`，`config` 的值就变成
`https://…ini\`。后端原样去请求，上游把尾部反斜杠当成路径的一部分 → 404 → 整单 502。

修了两层：

1. **参数净化**（`sanitizeTarget`）：`config` 与 `url` 的每个取值先 `TrimSpace`、
   还原 `\&` → `&`、`\/` → `/`、再反复剥掉尾部的 `\`。
   所以从 ShellCrash 里原样复制粘贴也能直接用，不必手工修。
2. **拉取失败可回退**：新增 `fetch.config_fallback`（本插件默认 `true`）。
   外部 ini 拉不到时，自动改用 `default_config_url` 指向的内置本地预设继续转换，
   不再整单失败。短链过期、被墙、写错域名都落在这一档。

日志里 `config_fallback=true` 就是本次走了回退；`false` 表示真用了你给的配置。
默认关闭（`false`）时行为与上游一致：fail-closed，直接报原始错误、返回 502。

> 想确认拿到的是自己的配置而不是回退结果，看日志那一行的 `config_fallback`，
> 或看策略组数量：你的 ini 33 组，内置预设 28 组。
## 3.2.3 更新（修「升级后刷新页面还是老样子」）

3.2.2 改完前端后，有人在旧标签页里复测，结果仍是旧逻辑。查后端访问日志才看清：

```
2026/11/05 00:02:12 ... path=/js/app.4ca060bf.js status=304 client_ip=192.168.11.20
2026/11/05 00:02:12 ... path=/js/731.ec48da48.js status=304 client_ip=192.168.11.20
```

`app.4ca060bf.js` / `731.ec48da48.js` 是 3.1.x 的 chunk，3.2.x 包里已经删掉了，但浏览器还在 304
命中缓存 —— 因为旧 `index.html` 本身也被缓存住了，它一直指着那两个已经不存在的旧 chunk。
`/version` 显示新版本、页面却不认新逻辑，就是这个原因。

修法（后端加缓存头，`internal/server/server.go` 的 `webRootCache`）：

| 路径 | 头 |
| --- | --- |
| `/`、`*.html` | `Cache-Control: no-store, no-cache, must-revalidate, max-age=0` + `Pragma: no-cache` + `Expires: 0` |
| 其余（带 hash 的 js/css、字体、图片） | `Cache-Control: public, max-age=604800`（一周） |

入口永不缓存 ⇒ 每次刷新都拿到新的 `index.html`，里面引用的是新的 hash 文件名；
带 hash 的资源可以放心长缓存，文件内容变了名字就变了。以后升级不用再教用户「按 Ctrl+F5」。

真机实测头：`GET /` → `no-store, no-cache, must-revalidate, max-age=0`；
`GET /js/115.91b69a16.js` → `public, max-age=604800`。

> 已经卡在旧缓存里的浏览器，升级后仍需要**一次**强制刷新（Ctrl+F5 或开无痕）来甩掉旧 `index.html`；
> 之后就不会再有这个问题。

## 3.2.2 更新（修「生成的订阅链接没有地址头」）

后端地址留空（= 用路由器内置后端、同源模式）时，`makeUrl()` 里的 backend 是空串，
拼出来的定制订阅变成 `/sub?target=clash&url=…` —— **只有路径，没有 `http://主机:端口`**。
粘到本机浏览器里能开（相对当前站点），但复制到手机或别的电脑就变成对方自己的域名，等于废链接。

修法：同源模式用 `window.location.origin` 补全。页面本来就由这个后端提供，所以这个前缀必然正确；
换成别的访问地址（域名、别的内网 IP）时自动跟着变，无需配置。

真机验证（无头 Chrome 走完整交互：填订阅链接 → 点「生成订阅链接」→ 读回输入框）：

```
http://192.168.11.1:25500/sub?target=clash&url=https%3A%2F%2Fnode.jdzs.pw%2F…
```

该链接实测 200 / 528,362 B / 29 组 / 9,462 条规则。若填了自定义后端（页面「后端地址」输入框），
仍按填的地址生成，不会被覆盖。

## 3.2.1 更新（修「插件页看不到图标」）

爱快 3.7.26 的插件页由 `plugins` 这个 func 驱动，它的 `__show_data()` 遍历 `/usr/ikuai/www/plugins/` 下每个目录，
读 `<目录名>/<目录名>.json` 作为列表条目（**不是** `metadata.json`）。磁贴的 `<name>.png` / `<name>.html`
只是图标和 iframe 壳，列表里没有条目就整块不渲染。

官方的 `__emit_3726_tile_assets()` 会补这三件套，但它**只在开机时被调用**，
手工安装 / 升级后不重启就一直缺，表现为「插件装了、网页能进，但插件页里没有它」。

→ 现在 `install.sh` 自己补齐三件套，且幂等：

| 文件 | 来源 | 行为 |
| --- | --- | --- |
| `html/<name>.json` | `metadata.json` 副本 | 每次安装强制覆盖（保证列表显示的版本号是最新的） |
| `/usr/ikuai/www/plugins/docker/<name>.png` | `html/logo.png` | 已存在则跳过 |
| `/usr/ikuai/www/plugins/docker/<name>.html` | 现场生成（`<iframe src="/plugins/<name>/index.html">`） | 已存在则跳过 |

`__uninstall()` 里也一并删掉 png / html，不再依赖框架的卸载钩子。

## 3.2.0 更新（修「节点有了但策略组和规则全空」）

用户那条长链接以前返回 29 KB、`proxy-groups: []`、`rules: []`，现在返回 850 KB、36 个策略组、13480 条规则。
问题有两层，都在 `config=` 那一侧：

1. **远程配置短链不是 ini**。sub-web 默认的 `config=https://subapi.v1.mk/remoteconfig/…/xxx.ini` 返回 200 但只有
   71 字节，内容是一行 `https://raw.githubusercontent.com/gjzbbs/xin/main/ShellClash_Custom.ini`——那是短链跳转层，
   真正的 ini 在二级地址。后端把这一行当 ini 解析，自然得到空配置。
   官方 subconverter 的 `loadExternalConfig()` 同样只取一次、不跟随，所以官方后端也是这个结果。
   → 现在后端会**自动跟随最多 3 跳**：响应体若是「单个 URL、且不含 `[custom]` 之类的 ini 特征」，就继续取下一层。

2. **真 ini 里的规则集全指向 raw.githubusercontent.com**，而该域名在多数国内网络里 **TLS 直接失败**（设备上实测
   `http=000`）。→ 现在内置 **GitHub 镜像改写**：`raw.githubusercontent.com/<owner>/<repo>/<branch>/<path>`
   自动改写成 `https://<镜像>/gh/<owner>/<repo>@<branch>/<path>`，按配置顺序回退；
   默认 `https://testingcf.jsdelivr.net,https://gcore.jsdelivr.net`（实测 fastly / cdn / quantil 对 ACL4SSR 会返 403，
   所以没选它们）。**面板新增「GitHub 镜像」一栏**，可改、可清空（清空即关闭改写）。

顺带两个改进：

- **「自定义 User-Agent」真正生效**。sub-web 页面里的 UA 是以 `&diyua=` 传给后端的，ng 之前直接丢弃。
  实测同一订阅源（bigmelook）用默认 UA 会返 421 或 40 秒都拉不完，指定 `clash.meta/1.19.3` 后 1 秒内返回完整
  715 KB。现在 `diyua`（以及官方参数名 `ua`）对每个请求生效，配置文件里的 `fetch.user_agent` 兜底，
  默认值也从内置的 `clash.meta/1.18.0 mihomo/1.18.0` 改成 `clash.meta/1.19.3`。
- **抓取超时 30s → 180s**。那条订阅源本身要 44 秒才吐完，30 秒必然超时。首次转换约 40 秒（慢在源站），
  缓存命中后约 10 秒。

### 3.1.0 起支持的节点筛选参数

| 参数 | 作用 | 示例 |
| --- | --- | --- |
| `&include=` | 只保留名称匹配的节点（正则） | `include=jdzs` |
| `&exclude=` | 丢弃名称匹配的节点（正则；区分大小写） | `exclude=HY2` |
| `&rename=` | 重命名规则，反引号分隔多条、每条 `原正则@替换` | `rename=Home%40Jia%60jdzs%40JDZS` |

正则写错不会让整次转换失败（自动忽略该条）；`exclude` 把所有节点都排除掉时返回 422 并说明原因。

## 安装

**方式一：插件中心上传（推荐）**

爱快后台 → 插件 → 上传插件，选本 ipk。安装后出现「订阅转换」磁贴，点开即面板。

**方式二：SSH 手工安装**

```sh
# 上传 ipk 到 /tmp/subweb.ipk 后
. /etc/mnt/plugins/configs/config.sh
cp -f /tmp/subweb.ipk $EXT_PLUGIN_IPK_DIR/subweb.ipk   # 持久区，重启自恢复
mkdir -p $EXT_PLUGIN_INSTALL_DIR/subweb
tar -xzf $EXT_PLUGIN_IPK_DIR/subweb.ipk -C $EXT_PLUGIN_INSTALL_DIR/subweb
sh $EXT_PLUGIN_INSTALL_DIR/subweb/install.sh new
```

## 访问

| 入口 | 地址 |
| --- | --- |
| 插件面板 | `http://192.168.11.1/plugins/subweb/index.html` |
| 订阅转换前端 | `http://192.168.11.1:25500/` |
| 转换接口 | `http://192.168.11.1:25500/sub?target=clash&url=<订阅>` |
| 版本探测 | `http://192.168.11.1:25500/version` → `subconverter-ng 0.11.0-ikuai` |

前端与接口同为 25500 端口，页面里的 `/sub?...` 是相对请求，**没有跨域问题**。端口可在面板改（默认 25500）。

面板可做：启动 / 停止 / 重启 / 改端口 / 改 GitHub 镜像 / 开关机自启 / 显示运行状态与版本。

## 离线能力边界

| 环节 | 是否需要外网 |
| --- | --- |
| 打开前端页面、加载 JS/CSS | 不需要 |
| 拉取你的订阅链接 | **需要**（订阅源本身在哪就要能连上；局域网/自建源也可，已放行私网） |
| 解析 vless / hysteria2 / trojan / ss / vmess 节点 | 不需要 |
| 套用自带 ini 预设、拼装 9000+ 条分流规则 | 不需要（规则集全在本地） |
| 套用**订阅自带的**远程 ini 与规则集 | 需要能取到那些文件；指向 GitHub 的会被自动改写成镜像 |
| 输出 clash / singbox / v2ray / surge / loon / quanx / shadowrocket | 不需要 |

实测：自带 ini 全量转换产出 527 KB / 9559 条规则，日志里 `raw.githubusercontent` 命中 **0** 次。

## 支持的协议

vless（含 reality、ws/grpc、xtls）、hysteria2 / hy2、anytls、trojan、ss / ssr、vmess、tuic、wireguard。
（官方 subconverter v0.9.0 源码里根本没有 vless 分支，这是本项目换用 subconverter-ng 的唯一原因。）

## 数据位置

| 内容 | 路径 |
| --- | --- |
| 端口配置 | `/etc/mnt/plugins/configs/subweb/port.conf` |
| GitHub 镜像 | `/etc/mnt/plugins/configs/subweb/github_mirror.conf` |
| 开机自启标记 | `/etc/mnt/plugins/configs/subweb/autostart` |
| 安装包（重启自恢复源） | `/etc/mnt/plugins/subweb.ipk` |
| 运行时目录（tmpfs，开机从 ipk 重建） | `/tmp/iktmp/plugins/subweb` |
| 后端二进制 | `…/subweb/bin/subconverter-ng`（静态链接，8.2 MB） |
| 前端静态页 | `…/subweb/bin/web/`（21 个文件） |
| 本地 ini + 规则集 | `…/subweb/bin/local/`（34 个 ini + 174 个 list） |
| 运行时生成的配置 | `…/subweb/bin/app.yaml`（由 `app.template.yaml` 渲染） |
| 日志 | `/etc/log/ikuai/plugin-data/subweb/subconverter.log` |
| 面板入口软链 | `/usr/ikuai/www/plugins/subweb` → 运行时 `html` |
| RPC 入口软链 | `/usr/ikuai/function/plugin_subweb` → 运行时 `script/service.sh` |

升级、重启都不会覆盖 `port.conf`、`github_mirror.conf`、`autostart`。

## 卸载

```sh
sh /tmp/iktmp/plugins/subweb/install.sh uninstall
rm -f /etc/mnt/plugins/subweb.ipk
```

## 相对上游的改动

### 前端（`swm/sub-web-modify-master`）

1. `public/index.html` —— 资源绝对路径改相对路径（`/css/main.css` → `css/main.css`，6 个 `/js/*.js` 同理）。
2. `src/router/index.js` —— `mode: "history"` → `"hash"`，去掉 `base`。
3. `vue.config.js` —— 加 `publicPath: './'`。
4. `src/views/Subconverter.vue` —— 默认后端改为「同源空字符串」（页面「自定义后端」下拉首项即「本机内置后端」）；
   `remoteConfig` 默认改为本地 `config/ACL4SSR_Online_Full_NoAuto.ini`；`downld` 改相对 `download.html`；
   后端版本提示能识别本机内置后端。
5. `src/plugins/axios.js` —— `timeout` 5000 → 60000（首次转换要几十秒，5 秒会误判超时）。

### 后端（`swm/patch_ng.py` … `patch_ng7.py`）

`subconverter-ng` 原生没有「静态目录」「本地文件」「节点筛选」「配置跟随」「镜像改写」「每请求 UA」这些概念，
按需打了四个补丁：

`patch_ng.py`（3.0.0）
- `internal/config/config.go`：新增 `web_root` / `local_root`（含 `SUBNG_WEB_ROOT` / `SUBNG_LOCAL_ROOT`），`default_config_url` 允许本地路径。
- `internal/server/server.go`：新增 `webRootHandler()`，`web_root` 下存在 `index.html` 时替换内嵌 UI。
- `internal/fetch/fetch.go`：新增 `readLocalTarget()`，`local://`、`file://`、相对路径先从 `local_root` 读，带逃逸校验。

`patch_ng2.py`（3.1.0）
- `internal/convert/convert.go`：`Request` 加 `Include` / `Exclude` / `Rename`；新增 `filterNodesByRemark()`；`rename` 与 ini 规则合并。
- `internal/server/server.go`：解析 `&include=` / `&exclude=` / `&rename=`。

`patch_ng3.py`（3.2.0）
- `internal/config/config.go`：`Fetch` 加 `GitHubMirror`（`github_mirror`，含 `SUBNG_GITHUB_MIRROR`）。
- `internal/fetch/fetch.go`：`GetWithMeta` 走 `fetchWithMirrors()`；新增 `splitMirrors()` / `mirrorURL()` / `fetchWithMirrors()`
  （先直连，失败才逐个镜像；镜像支持 `{url}` 占位与 jsDelivr base 两种写法）。
- `internal/convert/convert.go`：`config` 取值走 `fetchConfigFollowing()`（最多 3 跳）+ `bareURL()` 判定。
- `internal/server/server.go`：接线 `GitHubMirror`。

`patch_ng4.py`（3.2.0）
- `internal/server/server.go`：`fetch.Options.UserAgent` 改为 `firstNonEmpty(diyua, ua, cfg.Fetch.UserAgent)`。

`patch_ng5.py`（3.2.3）
- `internal/server/server.go`：`webRootHandler()` 外面套一层 `s.webRootCache(...)`；
  新增 `webRootCache()` —— `*.html` 与 `/` 发 `no-store`，其余发 `public, max-age=604800`。
`patch_ng6.py`（3.2.4）
- `internal/config/config.go`：`Fetch` 加 `ConfigFallback`（`config_fallback`，默认 `false`，保持上游 fail-closed 语义）。
- `internal/convert/convert.go`：新增 `sanitizeTarget()`（`TrimSpace` → `\&`→`&` → `\/`→`/` → 反复剥尾部 `\`）；
  `url` 的每个源与 `config` 都先过它；`config` 拉取失败时按 `Request.FallbackConfigURL` 再试一次，
  仍失败则报**原始错误**；`Request` 加 `FallbackConfigURL`；`Diagnostics` 加 `UsedFallbackConfig`。
- `internal/server/server.go`：新增 `fallbackConfigURL()`（只有开着 `config_fallback`、且用户显式给了
  非默认的 `config` 时才回退），接线到 `Request`，日志加 `config_fallback=` 字段。

`patch_ng7.py`（3.2.4）
- `internal/config/config.go`：`Validate` 放宽 `default_config_url` —— 配了 `local_root` 时允许本地相对路径
  （内置预设 `config/ACL4SSR_Online_Full_NoAuto.ini` 就是这种），否则仍要求 `http(s)`。
  `patch_ng.py` 里那段放宽在部分源码树上会静默不命中（只在 `old in s` 时替换、失败不报错），
  实际表现是启动即 `config: invalid default_config_url`，这里做幂等兜底。

## 重新构建（完整链路）

```powershell
# 1) 后端：在 Linux 上依次打补丁并编译静态二进制
#    cd <源码>/subconverter-ng-0.11.0
#    python3 patch_ng.py . && python3 patch_ng2.py . && python3 patch_ng3.py . && python3 patch_ng4.py . && python3 patch_ng5.py . && python3 patch_ng6.py . && python3 patch_ng7.py .
#    gofmt -w internal/
#    CGO_ENABLED=0 go build -trimpath -ldflags "-s -w -X main.version=0.11.0-ikuai" -o subconverter-ng ./cmd/subconverter-ng
#    → 拷回 D:\crash\swm\ng\subconverter-ng-patched（8,568,992 B / md5 f14b26930ff7dedba4576a51d81c8344）

# 2) 前端
cd D:\crash\swm\sub-web-modify-master
npm.cmd install --registry=https://registry.npmmirror.com --no-audit --no-fund
npm.cmd run build

# 3) 离线规则集（把 ini 里的 raw.githubusercontent URL 改成本地相对路径）
python D:\crash\swm\prep_local.py

# 4) 组装插件目录（二进制 + web/ + local/ + app.template.yaml）
python D:\crash\swm\prep_subweb3.py

# 5) 打包并自检
python D:\crash\swm\pack_subweb.py
```

产物落在 `D:\crash\dist_subweb\`。`pack_subweb.py` 调用 `build.build_plugin(src, outdir)`，
只打单个插件、不遍历其它插件、不清输出目录；会检查 `.sh` 无 CRLF、可执行位、二进制 755、无 `.map`。

## 排障

- **启动不起来**：看 `/etc/log/ikuai/plugin-data/subweb/subconverter.log`；面板 `status=3` 说明 `bin/web/index.html` 缺失。
- **端口探测**：本机 busybox `netstat` 读不到 Go 的 IPv6 双栈监听，`service.sh` 用 `/proc/net/tcp` + `/proc/net/tcp6` 判活。
- **转换很慢 / 报 504**：慢在订阅源本身。日志 `duration_ms` 与 `subscription N: … context deadline exceeded` 能定位是第几条源。
  可把该源换掉，或加大 `bin/app.template.yaml` 里的 `fetch.timeout`（当前 180s）。
- **策略组/规则为空**：说明 `config=` 拿到的不是有效 ini。看日志里 `fetching config`；短链跳转层已自动跟随，
  但若二级地址本身也拿不到（例如指向自己的私有仓库且不可达），仍会得到空配置。
- **规则数比预期少**：日志 `dropped_rules=N`。常见原因是 ini 里某个 `ruleset=组名,…` 的组名没在
  `custom_proxy_group=` 里定义——该组规则会被整体丢弃。例如 `ruleset=🤖 Mate,…meta.list` 缺少同名策略组，
  555 条规则就没了；补一条 `custom_proxy_group=🤖 Mate\`select\`[]🚀 节点选择` 即可。
- **镜像全 403**：换 `github_mirror.conf` 里的镜像（面板可改）。实测对 ACL4SSR：`testingcf` / `gcore` 可用，
  `fastly` / `cdn` / `quantil` 返 403。
- **局域网订阅拉不到**：`app.yaml` 里 `fetch.allow_private_ips: true` 已放行私网；若被改过需恢复。
- **插件页里没有「订阅转换」，但网页能进**：说明 `/usr/ikuai/www/plugins/subweb/subweb.json` 缺了。
  3.2.1 起 `install.sh` 会自己补；若从旧版升级过来，重新跑一次 `install.sh` 或执行
  `cp -f /usr/ikuai/www/plugins/subweb/metadata.json /usr/ikuai/www/plugins/subweb/subweb.json` 再刷新页面即可。
- **转换直接 502，提示 `fetch external config: … unexpected status 404`**：先看报错 URL 末尾是不是带了一个
  `\`（3.2.4 起会自动剥掉，所以看到的报错里已经没有了）。这类 404 多半不是短链失效，而是从 ShellCrash
  配置里复制参数时把转义用的反斜杠带进了值里。3.2.4 同时会把这种情况（以及短链过期）回退到内置本地预设，
  日志出现 `config_fallback=true` 即为走了回退——若你并不想回退，把 `config_fallback` 改回 `false`，
  行为就与上游一致（直接 502）。- **升级后页面还是旧行为**：3.2.3 起入口发 `no-store`，不会再犯；但已卡在旧缓存的浏览器需要**一次**
  Ctrl+F5 / 无痕。判断方法：看后端日志里客户端请求的 chunk 文件名，若还是 `app.4ca060bf.js` 这类旧名，
  就是浏览器仍在用旧 `index.html`。也可以直接无痕打开 `http://<设备IP>:25500/` 对比。
