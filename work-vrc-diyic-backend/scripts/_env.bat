rem 设置仓库根目录
rem 把 “脚本所在目录的上一级目录” 的完整、规范化路径，存进 ROOT 变量
for %%i in ("%~dp0..") do set "ROOT=%%~fi"

rem 固定使用 conda 环境的 Python 解释器
rem 该解释器会用自己在 conda 里 pip 安装的依赖
set "PY="C:\ProgramData\miniconda3\envs\work-vrc-diyic\python.exe""
if not exist %PY% (
  echo.
  echo   [x] 没找到 conda 环境的 Python：
  echo       %PY%
  echo       请先创建/修复该 conda 环境，或修改本脚本里的路径。
  echo.
  exit /b 1
)

rem 给 Python 额外增加几个 import 搜索路径，依赖只从 conda 环境的 site-packages 找，PYTHONPATH 只补程序根目录
set "PYTHONPATH=%ROOT%"

rem 固定 Python 的 stdin/stdout/stderr 编码，避免 Windows 控制台中文乱码
set "PYTHONIOENCODING=utf-8"

rem 关闭 Python 输出缓冲，日志能实时刷出来
set "PYTHONUNBUFFERED=1"

rem 显式告诉程序“程序根目录在哪”
set "VRDUB_ROOT=%ROOT%"

exit /b 0
