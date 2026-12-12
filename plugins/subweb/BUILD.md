# subweb 构建说明

插件目录里已经放了**可直接打包的成品**（`bin/subconverter-ng` 是自编译的 Go 静态单文件，
`bin/web/` 是 sub-web-modify 的前端构建产物，`bin/local/` 是 ACL4SSR 规则集与 34 个预设 ini），
所以仓库 CI 只需要 `python build.py plugins build` 就能出 ipk，不需要 Node / Go 工具链。

只有在**改动后端**时才需要重新编译 `bin/subconverter-ng`，流程如下。

## 1. 前端（一般不用动）

```bash
git clone https://github.com/youshandefeiyang/sub-web-modify.git
cd sub-web-modify
# 同源模式下后端地址留空时用当前页面 origin 补全（见 README 3.2.2）
#   默认后端 URL 配成空串 / 让 makeUrl() 走 window.location.origin
yarn install && yarn build      # 产物 dist/ → 覆盖到 plugins/subweb/bin/web/
```

`bin/web/` 是 dist 的整棵拷贝（`index.html`、`js/`、`css/`、`fonts/`），
另外多一个 `three.min.js`（页面动效用）和 `local/` 无关的静态资源不动。

## 2. 后端：subconverter-ng 0.11.0 + 8 个补丁

```bash
curl -L -o ng.tgz https://codeload.github.com/Jungley8/subconverter-ng/tar.gz/refs/tags/v0.11.0
tar xzf ng.tgz && cd subconverter-ng-0.11.0

# 补丁必须按序号顺序打，缺一环就编不过 / 起来就报错
for p in 01_patch_ng 02_patch_ng2 03_patch_ng3 04_patch_ng4 \
         05_patch_ng5 06_patch_ng6 07_patch_ng7 08_patch_ng8; do
    python3 ../plugins/subweb/patches/$p.py . || exit 1
done

gofmt -w internal/
CGO_ENABLED=0 go build -trimpath -ldflags "-s -w" -o subconverter-ng ./cmd/subconverter-ng
```

产出的 `subconverter-ng` 覆盖 `plugins/subweb/bin/subconverter-ng` 即可。
参考体积 8,568,992 B（`-trimpath -ldflags "-s -w"`、Go 1.2x linux/amd64）。

### 各补丁职责（顺序敏感）

| # | 文件 | 作用 |
|---|---|---|
| 1 | `01_patch_ng.py` | 加 `web_root` / `local_root` 字段：同源托管前端静态页，并从本地目录读规则/ini |
| 2 | `02_patch_ng2.py` | 补 `include` / `exclude` / `rename` 三个节点筛选参数 |
| 3 | `03_patch_ng3.py` | GitHub raw 镜像改写（`github_mirror` 字段 + `SUBNG_GITHUB_MIRROR` 环境变量），config 短链单跳跟随 |
| 4 | `04_patch_ng4.py` | 让请求里的 `diyua` 真正覆盖 User-Agent（每请求生效） |
| 5 | `05_patch_ng5.py` | `web_root` 静态文件的缓存头（index 走 `no-store`，带 hash 的资源长缓存） |
| 6 | `06_patch_ng6.py` | `config` / `url` 参数净化（`\&` → `&`、剥尾部反斜杠）+ `fetch.config_fallback` 回退内置预设 |
| 7 | `07_patch_ng7.py` | `local_root` 已配置时放行非 http(s) 的 `default_config_url`（否则起来就 `invalid default_config_url`） |
| 8 | `08_patch_ng8.py` | TLS SNI 取值统一为 `sni → servername → serverName → peer`，修 hysteria2 / tuic / anytls / vmess 丢 SNI |

补丁 2–8 都依赖 1 引入的字段与函数，**不能单独只打某一个**；`08` 叠在 1–7 之上即可，
3.2.5 就是这样出的包（对比 3.2.4 只增不减，回归项全部保持）。

## 3. 打包

```bash
python build.py plugins build      # 产物 build/ipk/plugin-subweb-<arch>-v<version>-Build<ts>.ipk
```

`metadata.json` 的 `arch` 留空 → 打成 `plugin-subweb-v…`（无架构后缀）；
`releasenotes` 是面板里给用户看的更新说明，升版本时和 `script/service.sh` 的
`PLUGIN_VERSION` 一起改，三处版本号（`metadata.json` / `service.sh` / 面板）必须一致。

## 4. 装机后自检

```sh
sh /etc/mnt/plugins/../iktmp/plugins/subweb/install.sh upgrade   # 或整包重装
sh /tmp/iktmp/plugins/subweb/script/service.sh stop && sh …/start.sh   # 换二进制必须 stop→start，start 见进程活着会直接 return
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:25500/          # 200
curl -s http://127.0.0.1:25500/version                                     # subconverter-ng dev
```

SNI 修复的验收办法：把待测 URI 放到 `bin/web/sni.txt`，再
`curl 'http://127.0.0.1:25500/sub?target=clash&url=http%3A%2F%2F127.0.0.1%3A25500%2Fsni.txt'`
看 `proxies:` 段里 `servername` / `sni` 是否按预期出现。
