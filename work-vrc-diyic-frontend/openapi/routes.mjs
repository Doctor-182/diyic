// 接口元数据：集中维护每个 HTTP 接口的中文说明、参数、标签与响应类型，generate.mjs 会把它和 server.py 的实际路由合并成 OpenAPI
export const META = {
  "GET /api/state": {
    tag: "系统",
    summary: "读取完整运行状态",
    description: "返回链路、设备、识别、合成、屏幕和统计等控制台所需的全部状态"
  },
  "GET /api/devices": {
    tag: "音频",
    summary: "枚举音频设备",
    description: "返回 WASAPI 输入、输出、回环设备及当前绑定关系"
  },
  "GET /api/metrics": {
    tag: "系统",
    summary: "读取延迟指标",
    description: "返回各阶段 p50、p90 与最近耗时统计"
  },
  "GET /api/health": {
    tag: "系统",
    summary: "健康检查",
    description: "返回进程号、版本、SSE 连接数和识别引擎状态"
  },
  "GET /api/env": {
    tag: "配置",
    summary: "读取密钥配置",
    description: "返回密钥是否已配置、端点与掩码，不返回明文"
  },
  "GET /api/voice_clone": {
    tag: "语音",
    summary: "读取音色克隆任务",
    description: "返回当前克隆任务进度、结果与错误"
  },
  "GET /api/tts_local": {
    tag: "语音",
    summary: "读取本地合成状态",
    description: "返回本地 TTS 模型、进程和显存状态"
  },
  "GET /api/spk": {
    tag: "语音",
    summary: "读取说话人名单",
    description: "返回聚类簇、名字、样本数与阈值相关状态"
  },
  "GET /api/win": {
    tag: "界面",
    summary: "读取浮窗状态",
    description: "返回浮窗、弹幕、说话人窗口的开关与几何信息"
  },
  "GET /api/stacks": {
    tag: "界面",
    summary: "读取窗口栈状态",
    description: "返回 Qt 子进程窗口的存活与层级信息"
  },
  "GET /api/events": {
    tag: "系统",
    summary: "订阅事件流",
    description: "SSE 长连接，持续推送状态、日志、句子与热键事件",
    response: "sse"
  },
  "GET /api/ocr/crop": {
    tag: "屏幕",
    summary: "读取最近裁图",
    description: "返回最近一次屏幕识别使用的 PNG 裁图",
    response: "png"
  },
  "GET /": {
    tag: "界面",
    summary: "打开控制台",
    description: "返回内置网页控制台首页",
    response: "html"
  },
  "GET /static/{path}": {
    tag: "界面",
    summary: "读取静态资源",
    description: "返回控制台的 JavaScript、CSS、图标等静态文件",
    response: "png"
  },
  "GET /shot/{name}": {
    tag: "界面",
    summary: "读取浮窗截图",
    description: "返回浮窗进程写入的 PNG 截图",
    response: "png"
  },
  "POST /api/cfg": {
    tag: "配置",
    summary: "修改运行配置",
    description: "合并写入配置并触发热更新，返回修改后的配置"
  },
  "POST /api/env": {
    tag: "配置",
    summary: "保存密钥配置",
    description: "写入套餐密钥与端点，只返回掩码状态"
  },
  "POST /api/tts_test": {
    tag: "语音",
    summary: "试听云端合成",
    description: "用指定文本和音色调用云端 TTS，返回音频或任务状态"
  },
  "POST /api/tts_local": {
    tag: "语音",
    summary: "控制本地合成",
    description: "启停本地 TTS 或切换本地音色"
  },
  "POST /api/voice_sample": {
    tag: "语音",
    summary: "录制克隆样本",
    description: "录制指定时长的麦克风样本并做电平检查"
  },
  "POST /api/voice_clone": {
    tag: "语音",
    summary: "发起音色克隆",
    description: "提交样本与名称，创建云端音色复刻任务"
  },
  "POST /api/voice_use": {
    tag: "语音",
    summary: "切换当前音色",
    description: "把指定音色设为后续合成使用的音色"
  },
  "POST /api/voice_del": {
    tag: "语音",
    summary: "删除音色",
    description: "删除本地记录并尽量删除云端克隆音色"
  },
  "POST /api/dk_preview": {
    tag: "界面",
    summary: "预览弹幕样式",
    description: "按当前弹幕配置生成预览数据"
  },
  "POST /api/spk": {
    tag: "语音",
    summary: "修改说话人设置",
    description: "启停分人、改名、合并或删除聚类簇"
  },
  "POST /api/inject": {
    tag: "调试",
    summary: "注入测试句子",
    description: "把指定文本注入链路，用于不经过麦克风的联调"
  },
  "POST /api/text_send": {
    tag: "调试",
    summary: "发送文本到链路",
    description: "模拟一次文本输入并触发翻译、合成或字幕"
  },
  "POST /api/win": {
    tag: "界面",
    summary: "控制浮窗",
    description: "开关浮窗、调整透明度、缩放、行数与点击穿透"
  },
  "POST /api/mic": {
    tag: "音频",
    summary: "控制麦克风",
    description: "开麦、闭麦或切换采集设备"
  },
  "POST /api/chains": {
    tag: "系统",
    summary: "控制链路",
    description: "启停 A、B、C 链，切换识别引擎和精修档"
  },
  "POST /api/ocr/region": {
    tag: "屏幕",
    summary: "保存屏幕区域",
    description: "保存框选区域、语种和轮询间隔"
  },
  "POST /api/ocr/test": {
    tag: "屏幕",
    summary: "测试屏幕识别",
    description: "对指定区域执行一次 OCR 并返回识别文本"
  },
  "POST /api/ocr/once": {
    tag: "屏幕",
    summary: "识别一帧",
    description: "立即抓取并识别一帧，不改变常驻轮询状态"
  },
  "POST /api/region/pick": {
    tag: "屏幕",
    summary: "打开区域框选",
    description: "弹出区域选择窗口并返回选择结果"
  },
  "POST /api/clear": {
    tag: "调试",
    summary: "清空运行数据",
    description: "清空句子、日志、字幕或统计缓存"
  },
  "POST /api/clientlog": {
    tag: "调试",
    summary: "上报前端日志",
    description: "接收网页控制台的错误与调试日志"
  },
  "POST /api/hud": {
    tag: "界面",
    summary: "控制 HUD",
    description: "控制字幕 HUD 的显示、位置和样式"
  },
  "POST /api/quit": {
    tag: "系统",
    summary: "退出程序",
    description: "请求后端停止所有子进程并退出"
  }
};
