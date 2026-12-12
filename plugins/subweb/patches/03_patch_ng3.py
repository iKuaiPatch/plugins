#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
subconverter-ng patch 3: GitHub raw 镜像改写 + config 一跳跟随

解决的问题（真机链路）：
  1) sub-web 的 config 短链（subapi.v1.mk/remoteconfig/...）返回的不是 ini，
     而是「一行 URL」（指向 raw.githubusercontent.com 上的真 ini）。
     原版 ng 会把这一行当 ini 解析 -> 空配置 -> proxy-groups: [] / rules: []。
     本补丁：config 正文若整体只是一行 http(s) URL，则自动再取一跳（最多 3 跳）。
  2) 爱快设备上 raw.githubusercontent.com 完全不可达（TLS 失败 http=000），
     而 ShellClash_Custom.ini 里的 30+ 条 ruleset 全指向 raw。
     本补丁：github_mirror 把 raw URL 改写为镜像地址，并支持多个镜像按序回退。

用法：
  python3 patch_ng3.py <repo_root>
"""
import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."


def rd(p):
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


def wr(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)


def sub_once(text, old, new, label):
    if new in text:
        print("SKIP(already) " + label)
        return text
    if old not in text:
        raise SystemExit("ANCHOR MISS: " + label)
    print("OK " + label)
    return text.replace(old, new, 1)


# ---------------------------------------------------------------- 1. config
cfgp = os.path.join(ROOT, "internal/config/config.go")
c = rd(cfgp)

c = sub_once(
    c,
    '\tAllowPrivateIPs bool `yaml:"allow_private_ips"`\n}',
    '\tAllowPrivateIPs bool `yaml:"allow_private_ips"`\n'
    '\n'
    '\t// GitHubMirror rewrites https://raw.githubusercontent.com/OWNER/REPO/BRANCH/PATH\n'
    '\t// fetches to a mirror, because some appliances cannot reach raw.githubusercontent.com\n'
    '\t// at all. Several mirrors may be given, separated by "," or newlines; they are\n'
    '\t// tried in order and the first success wins. Two forms are accepted:\n'
    '\t//   - proxy form: contains "{url}" which is replaced by the original URL,\n'
    '\t//     e.g. https://gh-proxy.com/{url}\n'
    '\t//   - jsDelivr form: a base such as https://testingcf.jsdelivr.net, which turns\n'
    '\t//     OWNER/REPO/BRANCH/PATH into /gh/OWNER/REPO@BRANCH/PATH\n'
    '\t// Empty (default) keeps requests untouched.\n'
    '\tGitHubMirror string `yaml:"github_mirror"`\n}',
    "config: Fetch.GitHubMirror field",
)

c = sub_once(
    c,
    '\tif v := strings.TrimSpace(os.Getenv("SUBNG_LOCAL_ROOT")); v != "" {\n'
    '\t\tcfg.LocalRoot = v\n'
    '\t}',
    '\tif v := strings.TrimSpace(os.Getenv("SUBNG_LOCAL_ROOT")); v != "" {\n'
    '\t\tcfg.LocalRoot = v\n'
    '\t}\n'
    '\tif v := strings.TrimSpace(os.Getenv("SUBNG_GITHUB_MIRROR")); v != "" {\n'
    '\t\tcfg.Fetch.GitHubMirror = v\n'
    '\t}',
    "config: SUBNG_GITHUB_MIRROR env",
)
wr(cfgp, c)

# ---------------------------------------------------------------- 2. fetch
fp = os.path.join(ROOT, "internal/fetch/fetch.go")
f = rd(fp)

f = sub_once(
    f,
    '\t// TrustedProxy, when non-empty, is the operator\'s explicitly configured\n'
    '\t// upstream proxy from server config. When opts.Proxy matches TrustedProxy,\n'
    '\t// dialing the proxy is permitted even when AllowPrivateIPs is false.\n'
    '\tTrustedProxy string\n}',
    '\t// TrustedProxy, when non-empty, is the operator\'s explicitly configured\n'
    '\t// upstream proxy from server config. When opts.Proxy matches TrustedProxy,\n'
    '\t// dialing the proxy is permitted even when AllowPrivateIPs is false.\n'
    '\tTrustedProxy string\n'
    '\n'
    '\t// GitHubMirror rewrites raw.githubusercontent.com fetches to a mirror; see\n'
    '\t// config.Fetch.GitHubMirror for the accepted forms.\n'
    '\tGitHubMirror string\n}',
    "fetch: Options.GitHubMirror",
)

# 在 GetWithMeta 的 singleflight 回调里把 fetchDirect 换成 fetchWithMirrors
f = sub_once(
    f,
    "\t\tbody, hdr, err := c.fetchDirect(flightCtx, target)\n",
    "\t\tbody, hdr, err := c.fetchWithMirrors(flightCtx, target)\n",
    "fetch: route through mirrors",
)

# 追加 mirror 相关函数（放在 fetchDirect 之前）
anchor = "func (c *Client) fetchDirect(ctx context.Context, target string) ([]byte, http.Header, error) {"
helpers = '''// splitMirrors returns the configured mirror entries, splitting on comma,
// semicolon and newline so the YAML value can be written either way.
func splitMirrors(raw string) []string {
	var out []string
	for _, part := range strings.FieldsFunc(raw, func(r rune) bool {
		return r == ',' || r == ';' || r == '\\n' || r == '\\r'
	}) {
		if p := strings.TrimSpace(part); p != "" {
			out = append(out, p)
		}
	}
	return out
}

// mirrorURL maps one raw.githubusercontent.com URL through one mirror entry.
// It returns "" when the entry does not apply.
func mirrorURL(target, mirror string) string {
	u, err := url.Parse(target)
	if err != nil || u.Host != "raw.githubusercontent.com" {
		return ""
	}
	if strings.Contains(mirror, "{url}") {
		return strings.ReplaceAll(mirror, "{url}", target)
	}
	// jsDelivr form: raw.githubusercontent.com/OWNER/REPO/BRANCH/PATH
	//            ->  BASE/gh/OWNER/REPO@BRANCH/PATH
	parts := strings.SplitN(strings.TrimPrefix(u.Path, "/"), "/", 4)
	if len(parts) < 4 {
		return ""
	}
	out := strings.TrimRight(mirror, "/") + "/gh/" + parts[0] + "/" + parts[1] + "@" + parts[2] + "/" + parts[3]
	if u.RawQuery != "" {
		out += "?" + u.RawQuery
	}
	return out
}

// fetchWithMirrors fetches target, retrying through each configured
// raw.githubusercontent.com mirror when the direct attempt fails or the direct
// attempt is known to be impossible in this deployment.
func (c *Client) fetchWithMirrors(ctx context.Context, target string) ([]byte, http.Header, error) {
	direct, hdr, err := c.fetchDirect(ctx, target)
	if err == nil {
		return direct, hdr, nil
	}
	mirrors := splitMirrors(c.opts.GitHubMirror)
	if len(mirrors) == 0 {
		return nil, nil, err
	}
	firstErr := err
	tried := 0
	for _, m := range mirrors {
		alt := mirrorURL(target, m)
		if alt == "" {
			continue
		}
		tried++
		body, h, merr := c.fetchDirect(ctx, alt)
		if merr == nil {
			return body, h, nil
		}
	}
	if tried > 0 {
		return nil, nil, fmt.Errorf("%w (also failed through %d mirror(s))", firstErr, tried)
	}
	return nil, nil, firstErr
}

'''
if "func (c *Client) fetchWithMirrors" not in f:
    if anchor not in f:
        raise SystemExit("ANCHOR MISS: fetchDirect decl")
    f = f.replace(anchor, helpers + anchor, 1)
    print("OK fetch: mirror helpers")
else:
    print("SKIP(already) fetch: mirror helpers")

wr(fp, f)

# ---------------------------------------------------------------- 3. convert 跟随一跳 config
cp = os.path.join(ROOT, "internal/convert/convert.go")
cv = rd(cp)

old_cfg = '''	var cfg *extconfig.Config
	if req.ConfigURL != "" {
		data, err := f.Get(ctx, req.ConfigURL)
		if err != nil {
			return nil, nil, fmt.Errorf("fetch external config: %w", err)
		}
		cfg = extconfig.Parse(data)
	} else {'''
new_cfg = '''	var cfg *extconfig.Config
	if req.ConfigURL != "" {
		data, err := fetchConfigFollowing(ctx, f, req.ConfigURL)
		if err != nil {
			return nil, nil, fmt.Errorf("fetch external config: %w", err)
		}
		cfg = extconfig.Parse(data)
	} else {'''
cv = sub_once(cv, old_cfg, new_cfg, "convert: config follow one hop")

if "func fetchConfigFollowing" not in cv:
    cv += '''

// fetchConfigFollowing fetches an external config, following one level of
// indirection: some short-link services (e.g. sub-web's subapi.v1.mk
// /remoteconfig/...) answer with a single bare URL instead of the INI itself.
// Treating that URL as INI yields an empty config, which silently produces a
// subscription with no proxy groups and no rules. A body that is exactly one
// http(s) URL is therefore fetched again, up to maxConfigHops times.
func fetchConfigFollowing(ctx context.Context, f Fetcher, configURL string) ([]byte, error) {
	const maxConfigHops = 3
	target := configURL
	for hop := 0; hop < maxConfigHops; hop++ {
		data, err := f.Get(ctx, target)
		if err != nil {
			return nil, err
		}
		next := bareURL(data)
		if next == "" || next == target {
			return data, nil
		}
		target = next
	}
	return nil, fmt.Errorf("external config %q: too many indirection hops", configURL)
}

// bareURL reports the single URL contained in body when the whole body is just
// that URL (optionally whitespace-padded), and "" otherwise. A real INI always
// carries at least a "[custom]" section header, so it never matches.
func bareURL(body []byte) string {
	s := strings.TrimSpace(string(body))
	if s == "" || len(s) > 2048 || strings.ContainsAny(s, "\\n\\r[=") {
		return ""
	}
	if !strings.HasPrefix(s, "http://") && !strings.HasPrefix(s, "https://") {
		return ""
	}
	if strings.Contains(s, " ") {
		return ""
	}
	return s
}
'''
    print("OK convert: fetchConfigFollowing helper")

wr(cp, cv)

# ---------------------------------------------------------------- 4. server 接线
sp = os.path.join(ROOT, "internal/server/server.go")
s = rd(sp)
s = sub_once(
    s,
    "AllowPrivateIPs:",
    "GitHubMirror:     s.cfg.Fetch.GitHubMirror,\n\t\tAllowPrivateIPs:",
    "server: wire GitHubMirror",
)
wr(sp, s)

print("PATCHED3")
