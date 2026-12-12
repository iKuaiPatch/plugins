# -*- coding: utf-8 -*-
"""给 subconverter-ng 补 &include= / &exclude= / &rename= 三个参数（对齐官方 subconverter 语义）。
用法: python3 patch_ng2.py <源码根目录>   （源码根目录 = 含 go.mod 的那一层）
"""
import io
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."


def read(rel):
    with io.open(os.path.join(ROOT, rel), "r", encoding="utf-8", newline="") as f:
        return f.read()


def write(rel, s):
    with io.open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="") as f:
        f.write(s)


def rep(text, old, new, tag):
    if old not in text:
        raise SystemExit("MISS %s" % tag)
    if new in text:
        print("SKIP %s (already applied)" % tag)
        return text
    print("OK   %s" % tag)
    return text.replace(old, new, 1)


# ---------------------------------------------------------------- convert.go
p = "internal/convert/convert.go"
s = read(p)

# 1) import regexp
s = rep(
    s,
    '\t"net/http"\n\t"strings"\n\t"sync"\n',
    '\t"net/http"\n\t"regexp"\n\t"strings"\n\t"sync"\n',
    "import regexp",
)

# 2) Request 字段
s = rep(
    s,
    "\tInsertURLs    []string\n\tInsertPrepend bool\n}",
    """\tInsertURLs    []string
\tInsertPrepend bool

\t// Include/Exclude are subconverter-compatible remark regexes (the &include=
\t// and &exclude= URL params). Include keeps only nodes whose name matches,
\t// Exclude drops nodes whose name matches. An unparsable pattern is ignored.
\tInclude string
\tExclude string

\t// Rename carries subconverter-compatible rename rules from the &rename= URL
\t// param: backtick-separated "pattern@replacement" entries, the same syntax
\t// as the ini `rename=` lines. They are appended after the config's rules.
\tRename string
}""",
    "Request fields",
)

# 3) 过滤：插在 insert 合并之后、len(nodes)==0 判定之前
s = rep(
    s,
    """\tif len(nodes) == 0 {
\t\t// A successful fetch that yields zero nodes almost always means the""",
    """\tnodes = filterNodesByRemark(nodes, req.Include, req.Exclude)

\tif len(nodes) == 0 {
\t\t// A successful fetch that yields zero nodes almost always means the""",
    "filter call",
)

# 4) rename 合流
s = rep(
    s,
    "\tgen.RenameRules = generator.CompileRenameRules(cfg.RenameRules)",
    """\trenameRaw := cfg.RenameRules
\tif req.Rename != "" {
\t\trenameRaw = append(append([]string{}, renameRaw...), strings.Split(req.Rename, "`")...)
\t}
\tgen.RenameRules = generator.CompileRenameRules(renameRaw)""",
    "rename merge",
)

# 5) helper 追加到文件末尾
helper = '''
// filterNodesByRemark applies subconverter's include/exclude semantics: exclude
// drops a node whose name matches, include keeps only nodes whose name matches.
// Both are regexes. An invalid pattern is ignored instead of failing the whole
// request, so a typo in the UI never breaks the conversion.
func filterNodesByRemark(nodes []*proxy.Proxy, include, exclude string) []*proxy.Proxy {
\tif include == "" && exclude == "" {
\t\treturn nodes
\t}
\tvar incRe, excRe *regexp.Regexp
\tif include != "" {
\t\tincRe, _ = regexp.Compile(include)
\t}
\tif exclude != "" {
\t\texcRe, _ = regexp.Compile(exclude)
\t}
\tout := make([]*proxy.Proxy, 0, len(nodes))
\tfor _, n := range nodes {
\t\tif n == nil {
\t\t\tcontinue
\t\t}
\t\tif excRe != nil && excRe.MatchString(n.Name) {
\t\t\tcontinue
\t\t}
\t\tif incRe != nil && !incRe.MatchString(n.Name) {
\t\t\tcontinue
\t\t}
\t\tout = append(out, n)
\t}
\treturn out
}
'''
if "func filterNodesByRemark" not in s:
    s = s.rstrip() + "\n" + helper
    print("OK   helper")
else:
    print("SKIP helper (already applied)")

write(p, s)

# ---------------------------------------------------------------- server.go
p = "internal/server/server.go"
s = read(p)
s = rep(
    s,
    """\t\tEmoji:       boolTri(q.Get("emoji")),""",
    """\t\tInclude: strings.TrimSpace(q.Get("include")),
\t\tExclude: strings.TrimSpace(q.Get("exclude")),
\t\tRename:  strings.TrimSpace(q.Get("rename")),
\t\t// Emoji tribools (nil when the param is absent) resolved in convert.
\t\tEmoji:       boolTri(q.Get("emoji")),""",
    "server params",
)
# 上面替换会留下原来的注释行重复，清理
s = s.replace(
    """\t\t// Emoji tribools (nil when the param is absent) resolved in convert.
\t\tInclude:""",
    "\t\tInclude:",
)
write(p, s)

print("PATCHED2")
