#!/bin/bash /etc/ikcommon
# 订阅转换（subweb）—— 内置 subconverter-ng 后端 + 本地规则集，完全离线可用
PLUGIN_NAME="subweb"
. /etc/mnt/plugins/configs/config.sh

CONF_DIR="$EXT_PLUGIN_CONFIG_DIR/$PLUGIN_NAME"
INSTALL_DIR="$EXT_PLUGIN_INSTALL_DIR/$PLUGIN_NAME"
BIN_DIR="$INSTALL_DIR/bin"
NG_BIN="$BIN_DIR/subconverter-ng"
WEB_DIR="$BIN_DIR/web"
LOCAL_DIR="$BIN_DIR/local"
APP_TPL="$BIN_DIR/app.template.yaml"
APP_CONF="$BIN_DIR/app.yaml"
PORT_FILE="$CONF_DIR/port.conf"
AUTOSTART_FILE="$CONF_DIR/autostart"
MIRROR_FILE="$CONF_DIR/github_mirror.conf"
LOG_DIR="/etc/log/ikuai/plugin-data/$PLUGIN_NAME"
LOG_FILE="$LOG_DIR/subconverter.log"
DEFAULT_PORT=25500
# raw.githubusercontent.com 在多数家用网络不可达（TLS 握手直接失败），
# 默认走 jsDelivr 镜像改写；留空即关闭改写。逗号分隔、按序回退。
DEFAULT_MIRROR="https://gh-proxy.com,https://testingcf.jsdelivr.net,https://gcore.jsdelivr.net"
PLUGIN_VERSION="3.2.5"

ensure_conf() {
	mkdir -p "$CONF_DIR" 2>/dev/null
	mkdir -p "$LOG_DIR" 2>/dev/null
	[ -s "$PORT_FILE" ] || echo "$DEFAULT_PORT" > "$PORT_FILE" 2>/dev/null
	[ -f "$MIRROR_FILE" ] || echo "$DEFAULT_MIRROR" > "$MIRROR_FILE" 2>/dev/null
}

# 读取镜像列表（只取第一行，去掉 CR 与引号，去首尾空白）
get_mirror() {
	ensure_conf
	head -n 1 "$MIRROR_FILE" 2>/dev/null | tr -d '\r"' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//'
}

# 读取端口（只留数字，越界或为空则回落默认值）
get_port() {
	ensure_conf
	local p
	p=$(head -n 1 "$PORT_FILE" 2>/dev/null | sed 's/[^0-9]//g')
	[ -n "$p" ] || p="$DEFAULT_PORT"
	if [ "$p" -lt 1 ] 2>/dev/null || [ "$p" -gt 65535 ] 2>/dev/null; then
		p="$DEFAULT_PORT"
	fi
	echo "$p"
}

# 本机 busybox 的 netstat 读不到 Go 的 IPv6 双栈监听，直接查 /proc/net/tcp6
port_listening() {
	local p="$1" hex files
	hex=$(printf '%04X' "$p" 2>/dev/null)
	[ -n "$hex" ] || return 1
	files="/proc/net/tcp"
	[ -f /proc/net/tcp6 ] && files="$files /proc/net/tcp6"
	awk -v want=":$hex" '$2 ~ want"$" && $4 == "0A" {f=1} END {exit !f}' $files 2>/dev/null && return 0
	return 1
}

proc_pids() {
	ps 2>/dev/null | grep -v grep | grep "$BIN_DIR/subconverter-ng" | awk '{print $1}'
}

is_running() {
	[ -n "$(proc_pids)" ] && return 0
	return 1
}

# 用模板渲染 app.yaml：监听地址与两条绝对路径按当前安装位置注入
prepare_conf() {
	local p="$1" mirror
	[ -f "$APP_TPL" ] || return 1
	mirror=$(get_mirror)
	sed -e "s|@LISTEN@|:$p|" \
	    -e "s|@WEB_ROOT@|$WEB_DIR|" \
	    -e "s|@LOCAL_ROOT@|$LOCAL_DIR|" \
	    -e "s|@GITHUB_MIRROR@|$mirror|" \
	    "$APP_TPL" > "$APP_CONF"
	return 0
}

