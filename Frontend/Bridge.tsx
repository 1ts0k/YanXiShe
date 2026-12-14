import React from "react";
type D = Record<string, any>;
export function Bridge({ info, post }: { info: D; post: Function }) {
  const [checks, setChecks] = React.useState<Record<string, string>>();
  const [checking, setChecking] = React.useState(false);
  const [diagnostic, setDiagnostic] = React.useState<D>();
  if (!info) return <p>请重启本地研习室以加载连接管理。</p>;
  const m = info.services.mcp,
    w = info.services.worker;
  return (
    <div className="bridge">
      <div className="row">
        <b>MCP · 本机 8767</b>
        <em>{m ? "正在运行" : "无近期心跳"}</em>
      </div>
      <p>
        OAuth {info.configured}　{info.account || "未绑定账户"}　远程连接未知
      </p>
      <p>
        Worker {w ? w.job_id || w.executor || "就绪" : "无近期心跳"}
        {" · "}模型及额度未知
      </p>
      <button
        onClick={async () => {
          try {
            const r = await fetch("/api/diagnostics");
            setDiagnostic(await r.json());
          } catch {
            setDiagnostic({ login: "诊断失败" });
          }
        }}
      >
        检查 Codex 环境
      </button>
      <button
        disabled={checking}
        onClick={async () => {
          setChecking(true);
          try {
            const r = await fetch("/api/bridge/preflight", {
              method: "POST",
              headers: { "X-Study": "local" },
            });
            if (!r.ok) throw Error();
            setChecks(await r.json());
          } catch {
            setChecks({ 联调自检: "无法检查，请重启研习室。" });
          } finally {
            setChecking(false);
          }
        }}
      >
        {checking ? "检查中…" : "联调自检"}
      </button>
      {checks && (
        <div aria-live="polite">
          {Object.entries(checks).map(([k, v]) => (
            <p key={k}>
              <b>{k}</b> · {v}
            </p>
          ))}
        </div>
      )}
      {diagnostic && (
        <p>
          {diagnostic.cli || "未检出 CLI"}　登录 {diagnostic.login}　SDK{" "}
          {diagnostic.sdk ? "已安装" : "未检出"}
        </p>
      )}
      <details>
        <summary>本机授权上限 · {info.scopes.length} 项</summary>
        <p>令牌实际权限取决于账号授权。修改会立即使已签发令牌失效。</p>
        {info.account && (
          <form
            key={info.scopes.join()}
            onSubmit={(e) => {
              e.preventDefault();
              const scopes = new FormData(e.currentTarget).getAll("scope");
              if (confirm("确认调整权限并使旧令牌失效？"))
                post("permissions", { scopes });
            }}
          >
            {info.available.map((s: string) => (
              <label key={s}>
                <input
                  type="checkbox"
                  name="scope"
                  defaultChecked={info.scopes.includes(s)}
                  value={s}
                />
                {s}
              </label>
            ))}
            <button>更新权限</button>{" "}
            <button
              type="button"
              onClick={() => {
                if (confirm("确认撤销全部 MCP 权限？"))
                  post("permissions", { scopes: [] });
              }}
            >
              全部撤销
            </button>
          </form>
        )}
      </details>
      <details>
        <summary>ChatGPT 收件箱 · {info.receipts.length} 份</summary>
        {info.receipts.map((x: D) => (
          <div key={x.source_id} className="exam">
            <a
              href={"/api/file/" + x.source_id}
              target="_blank"
              rel="noreferrer"
            >
              {x.name}
            </a>
            <p>
              {x.received}　{x.subject || "科目待定"}　
              {x.study_date || "日期待定"}　{x.pages} 页
            </p>
            <small>
              归档时 SHA-256 已校验 · {x.status || "已保存"} · 关联{" "}
              {x.question_count} 题 · 新增 {x.new_questions} 题 · 待审{" "}
              {x.review_count} 项
            </small>
          </div>
        ))}
      </details>
      <details>
        <summary>每日汇报 · 最近 {info.reports.length} 个版本</summary>
        {info.reports.map((x: D) => {
          const d = JSON.parse(x.payload);
          return (
            <div className="exam" key={x.day + x.version}>
              <b>
                {x.day} · 第 {x.version} 版
              </b>
              <p>
                学习 {d.effective_study_minutes ?? "未知"} 分钟　计划完成{" "}
                {d.plan_completion == null ? "未知" : d.plan_completion + "%"}
              </p>
              <p>
                手机 {d.non_study_phone_minutes ?? "未知"} 分钟　直播{" "}
                {d.live_study_status || "未知"}
              </p>
              <p>{d.tomorrow_plan}</p>
            </div>
          );
        })}
      </details>
      <details>
        <summary>安全审计 · {info.audit[0]?.created || "暂无调用"}</summary>
        {info.audit.map((x: D) => (
          <div key={x.id} className="exam">
            <b>
              {x.tool} · {x.outcome}
            </b>
            <p>
              {x.created}　{x.principal || "未认证"}　{x.job_id}
            </p>
            <small>{x.summary}</small>
          </div>
        ))}
      </details>
    </div>
  );
}
export function JobActions({ j, post }: { j: D; post: Function }) {
  const act = (action: string) => {
    if (
      confirm(action === "cancel" ? "确认取消任务？" : "故障已解决并确认重试？")
    )
      post("queue", { action, job_id: j.id });
  };
  return (
    <div className="bridge">
      <p>
        {j.origin || "本机"}　{j.stage || j.status}　{j.summary}　
        {j.artifacts?.join(" · ")}
      </p>
      {j.status === "等待授权" && (
        <button
          onClick={() => {
            if (
              confirm(
                "确认将该任务所需的资料交给云端 Codex 处理，并使用账号额度？",
              )
            )
              post("queue", { action: "approve", job_id: j.id });
          }}
        >
          批准本次处理
        </button>
      )}
      {(["等待执行", "等待授权"].includes(j.status) || j.worker) && (
        <button onClick={() => act("cancel")}>取消任务</button>
      )}
      {["执行失败", "已中断"].includes(j.status) && j.retries < 3 && (
        <button onClick={() => act("retry")}>重试任务</button>
      )}
      {j.status === "等待审核" && (
        <button
          onClick={() => {
            const text = prompt(
              "填写澄清依据。保存后由人工继续处理，不会直接发布。",
            );
            if (text?.trim()) post("clarify", { job_id: j.id, text });
          }}
        >
          补充审核意见
        </button>
      )}
    </div>
  );
}
