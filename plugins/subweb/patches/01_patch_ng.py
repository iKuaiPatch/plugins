#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Patch subconverter-ng 0.11.0 for the iKuai subweb plugin.

3 edits, all additive:
  A. config: add `web_root` + `local_root` fields (yaml + env SUBNG_WEB_ROOT /
     SUBNG_LOCAL_ROOT) so the Vue SPA on disk can replace the built-in page and
     relative `&config=` / ruleset paths can be read from disk.
  B. server: serve `web_root` from disk at "/" (fallback to embedded assets).
  C. fetch: read relative / file:// targets from local_root instead of HTTP.
"""
import io
import os
import re
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "."


def rd(p):
    with io.open(os.path.join(SRC, p), encoding="utf-8") as f:
        return f.read()


def wr(p, s):
    with io.open(os.path.join(SRC, p), "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


# ---------------------------------------------------------------- A. config
p = "internal/config/config.go"
s = rd(p)
if "WebRoot" not in s:
    s = s.replace(
        '\tDefaultConfigURL string `yaml:"default_config_url"`\n}',
        '\tDefaultConfigURL string `yaml:"default_config_url"`\n'
        '\n'
        '\t// WebRoot, when set, is a directory on disk whose files are served at\n'
        '\t// "/" instead of the embedded single-page UI. Used by appliance\n'
        '\t// packages that ship their own frontend.\n'
        '\tWebRoot string `yaml:"web_root"`\n'
        '\n'
        '\t// LocalRoot, when set, is a directory on disk used to resolve\n'
        '\t// non-http(s) fetch targets (relative paths and file:// URLs), so an\n'
        '\t// offline deployment can keep its external INI configs and rulesets\n'
        '\t// next to the binary instead of fetching them from the internet.\n'
        '\tLocalRoot string `yaml:"local_root"`\n'
        '}',
        1,
    )
    s = s.replace(
        '\tif v := strings.TrimSpace(os.Getenv("SUBNG_DEFAULT_CONFIG_URL")); v != "" {\n'
        '\t\tcfg.DefaultConfigURL = v\n'
        '\t}\n',
        '\tif v := strings.TrimSpace(os.Getenv("SUBNG_DEFAULT_CONFIG_URL")); v != "" {\n'
        '\t\tcfg.DefaultConfigURL = v\n'
        '\t}\n'
        '\tif v := strings.TrimSpace(os.Getenv("SUBNG_WEB_ROOT")); v != "" {\n'
        '\t\tcfg.WebRoot = v\n'
        '\t}\n'
        '\tif v := strings.TrimSpace(os.Getenv("SUBNG_LOCAL_ROOT")); v != "" {\n'
        '\t\tcfg.LocalRoot = v\n'
        '\t}\n',
        1,
    )
    wr(p, s)
    print("A1 ok: config fields")
else:
    print("A1 skip")

# config.Validate must not reject relative default_config_url when local_root is set
p = "internal/config/config.go"
s = rd(p)
old = ('\tif c.DefaultConfigURL != "" {\n'
       '\t\tu, err := url.Parse(c.DefaultConfigURL)\n'
       '\t\tif err != nil {\n'
       '\t\t\treturn fmt.Errorf("config: invalid default_config_url %q", c.DefaultConfigURL)\n')
if old in s and "LocalRoot" in s:
    # make the scheme check tolerant of local paths
    s = s.replace(old, ('\tif c.DefaultConfigURL != "" {\n'
                        '\t\tu, err := url.Parse(c.DefaultConfigURL)\n'
                        '\t\tif err != nil && c.LocalRoot == "" {\n'
                        '\t\t\treturn fmt.Errorf("config: invalid default_config_url %q", c.DefaultConfigURL)\n'), 1)
    wr(p, s)
    print("A2 ok: validate tolerant")

# ---------------------------------------------------------------- B. server
p = "internal/server/server.go"
s = rd(p)
if "webRootHandler" not in s:
    s = s.replace(
        '\tmux.Handle("/", web.Handler())\n',
        '\tmux.Handle("/", s.webRootHandler())\n',
        1,
    )
    s = s.replace(
        '// authenticate checks optional API token authorization.',
        '// webRootHandler serves the operator-supplied frontend from cfg.WebRoot when\n'
        '// it is configured and contains index.html; otherwise the embedded UI.\n'
        'func (s *Server) webRootHandler() http.Handler {\n'
        '\tif root := strings.TrimSpace(s.cfg.WebRoot); root != "" {\n'
        '\t\tif st, err := os.Stat(filepath.Join(root, "index.html")); err == nil && !st.IsDir() {\n'
        '\t\t\treturn http.FileServer(http.Dir(root))\n'
        '\t\t}\n'
        '\t\tslog.Warn("web_root missing index.html, falling back to embedded UI", "root", root)\n'
        '\t}\n'
        '\treturn web.Handler()\n'
        '}\n'
        '\n'
        '// authenticate checks optional API token authorization.',
        1,
    )
    s = s.replace('\t"net/netip"\n', '\t"net/netip"\n\t"os"\n\t"path/filepath"\n', 1)
    wr(p, s)
    print("B ok: static web root")
else:
    print("B skip")

# ---------------------------------------------------------------- C. fetch
p = "internal/fetch/fetch.go"
s = rd(p)
if "readLocalTarget" not in s:
    s = s.replace(
        '\t// TrustedProxy, when non-empty, is the operator\'s explicitly configured\n',
        '\t// LocalRoot, when non-empty, is a directory used to resolve non-http(s)\n'
        '\t// targets: relative paths ("config/x.ini", "rules/a.list") and\n'
        '\t// file:// URLs are read from disk under this root instead of the network.\n'
        '\tLocalRoot string\n'
        '\n'
        '\t// TrustedProxy, when non-empty, is the operator\'s explicitly configured\n',
        1,
    )
    s = s.replace(
        'func (c *Client) GetWithMeta(ctx context.Context, target string) ([]byte, http.Header, error) {\n'
        '\tif err := validateTargetURL(target, c.opts.AllowPrivateIPs); err != nil {',
        'func (c *Client) GetWithMeta(ctx context.Context, target string) ([]byte, http.Header, error) {\n'
        '\tif body, ok, err := readLocalTarget(c.opts.LocalRoot, target); ok {\n'
        '\t\treturn body, nil, err\n'
        '\t}\n'
        '\tif err := validateTargetURL(target, c.opts.AllowPrivateIPs); err != nil {',
        1,
    )
    s = s.replace(
        'func (c *Client) maybeCache(',
        '// readLocalTarget resolves target against localRoot. ok reports whether the\n'
        '// target was a local reference at all; err is a real filesystem failure.\n'
        'func readLocalTarget(localRoot, target string) ([]byte, bool, error) {\n'
        '\tif localRoot == "" {\n'
        '\t\treturn nil, false, nil\n'
        '\t}\n'
        '\trel := target\n'
        '\tswitch {\n'
        '\tcase strings.HasPrefix(rel, "local://"):\n'
        '\t\trel = strings.TrimPrefix(rel, "local://")\n'
        '\tcase strings.HasPrefix(rel, "file://"):\n'
        '\t\trel = strings.TrimPrefix(rel, "file://")\n'
        '\tcase strings.HasPrefix(rel, "http://"), strings.HasPrefix(rel, "https://"):\n'
        '\t\treturn nil, false, nil\n'
        '\t}\n'
        '\tif rel == "" {\n'
        '\t\treturn nil, false, nil\n'
        '\t}\n'
        '\tclean := filepath.Clean("/" + strings.ReplaceAll(rel, "\\\\", "/"))\n'
        '\tfull := filepath.Join(localRoot, clean)\n'
        '\trootAbs, err := filepath.Abs(localRoot)\n'
        '\tif err != nil {\n'
        '\t\treturn nil, true, err\n'
        '\t}\n'
        '\tfullAbs, err := filepath.Abs(full)\n'
        '\tif err != nil {\n'
        '\t\treturn nil, true, err\n'
        '\t}\n'
        '\tif fullAbs != rootAbs && !strings.HasPrefix(fullAbs, rootAbs+string(os.PathSeparator)) {\n'
        '\t\treturn nil, true, fmt.Errorf("local target escapes local_root: %q", target)\n'
        '\t}\n'
        '\tbody, err := os.ReadFile(fullAbs)\n'
        '\tif err != nil {\n'
        '\t\treturn nil, true, fmt.Errorf("read local target %q: %w", target, err)\n'
        '\t}\n'
        '\treturn body, true, nil\n'
        '}\n'
        '\n'
        'func (c *Client) maybeCache(',
        1,
    )
    s = s.replace('\t"net/url"\n', '\t"net/url"\n\t"os"\n\t"path/filepath"\n', 1)
    wr(p, s)
    print("C ok: local file targets")
else:
    print("C skip")

# wire LocalRoot from config into the per-request fetch client
p = "internal/server/server.go"
s = rd(p)
if "LocalRoot:    s.cfg.LocalRoot" not in s:
    s = s.replace(
        '\t\tAllowPrivateIPs: s.cfg.Fetch.AllowPrivateIPs,\n',
        '\t\tAllowPrivateIPs: s.cfg.Fetch.AllowPrivateIPs,\n'
        '\t\tLocalRoot:       s.cfg.LocalRoot,\n',
        1,
    )
    wr(p, s)
    print("D ok: LocalRoot wired")
else:
    print("D skip")

print("PATCHED")