kill_all() {
	local pid
	for pid in $(proc_pids); do
		kill "$pid" 2>/dev/null
	done
	sleep 1
	for pid in $(proc_pids); do
		kill -9 "$pid" 2>/dev/null
	done
	return 0
}

start() {
	ensure_conf
	local port
	port=$(get_port)

	if [ ! -x "$NG_BIN" ]; then
		echo "未找到可执行的 subconverter-ng，插件文件不完整"
		return 1
	fi
	if [ ! -f "$WEB_DIR/index.html" ]; then
		echo "未找到前端页面 $WEB_DIR/index.html，插件文件不完整"
		return 1
	fi
	if [ ! -f "$LOCAL_DIR/config/ACL4SSR_Online_Full_NoAuto.ini" ]; then
		echo "未找到本地配置目录 $LOCAL_DIR，插件文件不完整"
		return 1
	fi

	# 已在跑且端口一致：不重复启动
	if is_running && port_listening "$port"; then
		return 0
	fi

	kill_all
	prepare_conf "$port" || { echo "生成 app.yaml 失败"; return 1; }

	cd "$BIN_DIR" || return 1
	"$NG_BIN" serve -config "$APP_CONF" >> "$LOG_FILE" 2>&1 &

	local i=0
	while [ "$i" -lt 15 ]; do
		sleep 1
		if port_listening "$port"; then
			echo "服务已启动：端口 $port"
			return 0
		fi
		i=$((i + 1))
	done
	echo "启动超时，请查看日志 $LOG_FILE"
	return 1
}

stop() {
	kill_all
	echo "服务已停止"
	return 0
}

restart() {
	stop
	sleep 1
	start
}

# ---- RPC 动作（param 的键由框架注入为同名变量） ----

set_port() {
	local v="$port"
	v=$(printf '%s' "$v" | sed 's/[^0-9]//g')
	if [ -z "$v" ] || [ "$v" -lt 1 ] 2>/dev/null || [ "$v" -gt 65535 ] 2>/dev/null; then
		echo "端口必须是 1-65535 之间的数字"
		return 1
	fi
	ensure_conf
	echo "$v" > "$PORT_FILE"
	stop >/dev/null 2>&1
	sleep 1
	start >/dev/null 2>&1
	echo "端口已保存：$v"
	return 0
}

set_auto_start() {
	if [ "$autostart" = "true" ] || [ "$autostart" = "1" ]; then
		mkdir -p "$CONF_DIR" 2>/dev/null
		[ -f "$AUTOSTART_FILE" ] || touch "$AUTOSTART_FILE"
	else
		rm -f "$AUTOSTART_FILE" 2>/dev/null
	fi
	return 0
}

# 设置 GitHub raw 镜像（逗号分隔，留空＝不改写）。参数名是 mirror。
set_mirror() {
	local v
	v=$(printf '%s' "$mirror" | tr -d '\r' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')
	if [ -n "$v" ]; then
		case "$v" in
		http://* | https://*) ;;
		*)
			echo "镜像地址必须以 http:// 或 https:// 开头"
			return 1
			;;
		esac
	fi
	ensure_conf
	printf '%s\n' "$v" > "$MIRROR_FILE"
	stop >/dev/null 2>&1
	sleep 1
	start >/dev/null 2>&1
	if [ -n "$v" ]; then
		echo "镜像已保存并应用：$v"
	else
		echo "已关闭镜像改写"
	fi
	return 0
}

show() {
	Show __json_result__
}

__show_data() {
	ensure_conf

	local status=2
	is_running && status=1
	[ -f "$WEB_DIR/index.html" ] || status=3

	local autostart=0
	[ -f "$AUTOSTART_FILE" ] && autostart=1

	local port
	port=$(get_port)
	local version="$PLUGIN_VERSION"
	local mirror
	mirror=$(get_mirror)

	json_append __json_result__ status:int
	json_append __json_result__ autostart:int
	json_append __json_result__ port:int
	json_append __json_result__ version:str
	json_append __json_result__ mirror:str
}

# 兼容框架两种取值入口
__show_status() {
	__show_data
}

case "$1" in
start)
	start
	;;
stop)
	stop
	;;
restart)
	restart
	;;
*) ;;
esac