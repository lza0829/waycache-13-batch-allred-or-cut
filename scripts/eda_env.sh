#!/bin/sh
# EDA 工具链路径解析（被各 run_*.sh / 门脚本 source）。
# 标准 Docker 镜像中 iverilog/yosys 位于 /usr/bin，本文件为 no-op；
# 在无 root、用 dpkg-deb 把 Debian 包解包到用户目录的沙箱里，
# 则把用户态前缀加入 PATH / LD_LIBRARY_PATH，保证波形门与综合门可复跑。
eda_prepare_path() {
  if command -v iverilog >/dev/null 2>&1 && command -v yosys >/dev/null 2>&1; then
    return 0
  fi
  for prefix in /tmp/eda "$HOME/.local/waycache-eda" /opt/waycache-eda; do
    if [ -x "$prefix/usr/bin/iverilog" ] || [ -x "$prefix/usr/bin/yosys" ]; then
      PATH="$prefix/usr/bin:$PATH"
      export PATH
      for libdir in "$prefix/usr/lib/x86_64-linux-gnu" "$prefix/usr/lib"; do
        if [ -d "$libdir" ]; then
          LD_LIBRARY_PATH="$libdir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
          export LD_LIBRARY_PATH
        fi
      done
      # iverilog 驱动按可执行文件相对路径查找 ivl 子工具，补 multiarch 软链布局。
      if [ -d "$prefix/usr/lib/x86_64-linux-gnu/ivl" ] && [ ! -e "$prefix/usr/x86_64-linux-gnu" ]; then
        ln -sfn lib/x86_64-linux-gnu "$prefix/usr/x86_64-linux-gnu" 2>/dev/null || true
      fi
    fi
  done
  return 0
}
eda_prepare_path
