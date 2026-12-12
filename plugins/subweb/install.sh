#!/bin/bash
BASH_SOURCE=$0
INSTALL_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_NAME="$(jq -r '.name' $INSTALL_DIR/html/metadata.json)"
chmod +x $INSTALL_DIR/script/* 2>/dev/null
chmod +x $INSTALL_DIR/bin/subconverter-ng 2>/dev/null
. /etc/mnt/plugins/configs/config.sh

CONF_DIR="$EXT_PLUGIN_CONFIG_DIR/$PLUGIN_NAME"
LOG_DIR="/etc/log/ikuai/plugin-data/$PLUGIN_NAME"
DEFAULT_PORT=25500

install()
{
	# 安装类型：1、new 新安装; 2、upgrade 保留配置更新; 3、reinstall 不保留配置更新; 4、boot 开机启动
	type=$1

	rm -rf /usr/ikuai/www/plugins/$PLUGIN_NAME
	ln -sf $INSTALL_DIR/html /usr/ikuai/www/plugins/$PLUGIN_NAME

	# 3.7.26 的 plugins.sh 只扫 /usr/ikuai/www/plugins/<dir>/<dir>.json 来渲染插件列表，
	# 缺这个文件插件就不出现在「插件」页（磁贴 png/html 有了也没用）。
	# 放在 html/ 里随软链自动可见；每次安装都覆盖，保证列表里显示的版本号是最新的。
	cp -f "$INSTALL_DIR/html/metadata.json" "$INSTALL_DIR/html/$PLUGIN_NAME.json" 2>/dev/null

	ln -sf $INSTALL_DIR/script/service.sh /usr/ikuai/function/plugin_$PLUGIN_NAME

	# 磁贴三件套：插件页图标(png)、点开的 iframe 壳(html)、列表条目(json)。
	# 官方 __emit_3726_tile_assets 只在 boot 时补，手工安装 / 升级后要等重启才出现，
	# 所以这里自己也补一遍（幂等：已存在就不覆盖）。
	mkdir -p /usr/ikuai/www/plugins/docker 2>/dev/null
	[ -s /usr/ikuai/www/plugins/docker/$PLUGIN_NAME.png ] || cp -f "$INSTALL_DIR/html/logo.png" /usr/ikuai/www/plugins/docker/$PLUGIN_NAME.png 2>/dev/null
	if [ ! -s /usr/ikuai/www/plugins/docker/$PLUGIN_NAME.html ]; then
		printf '<!doctype html><html><head><meta charset="utf-8"><title>%s</title><style>html,body{margin:0;padding:0;height:100%%;overflow:hidden}iframe{width:100%%;height:100%%;border:0}</style></head><body><iframe src="/plugins/%s/index.html"></iframe></body></html>\n' "$PLUGIN_NAME" "$PLUGIN_NAME" > /usr/ikuai/www/plugins/docker/$PLUGIN_NAME.html
	fi

	mkdir -p $CONF_DIR
	ln -sf ./install.sh $INSTALL_DIR/uninstall.sh

	# 内置后端、前端与离线规则集随包携带
	if [ ! -x "$INSTALL_DIR/bin/subconverter-ng" ]; then
		echo "错误：$INSTALL_DIR/bin/subconverter-ng 缺失或不可执行"
		return 1
	fi
	if [ ! -f "$INSTALL_DIR/bin/web/index.html" ]; then
		echo "错误：$INSTALL_DIR/bin/web/index.html 缺失，前端页面不可用"
		return 1
	fi
	if [ ! -f "$INSTALL_DIR/bin/local/config/ACL4SSR_Online_Full_NoAuto.ini" ]; then
		echo "错误：$INSTALL_DIR/bin/local/config 缺失，离线预设不可用"
		return 1
	fi

	# 端口与自启标记只在缺失时写入，升级 / 重装 / 开机都不覆盖用户设置
	[ -s "$CONF_DIR/port.conf" ] || echo "$DEFAULT_PORT" > "$CONF_DIR/port.conf"
	[ -f "$CONF_DIR/autostart" ] || touch "$CONF_DIR/autostart"
	# 2.x 遗留的外部后端地址文件已无用处
	rm -f "$CONF_DIR/backend.conf" 2>/dev/null
	mkdir -p "$LOG_DIR" 2>/dev/null

	# 开机（boot）时尊重用户关闭自启的选择
	if [ "$type" = "boot" ] && [ ! -f "$CONF_DIR/autostart" ]; then
		return 0
	fi

	sh $INSTALL_DIR/script/service.sh start
	return $?
}

__uninstall()
{
	sh $INSTALL_DIR/script/service.sh stop >/dev/null 2>&1
	rm -rf $INSTALL_DIR
	rm -rf /usr/ikuai/www/plugins/$PLUGIN_NAME
	rm -f /usr/ikuai/www/plugins/docker/$PLUGIN_NAME.png /usr/ikuai/www/plugins/docker/$PLUGIN_NAME.html
	rm -rf $CONF_DIR
	rm -rf $LOG_DIR
	rm -f $EXT_PLUGIN_IPK_DIR/$PLUGIN_NAME.ipk
	rm -f $EXT_PLUGIN_LOG_DIR/$PLUGIN_NAME.log
	rm -f /usr/ikuai/function/plugin_$PLUGIN_NAME
}

uninstall()
{
	__uninstall >/dev/null 2>&1
}

procname=$(basename $BASH_SOURCE)
if [ "$procname" = "install.sh" ];then
        install ${1-boot}
elif [ "$procname" = "uninstall.sh" ];then
        uninstall
fi
