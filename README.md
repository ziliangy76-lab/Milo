# Milo 桌面伙伴

<img alt="Milo 的待机、互动、工作和小憩立绘" align="right" width="210" src="companion/art/snow.png">

Milo 是一个用 Python 和 PySide6 开发的 Windows 桌宠。单击角色可以打开聊天气泡，查看待办、安排阅读时间或开始专注。她会跟随鼠标移动视线，在工作和休息时切换动作与穿搭。

桌面端默认使用本地指令和 SQLite，无需 API 密钥。用户可以在记忆库里编辑、暂停、恢复或删除记忆。聊天和执行记录只保留在本次运行中。

可在**模型中心**使用 ChatGPT 套餐登录，或保存多套 API 连接。支持 OpenAI Chat Completions、OpenAI Responses 和 Gemini Native，可连接云端或本机模型。Milo 支持流式显示、停止生成和短期上下文。模型只处理文字对话，Milo 在本机执行记忆、待办和计时指令。[Agent 模块](agent.py) 还包含用于本机 Ollama 的工具调用循环，桌面端默认没有启用它。

<br clear="right">

## 从源码启动

在 Windows 上准备 Git 和 [uv](https://docs.astral.sh/uv/)，然后在 PowerShell 中运行以下命令。

```powershell
git clone https://github.com/ziliangy76-lab/Milo.git
Set-Location Milo
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-desktop.txt
& .\.venv\Scripts\python.exe desktop.py --console
```

首次启动后，可以在气泡里输入「只有 20 分钟」，再试试「开始专注」。输入「记忆库」可以查看和管理本机保存的内容。

单击气泡上方的 **本机 ⌄**，进入 **模型中心 → 添加 API 服务**。选择预设或填写自定义地址，配置密钥后获取列表或手填模型 ID，点 **保存 → 启用**。启动时使用 `desktop.py --models` 可直接打开模型中心。请只在原生密码框输入密钥。详见[模型设置、用量和隐私](DESKTOP.md#模型中心)。

如果已有 Milo 在运行，再次启动会唤回原窗口。要查看新的源码效果，请先完成当前计时并从托盘退出旧实例。退出会结束当前会话。

## 开发入口

| 想了解的功能 | 对应代码 |
| --- | --- |
| 桌宠窗口、鼠标跟随与角色动作 | [window.py](companion/window.py) · [pet.js](companion/art/pet.js) |
| 聊天气泡与悬浮控制台 | [panels.py](companion/panels.py) · [panels.js](companion/art/panels.js) |
| 模型中心和对话状态 | [model_panel.py](companion/model_panel.py) · [models.js](companion/art/models.js) |
| 多服务商配置、对话协议、授权和传输 | [api_profiles.py](companion/api_profiles.py) · [models.py](companion/models.py) · [model_auth.py](companion/model_auth.py) · [model_http.py](companion/model_http.py) |
| 本地指令与工具调用 | [reading.py](companion/reading.py) · [agent.py](agent.py) |
| 记忆检索、版本和权限 | [memory.py](memory.py) · [library.py](companion/library.py) |

## 协作与测试

建议每项改动从最新的 `main` 创建独立分支，在 Pull Request 中说明改动和验证结果。提交前运行单元测试。

```powershell
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests
```

个人记忆、待办和窗口配置保存在本机 `.milo/` 目录。请用模拟数据复现问题，避免在提交、截图或日志中包含个人内容和 API 密钥。

更多操作、界面测试和 Windows 打包步骤见 [桌面端说明](DESKTOP.md)。角色素材说明见 [ARTWORK.md](companion/art/ARTWORK.md)。
