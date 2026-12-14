# 研习室 MCP 使用手册

MarginNote 增量上传目前先由本机网页处理。现有 upload_study_files 工具契约尚未扩展单题用途、作答/订正关联或业务幂等参数，不能将 MCP 普通资料上传描述为已经具备这些能力。未获授权时不启用远程模型或 Worker。见本机增量归档说明（docs/任务协议.md）。

版本 3，2026-12-14。Windows 的文件名不区分大小写，为避免遮蔽官方 Python 包 mcp，桥接目录使用 StudyMCP。工具、权限与输入输出契约以 [tools.json](tools.json) 为准，错误及安全约束见 [安全.md](安全.md)。[验收记录](验收.md) 单独列出实测范围。

## 先做联调自检

双击「联调自检.cmd」，或在本机网页「任务中心」点击「联调自检」。自检核对项目内客户端的 SHA-256、OAuth 资源配置、权限上限，以及固定回环端口 8767 返回的公开工具清单和静态文件组件。它不登录账号、不发送学习材料、不启动隧道，也不能证明外部连接已成功。无 OAuth 配置时不能读写学习数据。

工具清单现在共 38 项，包括 37 项模型可见工具和 1 项仅组件可见的分段读取工具。更新后要在 ChatGPT 刷新工具，再开新对话测试。浏览器测试采用模拟宿主，见 [选择器预览](../../Tests/MCP/evidence/2026-12-14/picker.png)。

## 在本机运行

