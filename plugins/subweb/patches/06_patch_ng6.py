#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch_ng6.py — 参数净化 + 外部配置失败回退

背景：ShellCrash 之类的壳把 URL 存成 `\\&` 转义形态，用户从那里复制出来、
或在页面上手工粘贴时，config 值尾部会残留一个反斜杠：

    &config=https://.../xxx.ini\\
    -> 上游把它当成路径字符 -> 404 -> 整单 502

两处修：
  1. sanitizeTarget()：TrimSpace、还原 `\\&` -> `&`、`\\/` -> `/`、
     反复剥离尾部反斜杠；作用于 &config=、&url= 的每一项。
  2. fetch.config_fallback: true 时，显式 &config= 拉取失败回退
     default_config_url（本地预设），不再整单失败。
     默认 false —— 上游 server_test.go 有两条测试断言「不得回退」，保持默认即可通过。

用法：cd <src> && python3 patch_ng6.py .
"""
import io
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."


def read(p):
    with io.open(p, "r", encoding="utf-8") as f:
        return f.read()


def write(p, s):
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def sub_once(path, old, new, tag):
    s = read(path)
    n = s.count(old)
    if n != 1:
        raise SystemExit("FAIL %s: anchor count=%d (want 1) in %s" % (tag, n, path))
    write(path, s.replace(old, new, 1))
    print("OK   " + tag)


CFG = os.path.join(ROOT, "internal/config/config.go")
CONV = os.path.join(ROOT, "internal/convert/convert.go")
SRV = os.path.join(ROOT, "internal/server/server.go")

# ---------------------------------------------------------------- config.go
sub_once(
    CFG,
    '\tGitHubMirror string `yaml:"github_mirror"`\n}',
    '\tGitHubMirror string `yaml:"github_mirror"`\n'
    '\n'
    '\t// ConfigFallback, when true, makes a failed explicit &config= fetch fall\n'
    '\t// back to DefaultConfigURL (typically a bundled local preset) instead of\n'
    '\t// failing the whole conversion. Off by default: an unreachable config is a\n'
    '\t// real error, and an operator who wants the safety net must ask for it.\n'
    '\tConfigFallback bool `yaml:"config_fallback"`\n'
    '}',
    "config: Fetch.ConfigFallback",
)

# --------------------------------------------------------------- convert.go
sub_once(
    CONV,
    "\tConfigURL string   // external INI config (the &config= param)\n",
    "\tConfigURL string   // external INI config (the &config= param)\n"
    "\n"
    "\t// FallbackConfigURL, when non-empty, is tried once if ConfigURL cannot be\n"
    "\t// fetched. The server fills it from Fetch.ConfigFallback +\n"
    "\t// DefaultConfigURL, so a dead remote link degrades to the bundled preset.\n"
    "\tFallbackConfigURL string\n",
    "convert: Request.FallbackConfigURL",
)

# 净化助手，插在 fetchConfigFollowing 之前
HELPER = '''// sanitizeTarget cleans a URL that arrived through a URL parameter. Shell
// wrappers such as ShellCrash persist "\\\\&" escapes, and hand-pasted links
// often keep a trailing backslash; either one turns a perfectly good upstream
// path into a 404. Undo the escaping, then strip trailing backslashes.
func sanitizeTarget(s string) string {
\ts = strings.TrimSpace(s)
\tif s == "" {
\t\treturn s
\t}
\ts = strings.ReplaceAll(s, `\\&`, "&")
\ts = strings.ReplaceAll(s, `\\/`, "/")
\tfor strings.HasSuffix(s, `\\`) {
\t\ts = strings.TrimSuffix(s, `\\`)
\t\ts = strings.TrimRight(s, " \\t\\r\\n")
\t}
\treturn s
}

'''

sub_once(
    CONV,
    "func fetchConfigFollowing(ctx context.Context, f Fetcher, configURL string) ([]byte, error) {",
    HELPER + "func fetchConfigFollowing(ctx context.Context, f Fetcher, configURL string) ([]byte, error) {",
    "convert: sanitizeTarget helper",
)

# 订阅 URL 逐项净化
sub_once(
    CONV,
    "\tnodes, skipped, userinfo, err := fetchAndParseAll(ctx, f, req.SubURLs)\n",
    "\tsubURLs := make([]string, 0, len(req.SubURLs))\n"
    "\tfor _, u := range req.SubURLs {\n"
    "\t\tsubURLs = append(subURLs, sanitizeTarget(u))\n"
    "\t}\n"
    "\tnodes, skipped, userinfo, err := fetchAndParseAll(ctx, f, subURLs)\n",
    "convert: sanitize SubURLs",
)

# 配置拉取 + 回退
OLD_CFG = '''\tvar cfg *extconfig.Config
\tif req.ConfigURL != "" {
\t\tdata, err := fetchConfigFollowing(ctx, f, req.ConfigURL)
\t\tif err != nil {
\t\t\treturn nil, nil, fmt.Errorf("fetch external config: %w", err)
\t\t}
\t\tcfg = extconfig.Parse(data)
\t} else {
\t\tcfg = &extconfig.Config{EnableRuleGenerator: true}
\t}
'''

NEW_CFG = '''\tvar cfg *extconfig.Config
\tcfgURL := sanitizeTarget(req.ConfigURL)
\tif cfgURL != "" {
\t\tdata, err := fetchConfigFollowing(ctx, f, cfgURL)
\t\tif err != nil {
\t\t\tfb := sanitizeTarget(req.FallbackConfigURL)
\t\t\tif fb == "" || fb == cfgURL {
\t\t\t\treturn nil, nil, fmt.Errorf("fetch external config: %w", err)
\t\t\t}
\t\t\tfbData, fbErr := fetchConfigFollowing(ctx, f, fb)
\t\t\tif fbErr != nil {
\t\t\t\t// Report the original failure: it is the one the user caused.
\t\t\t\treturn nil, nil, fmt.Errorf("fetch external config: %w", err)
\t\t\t}
\t\t\tcfg = extconfig.Parse(fbData)
\t\t\tusedFallback = true
\t\t} else {
\t\t\tcfg = extconfig.Parse(data)
\t\t}
\t} else {
\t\tcfg = &extconfig.Config{EnableRuleGenerator: true}
\t}
'''

sub_once(CONV, OLD_CFG, NEW_CFG, "convert: config fetch + fallback")

# usedFallback 变量声明（插在 var cfg 之前）
sub_once(
    CONV,
    "\tvar cfg *extconfig.Config\n\tcfgURL := sanitizeTarget(req.ConfigURL)\n",
    "\tusedFallback := false\n"
    "\tvar cfg *extconfig.Config\n"
    "\tcfgURL := sanitizeTarget(req.ConfigURL)\n",
    "convert: usedFallback decl",
)

# Diagnostics 增加标记
sub_once(
    CONV,
    "\tExcludedProtocols int      // nodes removed by protocol exclusion (&exclude_protocol=...)\n",
    "\tExcludedProtocols int      // nodes removed by protocol exclusion (&exclude_protocol=...)\n"
    "\n"
    "\t// UsedFallbackConfig is true when the explicit &config= fetch failed and\n"
    "\t// the bundled default_config_url was used instead.\n"
    "\tUsedFallbackConfig bool\n",
    "convert: Diagnostics.UsedFallbackConfig",
)

# Run 里把 usedFallback 带进 Diagnostics —— 找 Diagnostics 构造处
s = read(CONV)
idx = s.find("&Diagnostics{")
if idx < 0:
    raise SystemExit("FAIL diag: Diagnostics literal not found")
end = s.find("\t}, nil\n", idx)
if end < 0:
    raise SystemExit("FAIL diag: literal end not found")
block = s[idx:end]
if "UsedFallbackConfig" in block:
    print("SKIP convert: diag literal already patched")
else:
    s = s[:end] + "\tUsedFallbackConfig: usedFallback,\n" + s[end:]
    write(CONV, s)
    print("OK   convert: diag literal")

# ----------------------------------------------------------------- server.go
sub_once(
    SRV,
    "\t\tConfigURL:     firstNonEmpty(q.Get(\"config\"), s.cfg.DefaultConfigURL),\n",
    "\t\tConfigURL:     firstNonEmpty(q.Get(\"config\"), s.cfg.DefaultConfigURL),\n"
    "\t\tFallbackConfigURL: fallbackConfigURL(s.cfg, q.Get(\"config\")),\n",
    "server: wire FallbackConfigURL",
)

# 回退选择器 + slog 观测
HELPER2 = '''// fallbackConfigURL decides whether an explicit &config= gets the safety net.
// Only an explicit, different-from-default config URL is eligible, and only
// when fetch.config_fallback is enabled.
func fallbackConfigURL(cfg *config.Config, explicit string) string {
\tif !cfg.Fetch.ConfigFallback {
\t\treturn ""
\t}
\tdef := strings.TrimSpace(cfg.DefaultConfigURL)
\tex := strings.TrimSpace(explicit)
\tif def == "" || ex == "" || ex == def {
\t\treturn ""
\t}
\treturn def
}

'''
anchor = "func (s *Server) handleSub("
s = read(SRV)
if anchor not in s:
    raise SystemExit("FAIL server: handleSub anchor not found")
s = s.replace(anchor, HELPER2 + anchor, 1)
write(SRV, s)
print("OK   server: fallbackConfigURL helper")

sub_once(
    SRV,
    '\t\t"empty_groups", len(diag.EmptyGroups),\n',
    '\t\t"empty_groups", len(diag.EmptyGroups),\n'
    '\t\t"config_fallback", diag.UsedFallbackConfig,\n',
    "server: log config_fallback",
)

print("PATCHED6")
