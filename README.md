# 研习室 · 2028 考研

Windows 本机已安装依赖并构建。双击 **启动研习室.cmd**，或打开 [本地首页](http://127.0.0.1:8765/)。双击 **停止研习室.cmd** 可请求正常停服，前台运行也可按 Ctrl+C。原始备考计划从 2026-12-14 开始。倒计时用 2027-12-25 作可编辑占位，不代表官方考试安排。政治默认未启用。

## 从学习总览开始

点「学习日历」上的日期，可以查看记录、补记当天学习，或从计划考试日进入出题配置。绿点表示有学习记录，橙点表示接下来六个计划考试日，不代表试卷已发布。点击「各科学习进度」右上角的图标，在科目表格和时长分布之间切换。时长占比按已启用科目的累计记录计算，点击科目可打开相应的知识图谱。桌面端可在左上角收起侧栏。

## ChatGPT 与 Codex 联动

本机数据库迁移由程序按版本顺序执行，当前代码已包含 v6 数据结构。新入口在任务中心的「连接与授权」。[安装、上传及连接教程](docs/MCP/README.md) · [安全与排错](docs/MCP/安全.md) · [工具契约](docs/MCP/tools.json) · [实测与限制](docs/MCP/验收.md)。默认无远程入口，未配置 OAuth 无法调用学习工具。启动网页不会启动 Worker。双击「联调自检.cmd」检查本机隧道客户端、权限配置、38 个工具及文件组件。双击「诊断MCP.cmd」可另行检查 Codex 环境。仅在明确授权传输和额度后启动 Worker。恢复前还须停止 MCP、Worker、上传页与隧道。

## 每天怎么用

1. 顶栏「导入资料」选择 PDF、PNG 或 JPEG。可以选择单题或每日批量、记录用途，并选择仅归档、等待确认、加入现有任务队列或提高本地队列优先级。可指定实际学习日期。相同字节复用原件，但每次不同的上传会话仍保留用途关联。没有获批执行器时，排队任务只显示等待执行。照片、双栏、扫描件、公式和笔迹仍需逐页复核。当前颜色和语义识别尚未实现，待审文本不会被当作批改证据。
2. 在「任务中心」复制指令，在当前项目的 Codex 会话里发送。也可直接发送「读取 AGENTS.md，处理本地等待执行的任务，完成验证并报告待审项」。从本机网页创建的任务继续手动启动 Codex。网页只建本地任务，约 8 秒刷新一次。对待审核项目补充条件或更清楚的材料，连任务号一起告诉 Codex，不要改数据库。
3. 「每日记录」可查看归档和学习日志。用「记录学习」补充尚未计入的时长，避免把同一时长记两次。已学节点来自有依据的导入或「知识图谱」确认，未学节点不会进入命题范围。题库可检索题干和考点、组合筛选、回到原件、提交练习过程、选择题目申请关联分析或验算。
4. 每周日数学、信号与系统分别创建任务，每月最后一个周日用月测替代周测。主页「近期考试」可点选日期。周测默认 90 分钟、100 分，月测默认 120 分钟，可改至 180 分钟。新知识、历史知识、陌生改编的目标分值占比分别为周测 50/30/20、月测 30/40/30。空库先导入资料或确认知识点；只有考点没有原题时可选择 AI原创。
5. 「智能出题」可选择题型要求、九种出题模式、权重、范围、难度和覆盖。保存任务并让 Codex 处理命题和后续验证。未验证通过不会发卷。变式入库模式单独生成题目。正式考试在「考试管理」打开 PDF，浏览器内可另存或打印。闭卷时不显示答案、细则和考点报告。独立手写作答，在每题注明耗时、是否限时独立、是否使用提示或查看答案。将整份答卷合为一个 PDF 或一张图片后上传一次。
6. 让 Codex 处理批改任务。批改后可查看得分、错因、标准答案、评分细则、覆盖及改编报告、卡片文件。题库保留历史作答，学习分析提供错因分布、不同复习间隔下的失误和训练建议。任务中心可查看 Codex 报告。MarginNote 继续用于卡片复习。
7. 在「系统设置」修改考试日期、科目启用状态、院校、考试要求和优先级。主题在侧栏底部切换。默认仅本机访问，无公网服务、账号或云同步。

## 安装与开发

在 Windows 用 Python 3.14、Node.js 24 和系统 Edge 验证。新机器先安装 Python、Node.js 和中文字体。Windows 可直接运行 setup.cmd，下面为等价的手动安装方式。安装阶段需联网下载依赖，学习数据不在安装请求中。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix Frontend ci
npm.cmd --prefix Frontend run build
# 未安装系统 Edge 时安装 Chromium
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -X utf8 -m Scripts.launch
```

macOS 在项目根执行

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
npm --prefix Frontend ci
npm --prefix Frontend run build
.venv/bin/python -m Scripts.launch
```

前后端独立源码，日常只需一个服务。开发时用 python -m uvicorn Backend.app:app --host 127.0.0.1 --port 8765，在另一个终端 npm --prefix Frontend run dev。生产使用 FastAPI 同源托管静态文件，制卷仍需 Frontend/node_modules/katex，不能只拷贝 dist。所有页面均为响应式，iPad 不能直接访问另一台电脑的 127.0.0.1。需要跨设备时应先设计认证及受保护的访问通道，不要直接对局域网开放此单用户服务。

## 版本控制与 GitHub 同步

项目仓库位于私有 GitHub 仓库 `1ts0k/YanXiShe`。首次推送后，可用 GitHub CLI 或 Git Credential Manager 保持访问授权。修改源码、脚本或项目文档并完成适用测试后，Codex 会按 [AGENTS.md](AGENTS.md) 的要求运行一次同步。直接在编辑器中修改时，可在项目根手动运行下面的 PowerShell 命令。

~~~powershell
& .\.venv\Scripts\python.exe -X utf8 .\Scripts\sync_github.py
~~~

同步程序先将本地项目改动提交到 `main`，获取 `origin/main` 并尝试合并，再推送，不会强制推送。若遇到冲突、网络或授权错误，程序停止并保留本地提交，修复问题后再运行一次。当前不使用 Windows 每分钟计划任务，也没有启用后台文件监视。

个人档案目录、数据库、附件、备份、本地配置、密钥、日志和联调产物由 `.gitignore` 排除，同步程序也会拦截受保护路径。回归测试直接读取的合成样例可以随代码保留。同步日志位于 `%LOCALAPPDATA%\YanXiShe\git-sync.log`。仓库保持私有，协作者与权限可在仓库设置中核查。

## 备份、恢复与迁移

以下命令都从项目根运行，Windows PowerShell 示例。先运行 status 核对数据根。如果设置 STUDY_HOME，网页、Codex 和备份命令必须使用同一路径。

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m Scripts.study status
& $py -X utf8 -m Scripts.study inbox
& $py -X utf8 -m Scripts.study backup
Get-ChildItem Backups
```

启动时做当日首次快照，服务每半小时检查是否跨日。手动备份可点设置页或执行 backup。使用 SQLite 在线备份并检查完整性。恢复会回退当前数据库，务必停止网页和其他写任务，确认备份文件名。脚本恢复前另存 before-restore 快照，旧任务镜像留在 Backups，再从恢复的数据库重建任务。只使用自己可信的备份。

```powershell
& $py -X utf8 -m Scripts.launch --stop
# 等服务退出，替换为 Backups 中实际文件名
& $py -X utf8 -m Scripts.study restore 'manual-日期-时间-编号.sqlite3' --confirm
& $py -X utf8 -m Scripts.study status
& $py -X utf8 -m Scripts.launch
```

**数据库备份不含原件和 PDF。** 定期停服复制整个项目至自己的离线存储，尤其是 Inbox、Sources、Database、Questions、Exams、Answers、Reports、Jobs、Backups。恢复数据库不删除附件。已回退版本之外的文件可能仍在磁盘。整机迁移时保留相对目录，跳过 .venv、node_modules、构建缓存并重装，禁止只复制 SQLite。要单独放置数据，在停服复制上述数据目录后设置环境变量 STUDY_HOME 指向新根，再启动并核对条数。使用空目录将初始化新库。备份与原件不会自动清理，请关注磁盘余量。

## 模型与边界

网页不调模型，不存 API 密钥。手动选择 Codex 处理资料时，模型可能收到会话里读取的原件页面、题目、记录、任务及验算内容。仅在接受当前 Codex 环境的数据处理方式后启动，不要提交无关隐私信息。没有默认授权其他云端上传。页面仅在本机运行，文件和数据库未加密，闭卷隔离是界面及接口限制，本机文件所有者仍能浏览文件。云端执行和定时任务默认关闭，可选的 SDK 适配器尚未实测。图谱支持树与当前节点的交互式邻接关系。数学程序验算由 Codex 按题编写并运行，系统校验证据结构，无法对任意题自动证明。

## 回归测试和样例

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q Tests
.\.venv\Scripts\python.exe -X utf8 -m Tests.browser
```

测试使用临时数据库。Tests/run-example 是独立合成示例，包含资料、答卷、试卷目录、程序验算、卡片和成绩。欲查看示例，另开一个终端执行下面两行，结束时按 Ctrl+C 并关闭该终端。不要将该变量留给正式学习任务。

```powershell
$env:STUDY_HOME = "$PWD\Tests\run-example"
.\.venv\Scripts\python.exe -X utf8 -m uvicorn Backend.app:app --host 127.0.0.1 --port 8766
```

访问 [隔离示例](http://127.0.0.1:8766/)。合成样例只用于验证，回归测试回放已写好的识别、命题和批改结果，不会调用 AI。真实手写识别质量还需用本人的资料评估。更多说明见 [任务协议](docs/任务协议.md)、[数据库](docs/数据库.md)、[进度及后续计划](docs/进度.md)。
