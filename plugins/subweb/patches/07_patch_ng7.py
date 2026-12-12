#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch_ng7.py — 允许 default_config_url 使用本地相对路径

patch_ng.py 里对 config.Validate 的放宽在部分树上静默未命中（它只在
`old in s` 时替换、失败不报错），导致 `default_config_url: "config/xxx.ini"`
被 `invalid default_config_url` 拒掉、进程起不来。

这里做一次幂等修正：当 local_root 已配置时，default_config_url 允许非
http(s) 的相对路径（由 fetch 层的 readLocalTarget 从 local_root 解析）。

用法：cd <src> && python3 patch_ng7.py .
"""
import io
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
CFG = os.path.join(ROOT, "internal/config/config.go")

OLD = '''\tif c.DefaultConfigURL != "" {
\t\tu, err := url.Parse(c.DefaultConfigURL)
\t\tif err != nil || (u.Scheme != "http" && u.Scheme != "https") {
\t\t\treturn fmt.Errorf("config: invalid default_config_url %q", c.DefaultConfigURL)
\t\t}
\t}
'''

NEW = '''\tif c.DefaultConfigURL != "" {
\t\t// local_root resolves relative paths on disk (bundled presets), so a
\t\t// non-http(s) default_config_url is legitimate when local_root is set.
\t\tif c.LocalRoot != "" {
\t\t\tif strings.TrimSpace(c.DefaultConfigURL) == "" {
\t\t\t\treturn fmt.Errorf("config: empty default_config_url")
\t\t\t}
\t\t} else {
\t\t\tu, err := url.Parse(c.DefaultConfigURL)
\t\t\tif err != nil || (u.Scheme != "http" && u.Scheme != "https") {
\t\t\t\treturn fmt.Errorf("config: invalid default_config_url %q", c.DefaultConfigURL)
\t\t\t}
\t\t}
\t}
'''

with io.open(CFG, "r", encoding="utf-8") as f:
    s = f.read()

if NEW in s:
    print("SKIP config: default_config_url already relaxed")
else:
    if OLD not in s:
        raise SystemExit("FAIL config: default_config_url block not found")
    s = s.replace(OLD, NEW, 1)
    with io.open(CFG, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)
    print("OK   config: default_config_url relaxed when local_root set")

print("PATCHED7")
