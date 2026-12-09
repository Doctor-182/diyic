# 启动 TTS 测试台（后台常驻，127.0.0.1:8901）
$env:PYTHONPATH = "D:\vrc无言势;D:\vrc无言势\.pylibs"
$env:PYTHONIOENCODING = "utf-8"
Set-Location 'D:\vrc无言势'
Start-Process -FilePath 'C:\Users\Lenovo\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe' `
  -ArgumentList '_tts\lab\lab_server.py' `
  -WorkingDirectory 'D:\vrc无言势' `
  -WindowStyle Hidden
Start-Sleep -Seconds 2
Start-Process 'http://127.0.0.1:8901/'
