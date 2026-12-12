#!/usr/bin/env python3
# 补丁5：web_root 静态托管加缓存头
# - index.html 及任意 .html：no-store，保证升级后刷新一定拿到新壳
# - 带 hash 的 js/css/字体：长缓存，省流量
import sys, pathlib

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve()
p = root / 'internal' / 'server' / 'server.go'
src = p.read_text(encoding='utf-8')

OLD = '''func (s *Server) webRootHandler() http.Handler {
	if root := strings.TrimSpace(s.cfg.WebRoot); root != "" {
		if st, err := os.Stat(filepath.Join(root, "index.html")); err == nil && !st.IsDir() {
			return http.FileServer(http.Dir(root))
		}
		slog.Warn("web_root missing index.html, falling back to embedded UI", "root", root)
	}
	return web.Handler()
}'''

NEW = '''func (s *Server) webRootHandler() http.Handler {
	if root := strings.TrimSpace(s.cfg.WebRoot); root != "" {
		if st, err := os.Stat(filepath.Join(root, "index.html")); err == nil && !st.IsDir() {
			return s.webRootCache(http.FileServer(http.Dir(root)))
		}
		slog.Warn("web_root missing index.html, falling back to embedded UI", "root", root)
	}
	return web.Handler()
}

// webRootCache 给 web_root 静态资源加缓存策略。
// 入口壳 index.html 必须 no-store：插件升级后文件名带新 hash，
// 但浏览器若缓存了旧 index.html，就会一直去加载已经删掉的旧 chunk，页面表现为「改了没生效」。
// 带内容 hash 的 js/css/字体反过来可以长缓存。
func (s *Server) webRootCache(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p := r.URL.Path
		if p == "/" || p == "/index.html" || strings.HasSuffix(p, ".html") {
			w.Header().Set("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
			w.Header().Set("Pragma", "no-cache")
			w.Header().Set("Expires", "0")
		} else {
			w.Header().Set("Cache-Control", "public, max-age=604800")
		}
		next.ServeHTTP(w, r)
	})
}'''

if NEW.split('func (s *Server) webRootCache')[0].strip() in src:
    print('SKIP: already patched')
    sys.exit(0)

if OLD not in src:
    print('FAIL: anchor not found')
    sys.exit(1)

src = src.replace(OLD, NEW, 1)
p.write_text(src, encoding='utf-8')
print('OK server.go web_root cache headers')
print('PATCHED5')