1. 在 Windows 终端切换到项目根。已有环境可用。新机执行 setup.cmd，另装可选 SDK 时运行 `npm.cmd --prefix Workers ci --ignore-scripts`。macOS 用 .venv/bin/python 和 npm，Edge 不可用时安装 Playwright Chromium。
2. 所有进程的 STUDY_HOME 须相同。用下列命令查库、备份和检查完整性。启动旧版数据库会先自动备份再迁移。首次上手不要用真实资料调试。
3. 双击「启动研习室.cmd」，打开 [任务中心](http://127.0.0.1:8765/#任务中心)。若前端提示旧版，正常停止后重新启动并刷新。双击「诊断MCP.cmd」检查本机状态。未配置 OAuth 时 8767 拒绝学习请求。
4. 完成下节配置后，本机模式双击「启动MCP.cmd」。Windows 联机模式可直接双击「启动MCP隧道.cmd」，它会一起启动 MCP 和隧道。两种模式只选一种，独占 http://127.0.0.1:8767/mcp。连接 OAuth 和隧道后可只读查询，无需启动 Worker。
5. 决定允许云端处理资料、消耗账号额度时，单独双击「启动Worker.cmd」并确认。该脚本要求在任务中心逐项批准，连后续验算也需要批准。手动网页任务仍按原来方式处理。双击「停止MCP与Worker.cmd」会写入停止请求，等待前台窗口退出。网页单独用「停止研习室.cmd」，隧道需另停。

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m Scripts.study status
& $py -X utf8 -m Scripts.bridge backup
& $py -X utf8 -m Scripts.bridge integrity
& $py -X utf8 -m Scripts.bridge doctor
& $py -X utf8 -m StudyMCP.server
# 下列命令在另一个窗口运行，仅限主动授权后
& $py -X utf8 -m Workers.runner --allow-cloud --require-approval
# 另开终端停止
& $py -X utf8 -m Scripts.bridge stop
```

不加 --require-approval 就是授权本次进程批量处理等待中的 ChatGPT 与定时任务。--once 最多处理一个任务，验算任务含两次独立推理。--sdk 选择实验性 TypeScript 适配器，仅在无用户配置文件和 hooks 的独立账号环境试用，不要删除自己的配置。默认 CLI 使用已登录 ChatGPT 的会话，API key 登录会被拒绝。订阅额度、费用、模型和余量以账号界面为准，脚本不购买额度。SDK 与 API 的计费须另行核实。[非交互 CLI](https://learn.chatgpt.com/docs/non-interactive-mode) 和 [SDK](https://learn.chatgpt.com/docs/codex-sdk) 的支持需结合安装版本判断。

## OAuth 与 ChatGPT

本项目实现 OAuth 2.1 资源服务器。你需要可用的授权服务器与相应工作区权限。配置模板不含有效凭据。不要把密钥、令牌或完整签名链接发到聊天。

个人组织已登记 Study Room MCP，ChatGPT 的插件创建页已经可以选择它。登记和实际在线运行分开。仅在平台仍能查到同名条目、工作区匹配后复用，避免重复创建。首次联调有独立的 [临时授权验收说明](隔离联调.md)，不适合日常学习或正式数据。

1. 在自己的授权服务中配置授权码、PKCE S256、受保护资源、签名 JWT 访问令牌与最小 scopes。按 [OpenAI 鉴权指南](https://developers.openai.com/plugins/build/auth) 选择 CIMD、动态注册或由插件创建页支持的预注册方式。严格匹配页面实际给出的回调地址。浏览器须能直接访问授权页。提供 OAuth/OIDC 发现文档与公开 JWKS。
2. 复制 [config.example.json](config.example.json) 到数据根 Config/mcp.json。issuer 与 iss 精确相同，包括末尾斜杠。subject 是你的稳定 sub。仅填受信任授权服务器的 RSA 公钥，最少 2048 位，按 kid 选择。签名算法 RS256，单值 aud 必须与 audience 精确一致，scope 为空格分隔的字符串。还需 exp、iat。新旧公钥轮换需本机更新并重启。绝不能把登录 ID token 当访问令牌。
3. 隧道方案保留模板中的本机 resource，audience 必须是本次隧道和授权服务实际协商的专用资源标识。隧道会重写发现地址，请依实际发现结果和签发策略配置，不要凭 tunnel_id 拼接 URL。HTTPS 反向代理方案只在另行批准后使用，resource 为真实外部 HTTPS 地址且路径为 /mcp，audience 可省略并默认使用 resource。代理重写上游 Host 为 127.0.0.1:8767，仅允许 MCP 与发现路径。任何情况下都不要映射 8765。
4. 默认只给 study:read、jobs:read。逐项在授权服务器与 Config/mcp.json 中增加所需权限，再重启 MCP 并重新授权。日常上传需 sources:upload，资料列表需 sources:read，查题需 questions:read，出卷需 exams:create，下载卷需 exams:read 与 artifacts:read，提交整卷需 sources:upload 与 grading:create。全部权限见 [安全.md](安全.md)。
5. 本机可用 `Invoke-RestMethod http://127.0.0.1:8767/.well-known/oauth-protected-resource/mcp` 检查元数据。此操作不能证明外部授权已通。

### Windows 首次配置与连接

1. 在 [Platform 隧道管理页](https://platform.openai.com/settings/organization/tunnels) 和 [ChatGPT 插件页](https://chatgpt.com/plugins) 登录目标账号。确认关联的工作区、隧道 ID、运行权限。连接前需取得上节的 OAuth 服务、实际 audience 和本人稳定 sub。Platform 的隧道密钥只供隧道进程使用，不能替代研习室的 OAuth 登录。
2. 隔离验收时，先在 PowerShell 切换到本项目目录，用下列方式创建空数据根。仅在设置好该变量的同一个终端依次启动配置和隧道。要另开本机网页或 Worker，请在对应终端明确设为同一个临时目录。不要在另一个窗口默认启动正式库做测试。

```powershell
$env:STUDY_HOME = Join-Path $env:TEMP ("study-acceptance-" + [guid]::NewGuid().ToString("N"))
$env:STUDY_HOME
.\.venv\Scripts\python.exe -X utf8 -m Scripts.study status
.\配置MCP授权.cmd
.\启动MCP隧道.cmd
```

3. 「配置MCP授权.cmd」仅适用于已开通、公开可达且同源的 HTTPS 授权服务。输入 issuer、audience、sub。回车默认只读，输入 P0 允许申请上传、查题、出卷及取卷等 8 个范围。工具读取 OAuth 授权服务器元数据和 JWKS，校验 issuer、授权码、PKCE S256、同源端点及 RS256 签名公钥。仅首次创建 Config/mcp.json，拒绝覆盖。仅提供 OIDC 发现或使用跨域端点的提供方请按上节手工配置并实际核对官方客户端兼容性。请单独核实访问令牌实际签发的 aud、sub、scope。配置工具不会创建授权服务、自动登录、授予权限或轮换公钥。
4. 「启动MCP隧道.cmd」会打印数据根。核对路径后输入完整隧道 ID。通过客户端摘要和本机检查后，在本机控制台隐藏提示中输入受限的 Tunnels Read + Use 运行密钥。不要把它放进聊天、脚本、系统环境或命令行参数。运行密钥只由该次进程在内存中传给官方客户端。脚本使用临时目录和隔离环境，不加载个人隧道配置，使用默认全球控制面，不适用于依赖组织代理或 mTLS 的部署。脚本不会启用云端 Worker 或定时任务。
5. 窗口显示就绪后，按下节第 3 步在 ChatGPT 创建连接。先用 list_tasks 验证身份，再用 [合成题 PDF](../../Tests/MCP/evidence/input.pdf) 验收。健康端点就绪不能证明工具调用成功。若诊断失败，先看客户端版本、授权服务器元数据、工作区关联和运行密钥权限，切勿关闭 OAuth 检测。
6. 用 Ctrl+C 停止联合启动的 MCP 和隧道。也可以在相同数据根运行「停止MCP与Worker.cmd」，该操作还会请求 Worker 停止。尚未输入密钥时按回车退出。使用下节独立启动的隧道要在其终端另行停止。正式使用时为正式数据根单独配置，勿将测试记录导入正式数据库。

## Secure MCP Tunnel

先核对 [官方隧道指南](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)、[客户端安装与配置](https://github.com/openai/tunnel-client) 和 [ChatGPT 自定义 MCP](https://developers.openai.com/api/docs/guides/custom-mcp-server)。当前没有启用隧道。以下操作涉及账号和远程访问，须由本人决定并授权。

Windows x64 的项目版客户端安装在 `.tools/tunnel-client.exe`，无需管理员权限，未加入 PATH。重装可用 `.\Scripts\install_tunnel.ps1`，只下载并校验 [OpenAI 官方 v0.0.23](https://github.com/openai/tunnel-client/releases/tag/v0.0.23) 的固定版本，校验失败时停止。不要关闭执行策略。升级版本时须按官方发布信息重新核对压缩包及可执行文件摘要。

1. 在 [Platform Tunnels 管理页](https://platform.openai.com/settings/organization/tunnels) 确认目标组织与 ChatGPT 工作区关联。创建方需要 Tunnels Read + Manage，运行密钥和插件操作者需要 Read + Use。使用官方提供的适配当前系统的客户端。若没有可用的 Windows 构建或工作区入口，请先停留在本机模式。
2. 按官方方式将受限运行密钥注入单独的隧道进程环境 CONTROL_PLANE_API_KEY，不写入本项目、脚本、命令历史或审计。将实际隧道 ID 赋给 CONTROL_PLANE_TUNNEL_ID。将下方认证域替换为本人的授权服务器精确源，按实际版本帮助核对命令。只允许出站访问，不改路由器。

```powershell
.\.tools\tunnel-client.exe help quickstart
.\.tools\tunnel-client.exe help samples
$env:MCP_OAUTH_TRUSTED_ORIGINS = 'https://auth.example.com'
.\.tools\tunnel-client.exe init --sample sample_mcp_with_dcr --profile study --tunnel-id $env:CONTROL_PLANE_TUNNEL_ID --mcp-server-url http://127.0.0.1:8767/mcp
.\.tools\tunnel-client.exe doctor --profile study --explain
.\.tools\tunnel-client.exe run --profile study
```

3. 仅在 doctor 通过且运行状态显示就绪和轮询后，进入 [ChatGPT Plugins](https://chatgpt.com/plugins)，加号 → Add custom MCP server → Connection 选择 Tunnel → 选择对应隧道 → OAuth → 阅读风险提示并按本人意愿创建。按 [连接测试指南](https://developers.openai.com/plugins/deploy/connect-chatgpt) 扫描工具并核对权限。更新工具后 Refresh，另开新聊天 @ 选中插件。客户端入口和可用写入能力受工作区策略影响。
4. 先调用 list_tasks。然后用一份无隐私的小 PDF 测试上传，核对收件箱文件 hash、任务号与来源。只在核实参数和权限后测试写入。电脑关机、休眠或断网时无法调用，ChatGPT 不会自动唤醒电脑。没有主动通知或持续轮询承诺。

## 文件与考试

按 [文件参数规范](https://developers.openai.com/plugins/reference) 声明 files 数组。只传用户选中的原件。普通聊天能否交给该工具须在目标客户端实测。支持 PDF、单帧 PNG/JPEG、UTF-8 TXT/Markdown。HEIC 依赖可解码的 Pillow 插件，本机未检出。一次最多 8 个，答卷合并为 1 个。单文件上限 150 MiB，文本 2 MB，最多 800 页。任务图片超过 24 张或上下文过大转人工。大文件应单独传，隧道有整体时限，超时后先查 list_study_sources 再重传。逐文件保存，批量允许部分成功。原件 SHA-256 即永久 source_id。

下载只允许 Config 中已核验的精确 HTTPS 域名。默认域是候选，真实附件域尚未通过本账号验证。过期请重新选择，重定向被拒绝。拒绝未知域时仅核对域名，不要转发带参数的链接。若普通对话没有传入附件，可以说“打开研习室的文件选择器”，由 open_study_uploader 打开表单。提交答卷时让它携带 exam_id，另需 grading:create，限待作答状态和单份文件。选择文件后请核对日期、科目、是否创建任务，再点确认。组件仅使用宿主提供的 selectFiles、uploadFile、getFileDownloadUrl 与 callTool，组件自身不访问外部网址。没有这些接口时使用本机入口。设备文件确认后会先上传到 ChatGPT，需接受该账号的文件处理方式。替代入口为「本机安全上传.cmd」，设置本次口令后用本机浏览器访问 http://127.0.0.1:8768/ ，用户名 study。它创建本地手动任务，不代表手机已上传成功。答卷也可从原网页考试管理提交。

资料上传返回 job_id 与 job_ids。auto_import=false 时用 import_study_pdf 提交 source_id。答卷 auto_grade=false 时用 grade_exam 提交 exam_id、source_id。重复请求返回已有记录，已完成任务不重放。命题任务完成后，查看 next_job_id，独立验算通过才能用原命题编号取卷。批改前 MCP 限制题库正文及报告下载。卷面按考试管理打开；批改后查 get_exam_results 与 get_exam_analysis。

get_exam_paper 和 get_artifact 在结果内嵌不超过 4 MiB 的 MCP 二进制资源，含 SHA-256。在支持组件的宿主中，点击「准备文件并校验」。组件优先读取随结果嵌入的文件。未取得嵌入数据时，调用仅组件可见的 read_artifact_chunk，每次最多 1 MiB，总计最多 48 MiB，每段重新鉴权并核对版本，完整校验通过才提供下载按钮。客户端允许文件分享时还会显示系统分享。真实 ChatGPT 的沙箱下载和手机保存能力未实测，不能据此认定手机可用。隧道不代理任意文件路径。若另行批准部署 HTTPS，可显式设置 public_download=true，代理 /artifacts/，下载请求必须携带有效 Bearer 和 artifacts:read。链接本身不授予权限。未开 HTTPS 下载且组件不支持或文件超过 48 MiB 时，请在本机取得。

## 可选定时与恢复

仅给已授权的常驻 Worker 加 --schedule 才会启用。默认 Asia/Taipei，可改 --zone Asia/Shanghai。周六 22 点至午夜检查次日，按该周日加 7 天是否跨月判定月测，至 2027-12-31。数学与 SS 各一卷，默认 5 题、100 分，周 90 分钟、月 120 分钟，上限 180。普通周日数学 08:50–10:20，订正 10:35–12:05，信号 14:40–16:10，订正 16:25–17:55。月末周日数学 08:50–11:50，信号 14:40–17:40，19:00–21:00 订正与卡片。它只创建任务，不代替人工审批。未开机不补跑。

用「备份研习室.cmd」或网页手动备份。原网页运行期间每天自动备份。恢复前停网页、隧道、MCP、Worker 和上传页，确认目标后依 [项目手册](../../README.md) 恢复。数据库快照不含附件，迁移需另存 Inbox、Sources、Jobs、Questions、Exams、Answers、Reports、Database、Backups 和 Config。恢复可能带回旧授权状态，重新核实并撤销旧授权后再连接。
