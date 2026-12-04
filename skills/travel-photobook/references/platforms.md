# 平台接入边界

公共业务流程见workflow.md。安装目录由平台技能安装器决定，不让用户手抄路径。仅有技能格式可读不代表支持本地图片与程序执行。

- Codex：让其技能安装器从仓库发现`skills/travel-photobook`；使用当前文件、图片和执行工具。可选界面信息在agents/openai.yaml。
- Claude Code：公共技能可放`.claude/skills/travel-photobook`或个人技能目录；其他Claude聊天/工作环境另外验证。
- WorkBuddy 收到 GitHub 仓库链接并被要求测试仓库版本时，从默认分支取得完整的 `skills/travel-photobook` 目录，阅读其中的 SKILL.md 和 references/workflow.md。本次任务直接执行这份目录中的启动器。Mac 用 `sh scripts/photobook.sh doctor`，Windows 用 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/photobook.ps1 doctor`，均从该 Skill 目录执行。后续制书也使用同一份启动器。桌面 ZIP 和开放平台市场包是另外两种分发入口。
- QwenWork / Qwen Code：按各自安装入口导入；两者不是同一宿主。
- 豆包工作、Muse、Grok Bot：待确认具体版本和真实工具能力，不能仅凭名称声称已通过。

助手能够执行程序但不能直接看本地图时，先尝试宿主已有图片附件/图像工具；没有可用路径就报告能力缺失。不要截屏整个桌面代替授权照片读取。

源码安装与运行包准备应由助手完成。发行清单未配置时启动器明确停止；禁止临时猜测GitHub用户名、下载地址或要求普通用户自行构建Python程序。开发模式可由维护者显式提供PHOTOBOOK_ENGINE，不属于普通用户安装。

v0.3.0 正式分发的运行包适用于苹果 M 系列，二进制最低系统版本为 macOS 14。兼容测试包由同一个启动器按本机平台读取随包发行清单。缺少对应清单时向用户报告平台和架构。候选包通过引擎检测后，仍需单独记录 WorkBuddy 版本及实际出书结果。
