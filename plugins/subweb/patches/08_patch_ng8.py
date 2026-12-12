#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""patch_ng8: 统一 SNI 别名解析（sni / servername / peer）

背景：GLaDOS 这类机场的订阅，每条 URI 的 TLS SNI 都写在 `peer=` 上
（这是 v2ray 早期约定，hysteria 家族一直沿用），而 subconverter-ng 只在
vless / trojan / hysteria1 里回退读 peer：

  vless.go:54     sni = q.Get("peer")     —— 但只在 sni 为空时
  trojan.go:33    sni = q.Get("peer")
  hysteria1.go:41 sni := q.Get("peer")

hysteria2 / tuic / anytls 只读 `sni`，vmess 的 JSON 只读 `sni`（再回退 host）。
结果：peer 写法的 hy2 / tuic / anytls 节点转换后没有 sni/servername，
客户端拿不到 SNI，TLS 握手直接失败——表现为「订阅转换丢了 sni」。

修法：新增 querySNI(q)，按 sni → servername → serverName → ServerName → peer
顺序取第一个非空值；所有 URI 解析器统一改用它。vmess 的 JSON 同样按
sni → servername → peer → host 回退。

顺带：vless 的 skip-cert-verify 补认 `insecure`（此前只认 allowInsecure）。

用法：python3 patch_ng8.py <源码根目录>
"""

import io
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."


def read(rel):
    with io.open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def write(rel, s):
    with io.open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def sub(rel, old, new, count=1):
    s = read(rel)
    if new in s:
        print("skip (already patched): %s" % rel)
        return
    got = s.count(old)
    if got != count:
        sys.stderr.write(
            "FAIL %s: expected %d occurrence(s), found %d\n--- old ---\n%s\n"
            % (rel, count, got, old)
        )
        raise SystemExit(2)
    write(rel, s.replace(old, new, count))
    print("patched: %s" % rel)


# ---------------------------------------------------------------- 1. helper
HELPER = '''
// querySNI resolves the TLS server name from a share-link query string.
//
// Producers disagree on the parameter name: v2ray and trojan use "sni", a
// number of panels emit "servername"/"serverName", and hysteria-family links
// (GLaDOS and most hysteria1 clients) carry it as "peer" — the historical
// v2ray spelling. A parser that reads only one of them silently drops the SNI,
// and a node without SNI cannot complete a TLS or reality handshake, so the
// converted subscription looks fine but every such node fails to connect.
//
// Order matters: "sni" is the canonical spelling, "peer" the legacy one, and
// an explicit sni= must always win over a peer= left behind by an editor.
func querySNI(q url.Values) string {
	for _, k := range []string{"sni", "servername", "serverName", "ServerName", "peer"} {
		if v := strings.TrimSpace(q.Get(k)); v != "" {
			return v
		}
	}
	return ""
}
'''

util_path = "internal/parser/util.go"
util_src = read(util_path)
if "func querySNI(" in util_src:
    print("skip (already patched): %s" % util_path)
else:
    write(util_path, util_src.rstrip("\n") + "\n" + HELPER)
    print("patched: %s (+querySNI)" % util_path)

# ------------------------------------------------- 2. 只认 sni 的三个协议
for rel in ("internal/parser/hysteria2.go", "internal/parser/tuic.go", "internal/parser/anytls.go"):
    sub(rel, '\tp.Set("sni", q.Get("sni"))', '\tp.Set("sni", querySNI(q))')

# --------------------------------------------- 3. 已有 peer 回退的改成统一函数
sub(
    "internal/parser/hysteria1.go",
    '\tsni := q.Get("peer")\n\tif sni == "" {\n\t\tsni = q.Get("sni")\n\t}\n\tp.Set("sni", sni)',
    '\tp.Set("sni", querySNI(q))',
)
sub(
    "internal/parser/trojan.go",
    '\tsni := q.Get("sni")\n\tif sni == "" {\n\t\tsni = q.Get("peer")\n\t}\n\tp.Set("sni", sni)',
    '\tp.Set("sni", querySNI(q))',
)
sub(
    "internal/parser/vless.go",
    '\t\tsni := q.Get("sni")\n\t\tif sni == "" {\n\t\t\tsni = q.Get("peer")\n\t\t}\n\t\tp.Set("servername", sni)',
    '\t\tp.Set("servername", querySNI(q))',
)

# --------------------------------------------------- 4. vmess JSON 字段回退
sub(
    "internal/parser/vmess.go",
    '\tSNI  string `json:"sni"`',
    '\tSNI  string `json:"sni"`\n\tSRV  string `json:"servername"`\n\tPeer string `json:"peer"`',
)
sub(
    "internal/parser/vmess.go",
    '\t\tsni := v.SNI\n\t\tif sni == "" {\n\t\t\tsni = v.Host\n\t\t}',
    '\t\tsni := strings.TrimSpace(v.SNI)\n'
    '\t\tif sni == "" {\n'
    '\t\t\tsni = strings.TrimSpace(v.SRV)\n'
    '\t\t}\n'
    '\t\tif sni == "" {\n'
    '\t\t\tsni = strings.TrimSpace(v.Peer)\n'
    '\t\t}\n'
    '\t\tif sni == "" {\n'
    '\t\t\tsni = v.Host\n'
    '\t\t}',
)

# --------------------------------------------- 5. vless 认 insecure 别名
sub(
    "internal/parser/vless.go",
    '\t\tif boolish(q.Get("allowInsecure")) {',
    '\t\tif boolish(q.Get("allowInsecure")) || boolish(q.Get("insecure")) {',
)

print("done: patch_ng8 applied to %s" % os.path.abspath(ROOT))
