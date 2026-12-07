@echo off
rem 设置仓库根目录
rem 把 “脚本所在目录的上一级目录” 的完整、规范化路径，存进 ROOT 变量
for %%i in ("%~dp0..") do set "ROOT=%%~fi"

rem Python 解释器：优先 VRDUB_PY 环境变量，其次 PATH 上的 python.exe（跳过微软商店的占位程序），最后才是旧 conda 环境
rem 换机器时不用再改脚本，只要装好 Python 3.11+ 或把便携解释器放到 VRDUB_PY 里即可
set "PY="
if defined VRDUB_PY set "PY=%VRDUB_PY%"
if not defined PY (
  for /f "delims=" %%p in ('where python.exe 2^>nul') do (
    if not defined PY (
      echo %%p | findstr /i /c:"WindowsApps" >nul
      if errorlevel 1 set "PY=%%p"
    )
  )
)
if not defined PY (
  if exist "C:\ProgramData\miniconda3\envs\work-vrc-diyic\python.exe" set "PY=C:\ProgramData\miniconda3\envs\work-vrc-diyic\python.exe"
)
if not defined PY (
  echo.
  echo   [x] 没找到可用的 Python 解释器：
  echo       请安装 Python 3.11 以上，或设置环境变量 VRDUB_PY 指向 python.exe
  echo.
  exit /b 1
)

rem 给 Python 增加 import 搜索路径：程序根目录 + 便携依赖目录 .pylibs（存在才加）
set "PYTHONPATH=%ROOT%"
if exist "%ROOT%\.pylibs" set "PYTHONPATH=%ROOT%;%ROOT%\.pylibs"

rem 固定 Python 的 stdin/stdout/stderr 编码，避免 Windows 控制台中文乱码
set "PYTHONIOENCODING=utf-8"

rem 关闭 Python 输出缓冲，日志能实时刷出来
set "PYTHONUNBUFFERED=1"

rem 显式告诉程序“程序根目录在哪”
set "VRDUB_ROOT=%ROOT%"

exit /b 0
