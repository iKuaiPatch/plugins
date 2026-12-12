#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""subconverter-ng 补丁 4：支持每请求 User-Agent 覆盖（sub-web 的 diyua / 官方 ua）。

不少订阅站点按 UA 决定返回什么，甚至不认 UA 就直接 421 / 挂住不返回。
sub-web-modify 会把页面里的「自定义 User-Agent」以 &diyua= 传给后端，
官方 subconverter 认这个参数，subconverter-ng 之前忽略它，导致：
  - 站点按默认 UA 返回 421 或极慢（实测同一订阅 10s vs >40s 未完成）
  - 用户在页面里设置的 UA 完全不生效

本补丁让 /sub 的每个请求都能覆盖抓取订阅时用的 UA：
优先级 diyua > ua > 配置文件 fetch.user_agent。
"""
import io
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."


def read(rel):
    with io.open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
        return f.read()


def write(rel, text):
    with io.open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def sub_once(text, old, new, label):
    n = text.count(old)
    if n != 1:
        raise SystemExit("%s: anchor count=%d (expect 1)" % (label, n))
    print("OK", label)
    return text.replace(old, new)


# ---- server.go：UserAgent 取值加上 per-request 覆盖 ----
p = "internal/server/server.go"
s = read(p)
s = sub_once(
    s,
    "\t\tUserAgent:       s.cfg.Fetch.UserAgent,",
    "\t\t// sub-web 的「自定义 User-Agent」以 &diyua= 传入；官方 subconverter\n"
    "\t\t// 的等价参数是 &ua=。两者都给时 diyua 优先，都没有才用配置文件默认值。\n"
    "\t\tUserAgent:       firstNonEmpty(strings.TrimSpace(q.Get(\"diyua\")), strings.TrimSpace(q.Get(\"ua\")), s.cfg.Fetch.UserAgent),",
    "server.go per-request user agent",
)
write(p, s)

print("PATCHED4")
