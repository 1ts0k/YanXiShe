import { Bridge, JobActions } from "./Bridge";
import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutDashboard,
  CalendarDays,
  BookOpen,
  Network,
  Layers,
  ClipboardList,
  ChartNoAxesCombined,
  Settings2,
  Plus,
  Upload,
  ChevronRight,
  PanelLeft,
  CircleCheck,
  CalendarClock,
  Timer,
  Pause,
  Play,
  Eye,
  CircleHelp,
  Check,
  Menu,
  X,
  ArrowUpRight,
  Sun,
  Moon,
  FileText,
  Search,
  Inbox,
  CalendarRange,
  HardDrive,
  BookOpenText,
  FolderOpen,
  Copy,
} from "lucide-react";
import katex from "katex";
import "katex/dist/katex.min.css";
import "./style.css";
import { OverviewStats, Calendar, Subjects } from "./Overview";

type D = Record<string, any>;
const nav = [
  "学习总览",
  "每日记录",
  "每日复习",
  "个人题库",
  "知识图谱",
  "智能出题",
  "考试管理",
  "学习分析",
  "任务中心",
  "系统设置",
];
const icons = [
  LayoutDashboard,
  CalendarDays,
  CalendarClock,
  BookOpen,
  Network,
  Layers,
  ClipboardList,
  ChartNoAxesCombined,
  Inbox,
  Settings2,
];

const jobs: D = {
  import_pdf: "资料识别",
  analyze_questions: "题目关联分析",
  generate_exam: "生成试卷",
  generate_variants: "生成变式",
  verify_questions: "独立验算",
  grade_exam: "答卷批改",
  update_mastery: "练习评估",
  generate_report: "学习报告",
};
const fmt = (s: string) =>
  s.replace(
    /-(\d+)-(\d+)/,
    (_, m, d) => "年" + Number(m) + "月" + Number(d) + "日",
  );

const lv = (v: any) => (v == null ? "待评估" : "Lv." + v);
const sum = (ar: any[], key: string) => ar.reduce((s, x) => s + x[key], 0);
const unique = (ar: any[]) => Array.from(new Set(ar));
const opt = (values: any[]) =>
  values.map((x) => (
    <option key={x} value={x}>
      {x}
    </option>
  ));
function Formula({ text = "" }) {
  return (
    <span className="formula">
      {String(text)
        .split(
          /(\$\$[\s\S]*?\$\$|\$[^$]+?\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\])/g,
        )
        .map((s, i) => {
          if (!(i % 2)) return s;
          const n = s.startsWith("$") && !s.startsWith("$$") ? 1 : 2;
          return (
            <span
              key={i}
              dangerouslySetInnerHTML={{
                __html: katex.renderToString(s.slice(n, -n), {
                  displayMode: s.startsWith("$$") || s.startsWith("\\["),
                  throwOnError: false,
                  trust: false,
                  maxExpand: 500,
                  maxSize: 10,
                }),
              }}
            />
          );
        })}
    </span>
  );
}
async function api(route: string, data?: any) {
  const form = data instanceof FormData;
  const r = await fetch(
    "/api/" + route,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "X-Study": "local",
            ...(form ? {} : { "Content-Type": "application/json" }),
          },
          body: form ? data : JSON.stringify(data),
        },
  );
  if (!r.ok) throw Error(String((await r.json()).detail || "请求失败"));
  return r.json();
}
function Empty({ children, icon: Icon = Inbox }: any) {
  return (
    <div className="empty">
      <Icon size={28} />
      {children}
    </div>
  );
}
function Panel({ title, action, children, cls = "" }: any) {
  return (
    <section className={"panel " + cls}>
      <div className="row heading">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}
function Modal({ title, close, children }: any) {
  const ref = React.useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className="modal"
      onCancel={close}
      onMouseDown={(e) => {
        if (e.target !== e.currentTarget) return;
        const bounds = e.currentTarget.getBoundingClientRect();
        if (
          e.clientX < bounds.left ||
          e.clientX > bounds.right ||
          e.clientY < bounds.top ||
          e.clientY > bounds.bottom
        )
          close();
      }}
    >
      <div className="modalBody">
        <div className="row heading">
          <h2>{title}</h2>
          <button aria-label="关闭" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
function StudyUploadFields() {
  const [purpose, setPurpose] = useState("study_material");
  const needsQuestion = ["attempt", "correction", "answer"].includes(purpose);
  return (
    <>
      <label>
        上传方式
        <select name="upload_mode" defaultValue="single">
          <option value="single">单题或单份资料</option>
          <option value="batch">每日批量上传</option>
        </select>
      </label>
      <label>
        这次上传的用途
        <select
          name="submission_type"
          value={purpose}
          onChange={(e) => setPurpose(e.target.value)}
        >
          <option value="study_material">学习资料或题目识别</option>
          <option value="question">单题归档</option>
          <option value="attempt">原始作答或独立复测</option>
          <option value="correction">订正过程</option>
          <option value="answer">教材参考答案</option>
        </select>
      </label>
      <label>
        处理方式
        <select name="processing_mode" defaultValue="confirm">
          <option value="confirm">先归档，等待确认</option>
          <option value="archive">仅归档</option>
          <option value="queue">加入现有任务队列</option>
          <option value="immediate">队列优先处理</option>
        </select>
      </label>
      <label>
        题目永久 ID（{needsQuestion ? "必填" : "已知时填写"}）
        <input
          name="question_id"
          required={needsQuestion}
          placeholder="例如 HM-…"
        />
      </label>
      {(purpose === "attempt" || purpose === "correction") && (
        <label>
          关联作答 ID（订正必填，追加修订时填写）
          <input
            name="attempt_id"
            required={purpose === "correction"}
            placeholder="例如 ATT-…"
          />
        </label>
      )}
      {purpose === "attempt" && (
        <>
          <label>
            作答类型
            <select name="activity_type">
              <option value="original">首次原始作答</option>
              <option value="independent_retest">本人确认的独立复测</option>
            </select>
          </label>
          <label>
            作答状态
            <select name="attempt_status">
              <option value="unknown">未知</option>
              <option value="not_attempted">未尝试或仅请求讲解</option>
              <option value="partial">部分完成</option>
              <option value="completed">已完成，等待批改</option>
            </select>
          </label>
          <label>
            独立性
            <select name="independence">
              <option value="unknown">未知</option>
              <option value="independent">本人确认独立</option>
              <option value="hinted">使用提示</option>
              <option value="answer_viewed">看过答案</option>
            </select>
          </label>
          <label>
            作答时使用提示
            <select name="hint_used">
              <option value="">未知</option>
              <option value="0">否</option>
              <option value="1">是</option>
            </select>
          </label>
          <label>
            作答时查看答案
            <select name="answer_viewed">
              <option value="">未知</option>
              <option value="0">否</option>
              <option value="1">是</option>
            </select>
          </label>
          <small>
            独立复测须选择「本人确认独立」，并确认使用提示和查看答案均为「否」。
          </small>
        </>
      )}
    </>
  );
}
function App() {
  const [db, set] = useState<D>(),
    [err, error] = useState(""),
    [toast, say] = useState(""),
    [busy, working] = useState(false);
  const [page, go] = useState(
      Math.max(0, nav.indexOf(decodeURIComponent(location.hash.slice(1)))),
    ),
    [drawer, open] = useState(false);
  const [collapsed, collapse] = useState(localStorage.sidebar === "collapsed");
  const [chosenDay, pickDay] = useState("");
  const [review, setReview] = useState<D | null>(null);
  const [reviewItemId, setReviewItemId] = useState("");
  const [reviewAnswer, setReviewAnswer] = useState<D | null>(null);
  const [reviewBudget, setReviewBudget] = useState(Number(localStorage.reviewBudget || 75));
  const [uploadRequestKey, setUploadRequestKey] = useState(() => crypto.randomUUID());
  const [reviewFilters, setReviewFilters] = useState<D>({});
  const [modal, pop] = useState(""),
    [detail, show] = useState<D>({}),
    [theme, mode] = useState(
      localStorage.theme ||
        (matchMedia("(prefers-color-scheme:dark)").matches ? "dark" : "light"),
    );
  const [filters, filter] = useState<D>({}),
    [subject, select] = useState("HM"),
    [focus, point] = useState(0),
    [sel, choose] = useState<string[]>([]);
  const [plan, config] = useState<D>({
    subject: "数学",
    category: "周测",
    count: 10,
    minutes: 90,
    total: 100,
    modes: ["原题复现", "条件变式", "多题融合"],
    topics: [],
    history: 30,
    novel: 20,
    difficulty: "均衡",
    coverage: 1,
    emphasis: {},
  });
  async function load() {
    try {
      set(await api("state"));
    } catch (e) {
      error("无法读取本地数据，请检查服务。");
    }
  }
  useEffect(() => {
    load();
    const t = setInterval(load, 8000);
    const f = () =>
      go(Math.max(0, nav.indexOf(decodeURIComponent(location.hash.slice(1)))));
    window.addEventListener("hashchange", f);
    return () => {
      clearInterval(t);
      window.removeEventListener("hashchange", f);
    };
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.theme = theme;
  }, [theme]);
  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => say(""), 4800);
      return () => clearTimeout(t);
    }
  }, [toast]);
  useEffect(() => {
    if (!drawer) return;
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") open(false);
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [drawer]);
  useEffect(() => {
    if (page !== 2 || !db) return;
    let live = true;
    const refresh = async () => {
      try {
        const value = await api("reviews/today");
        if (live) setReview(value);
      } catch {
        if (live) error("无法读取今日复习队列");
      }
    };
    api("reviews/generate", { budget_minutes: Number(localStorage.reviewBudget || 75) })
      .then((value) => {
        if (live) {
          setReview(value);
          setReviewBudget(value.budget_minutes);
        }
      })
      .catch((e: any) => live && error(e.message));
    const timer = setInterval(refresh, 5000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [page, db?.today]);
  if (!db) return <div className="empty">{err || "正在打开本地资料…"}</div>;
  const {
    today,
    config: cfg,
    logs,
    questions: qs,
    nodes,
    exams,
    attempts,
    schedule,
  } = db;
  const subjects = Object.keys(db.subjects).filter(
      (x) => x != "PO" || cfg.politics,
    ),
    sub = (s: string) => db.subjects[s] || s;
  const subjectsList = subjects.map((x) => (
    <option value={x} key={x}>
      {sub(x)}
    </option>
  ));
  const name = (id: number) =>
    nodes.find((n: D) => n.id == id)?.name || "未关联";
  const pending = db.jobs.filter((x: D) => !["执行完成","已取消"].includes(x.status)),
    due = qs.filter((q: D) => q.due <= today),
    weak = nodes.filter((n: D) => n.level != null && n.level < 3);
  const past = exams.filter((e: D) => e.status == "已批改"),
    ahead = Math.ceil((Date.parse(cfg.target) - Date.parse(today)) / 86400000);
  function jump(i: number) {
    open(false);
    go(i);
    location.hash = nav[i];
    window.scrollTo(0, 0);
    pop("");
    error("");
  }
  async function post(route: string, data: any, redirect?: number) {
    if (busy) return;
    working(true);
    error("");
    try {
      const r = await api(route, data);
      await load();
      if (route === "study-uploads") setUploadRequestKey(crypto.randomUUID());
      if (route === "log" && filters.day) filter({ day: data.day });
      pop("");
      if (redirect != null && !r.duplicate) jump(redirect);
      say(
        r.processing_status
          ? r.processing_status === "waiting_execution"
            ? "原件和上传关联已保存，任务等待执行。未调用 AI。"
            : r.processing_status === "processing"
              ? "原件已关联到正在执行的任务。"
              : r.processing_status === "already_processed"
                ? "复用了已有处理结果，没有重放任务。"
                : r.processing_status === "task_needs_attention"
                  ? "已有任务失败或待审核，请先处理原任务。"
            : r.processing_status === "archived_waiting_confirmation"
              ? "原件已归档，等待你确认后处理。"
              : "原件已归档，未创建处理任务。"
          : r.duplicate
          ? "相同文件已归档，未重复导入"
          : r.job
            ? "任务已保存，请手动启动 Codex 处理"
            : r.name
              ? "已备份至 Backups / " + r.name
              : "已保存",
      );
    } catch (e: any) {
      error(e.message);
    } finally {
      working(false);
    }
  }
  async function reviewRequest(route: string, data: D) {
    working(true);
    error("");
    try {
      const result = await api(route, data);
      if (route.endsWith("/event") && data.action === "view_answer") {
        setReviewAnswer({ ...result, item_id: route.split("/")[2] });
      } else if (route.endsWith("/event") && data.action === "request_hint") {
        say("已记录提示请求。本地版尚未接入自动提示生成。");
      }
      const current = await api("reviews/today");
      setReview(current);
      if (route.endsWith("/self-assess") || route.endsWith("/submit")) {
        say(result.mastery_changed === false ? "已保存。正式掌握等级未改变。" : "已保存");
      }
      return result;
    } catch (e: any) {
      error(e.message);
      return null;
    } finally {
      working(false);
    }
  }
  async function changeReviewBudget(value: number) {
    setReviewBudget(value);
    localStorage.reviewBudget = String(value);
    if (!review) return;
    working(true);
    try {
      setReview(await api("reviews/budget", { session_id: review.id, budget_minutes: value }));
    } catch (e: any) {
      error(e.message);
    } finally {
      working(false);
    }
  }
  function form(fn: any) {
    return (e: any) => {
      e.preventDefault();
      const f = new FormData(e.currentTarget);
      fn(Object.fromEntries(f), f);
    };
  }
  async function read(id: string) {
    try {
      show(await api("questions/" + id));
      pop("题目详情");
    } catch (e: any) {
      error(e.message);
    }
  }
  const more = (i: number, label = "查看全部") => (
    <button type="button" className="link" onClick={() => jump(i)}>
      {label}
      <ChevronRight size={14} />
    </button>
  );
  function start(cat: string, scheduled = "") {
    config({
      ...plan,
      scheduled,
      category: cat,
      minutes: cat == "月测" ? 120 : 90,
      history: cat == "月测" ? 40 : 30,
      novel: cat == "月测" ? 30 : 20,
    });
    jump(5);
  }
  const history = (id: string) => attempts.filter((a: D) => a.qid == id);
  const scheduleRow = (d: D) => (
    <button
      key={d.day}
      className="item wide"
      onClick={() => start(d.kind, d.day)}
    >
      <div className={"datebox" + (d.kind === "月测" ? " monthly" : "")}>
        {Number(d.day.slice(5, 7))}月<b>{Number(d.day.slice(-2))}</b>
      </div>
      <div className="grow">
        <b>
          {d.kind} <span className="examSubjects">数学、信号与系统</span>
        </b>
        <small>星期日　每科 {d.kind == "月测" ? "120" : "90"} 分钟</small>
      </div>
      <ChevronRight />
    </button>
  );
  const logRows = (ar: D[]) =>
    ar.length ? (
      ar.map((l) => (
        <div className="item" key={l.id}>
          <FileText />
          <div className="grow">
            <b>
              {sub(l.subject)}　{l.minutes} 分钟
            </b>
            <small>
              {l.day}　{JSON.parse(l.topics).map(name).join("、")}
            </small>
            <Formula text={l.content} />
          </div>
          {l.file && (
            <a target="_blank" href={"/api/file/" + l.file}>
              原件
            </a>
          )}
        </div>
      ))
    ) : (
      <Empty icon={CalendarRange}>还没有学习记录</Empty>
    );
  const trend = (
    <Panel title="成绩趋势">
      {past.length ? (
        <>
          {["周测", "月测", "专项"].map((cat) => {
            const ar = past
              .filter((e: D) => e.config.category == cat)
              .slice(0, 12)
              .reverse();
            return (
              ar.length > 0 && (
                <div key={cat}>
                  <h3>{cat}得分率</h3>
                  <div className="bars">
                    {ar.map((e: D) => (
                      <div key={e.id} title={sub(e.config.subject)}>
                        <small>
                          {Math.round((e.score / e.config.total) * 100)}%
                        </small>
                        <i
                          style={{
                            height: Math.max(
                              2,
                              (100 * e.score) / e.config.total,
                            ),
                          }}
                        />
                        <small>{e.created.slice(5, 10)}</small>
                      </div>
                    ))}
                  </div>
                </div>
              )
            );
          })}
        </>
      ) : (
        <Empty icon={ChartNoAxesCombined}>完成首次批改后显示得分趋势</Empty>
      )}
    </Panel>
  );
  const chosenPlan = schedule.find((d: D) => d.day === chosenDay);
  const dayLogs = logs.filter((l: D) => l.day === chosenDay);
  const dayAttempts = attempts.filter((a: D) => a.day === chosenDay);
  const home = (
    <div className="dashboard">
      <div className="columns top">
        <OverviewStats
          logs={logs}
          count={qs.length}
          due={due.length}
          ahead={ahead}
          target={fmt(cfg.target) + (cfg.tentative ? "（暂定）" : "")}
          select={(to) => {
            if (to === "settings") return jump(9);
            filter(to === "due" ? { due: today } : {});
            jump(to === "logs" ? 1 : 2);
          }}
        />
        <Calendar
          today={today}
          logs={logs}
          schedule={schedule}
          onPick={(day) => {
            pickDay(day);
            pop("日历详情");
          }}
        />
      </div>
      <div className="columns dashboardBody">
        <div className="mainStack">
          <Subjects
            subjects={subjects}
            names={db.subjects}
            logs={logs}
            nodes={nodes}
            onSelect={(s) => {
              select(s);
              point(0);
              jump(4);
            }}
          />
          <Panel title="最近学习记录" action={more(1)}>
            {logRows(logs.slice(0, 3))}
          </Panel>
        </div>
        <div className="sideStack">
          <Panel title="复习清单" cls="review" action={more(2, "进入每日复习")}>
            <div className="switches">
              {["已逾期", "今日到期", "薄弱考点"].map((k, i) => (
                <button
                  key={k}
                  onClick={() => {
                    filter(i === 2 ? {} : { when: i + 1 });
                    jump(i === 2 ? 7 : 2);
                  }}
                >
                  <strong>
                    {
                      [
                        due.filter((q: D) => q.due < today).length,
                        due.filter((q: D) => q.due === today).length,
                        weak.length,
                      ][i]
                    }
                  </strong>
                  <small>{k}</small>
                </button>
              ))}
            </div>
            {due.length ? (
              due.slice(0, 3).map((q: D) => (
                <button
                  key={q.id}
                  className="item wide"
                  onClick={() => read(q.id)}
                >
                  <span className="grow">{q.topic}</span>
                  <small>{q.due}</small>
                  <ChevronRight />
                </button>
              ))
            ) : (
              <div className="clear">
                <CircleCheck size={17} />
                今天没有待复习的题目
              </div>
            )}
          </Panel>
          <Panel cls="upcoming" title="近期考试" action={more(6, "考试管理")}>
            {schedule.slice(0, 2).map(scheduleRow)}
          </Panel>
          {trend}
        </div>
      </div>
    </div>
  );
  const records = (
    <div className="columns">
      <div>
        <Panel
          title="学习记录"
          action={
            <input
              type="date"
              value={filters.day || ""}
              onChange={(e) => filter({ day: e.target.value })}
            />
          }
        >
          {logRows(logs.filter((l: D) => !filters.day || l.day == filters.day))}
        </Panel>
        <Panel title="每日作答">
          {attempts
            .filter((a: D) => !filters.day || a.day == filters.day)
            .map((a: D) => (
              <button
                className="item wide"
                key={a.id}
                onClick={() => read(a.qid)}
              >
                {a.day}　{a.qid}　{a.score}/{a.total}
              </button>
            ))}
          {!(filters.day
            ? attempts.some((a: D) => a.day === filters.day)
            : attempts.length) && <Empty>暂无作答记录</Empty>}
        </Panel>
      </div>
      <Panel title="资料归档" action={more(8, "处理状态")}>
        {db.files.length ? (
          db.files.map((f: D) => (
            <a
              key={f.id}
              className="item"
              href={"/api/file/" + f.id}
              target="_blank"
            >
              <FileText />
              <span className="grow">
                {f.name}
                <small>
                  {f.created.slice(0, 10)}　{f.pages} 页
                </small>
              </span>
              <ArrowUpRight />
            </a>
          ))
        ) : (
          <Empty icon={FolderOpen}>导入 PDF 或图片后可查看原件</Empty>
        )}
      </Panel>
    </div>
  );
  const reviewItems: D[] = review?.items || [];
  const visibleReviewItems = reviewItems.filter((item: D) => {
    const q = item.question;
    if (reviewFilters.subject && q.subject !== reviewFilters.subject) return false;
    if (reviewFilters.task_type && item.task_type !== reviewFilters.task_type) return false;
    if (reviewFilters.difficulty && q.difficulty !== Number(reviewFilters.difficulty)) return false;
    if (reviewFilters.overdue === "逾期" && item.due_at >= today) return false;
    if (reviewFilters.overdue === "今日" && item.due_at !== today) return false;
    return true;
  });
  const selectedReview = reviewItems.find((item: D) => item.id === reviewItemId) || reviewItems[0];
  const reviewCenter = (
    <div className="stack">
      <Panel
        title="今日复习队列"
        action={review ? (
          <label>每日预算
            <select aria-label="每日复习预算" value={reviewBudget} onChange={(e) => changeReviewBudget(Number(e.target.value))}>
              {[30, 45, 60, 75, 90, 120, 180].map((minutes) => <option key={minutes} value={minutes}>{minutes} 分钟</option>)}
            </select>
          </label>
        ) : null}
      >
        {review ? (
          <>
            <div className="reviewStats">
              <div><strong>{review.scheduled_count}</strong><small>预算内题目</small></div>
              <div><strong>{review.waitlisted_count}</strong><small>待安排</small></div>
              <div><strong>{review.completed_count}</strong><small>已完成</small></div>
              <div><strong>{review.pending_grade_count}</strong><small>等待批改</small></div>
              <div><strong>{review.estimated_minutes} 分</strong><small>预计耗时</small></div>
              <div><strong>{Math.round(review.actual_seconds / 60)} 分</strong><small>实际计时</small></div>
            </div>
            <p className="muted">队列按逾期时间、已有等级、知识点重要度和历史失分排序。同一日期重复打开不会重复建题。超出预算的项目保留在待安排队列。</p>
            <div className="filters">
              <select aria-label="复习科目筛选" value={reviewFilters.subject || ""} onChange={(e) => setReviewFilters({ ...reviewFilters, subject: e.target.value })}><option value="">全部科目</option>{subjectsList}</select>
              <select aria-label="复习类型筛选" value={reviewFilters.task_type || ""} onChange={(e) => setReviewFilters({ ...reviewFilters, task_type: e.target.value })}><option value="">全部任务类型</option>{opt(unique(reviewItems.map((item: D) => item.task_type)))}</select>
              <select aria-label="逾期筛选" value={reviewFilters.overdue || ""} onChange={(e) => setReviewFilters({ ...reviewFilters, overdue: e.target.value })}><option value="">所有日期</option>{opt(["逾期", "今日"])}</select>
              <select aria-label="题目难度筛选" value={reviewFilters.difficulty || ""} onChange={(e) => setReviewFilters({ ...reviewFilters, difficulty: e.target.value })}><option value="">全部难度</option>{opt([1, 2, 3, 4, 5])}</select>
            </div>
          </>
        ) : <Empty icon={Timer}>正在创建今日复习队列…</Empty>}
      </Panel>
      {review && reviewItems.length ? (
        <div className="columns equal">
          <Panel title={"复习题目 · " + visibleReviewItems.length}>
            {visibleReviewItems.map((item: D) => (
              <button key={item.id} className={"item wide " + (selectedReview?.id === item.id ? "active" : "")} onClick={() => { setReviewItemId(item.id); setReviewAnswer(null); }}>
                <span className="grow"><b>{item.question.topic}</b><small>{sub(item.question.subject)} / {item.question.chapter} · {item.task_type}</small></span>
                <small>{item.status === "待安排" ? "预算外" : item.status} · {item.due_at}</small>
              </button>
            ))}
            {!visibleReviewItems.length && <Empty>没有符合筛选条件的复习题</Empty>}
          </Panel>
          <Panel title={selectedReview ? selectedReview.question.topic + " · " + selectedReview.question.id : "选择复习题目"}>
            {selectedReview ? (
              <div className="stack">
                <small>{sub(selectedReview.question.subject)} / {selectedReview.question.chapter} · 难度 {selectedReview.question.difficulty} · 预计 {selectedReview.estimate_minutes} 分钟</small>
                <Formula text={selectedReview.question.body} />
                {selectedReview.question.pictures?.map((picture: string) => <img key={picture} src={"/api/picture/" + picture.split("/").pop()} />)}
                <div className="tools">
                  <Timer size={18} />
                  <b>{Math.floor(selectedReview.elapsed_seconds / 60)}:{String(selectedReview.elapsed_seconds % 60).padStart(2, "0")}</b>
                  {!selectedReview.timer_running && selectedReview.status !== "已完成" && selectedReview.status !== "待批改" && selectedReview.status !== "待人工确认" && <>
                    <button onClick={() => reviewRequest("reviews/items/" + selectedReview.id + "/event", { action: "start", mode: "训练" })}><Play size={16} />开始训练计时</button>
                    <button onClick={() => reviewRequest("reviews/items/" + selectedReview.id + "/event", { action: "start", mode: "严格测试" })}><Play size={16} />严格测试</button>
                  </>}
                  {selectedReview.timer_running && <button onClick={() => reviewRequest("reviews/items/" + selectedReview.id + "/event", { action: "pause" })}><Pause size={16} />暂停</button>}
                  {selectedReview.mode !== "严格测试" && selectedReview.status !== "已完成" && <button onClick={() => reviewRequest("reviews/items/" + selectedReview.id + "/event", { action: "request_hint" })}><CircleHelp size={16} />请求提示</button>}
                  {selectedReview.mode !== "严格测试" && selectedReview.status !== "已完成" && <button onClick={() => reviewRequest("reviews/items/" + selectedReview.id + "/event", { action: "view_answer" })}><Eye size={16} />查看答案</button>}
                  {selectedReview.status !== "已完成" && <button onClick={() => reviewRequest("reviews/items/" + selectedReview.id + "/defer", {})}>延期一天</button>}
                </div>
                {reviewAnswer?.item_id === selectedReview.id && <details open><summary>{reviewAnswer.source}</summary><Formula text={reviewAnswer.answer || "暂无已核验的参考解答。"} /></details>}
                {selectedReview.mode === "严格测试" && selectedReview.status !== "待批改" && selectedReview.status !== "待人工确认" && (
                  <>
                    <form className="stack" onSubmit={form((d: D) => reviewRequest("reviews/items/" + selectedReview.id + "/submit", d))}>
                      <label>完整解题过程<textarea name="answer_text" required placeholder="逐步记录推导、计算与结论" /></label>
                      <label><input name="independent" type="checkbox" defaultChecked />独立完成</label>
                      <button className="primary"><Check size={16} />提交严格作答</button>
                    </form>
                    <button onClick={() => { setReviewItemId(selectedReview.id); pop("上传复习答卷"); }}><Upload size={16} />上传手写答卷</button>
                  </>
                )}
                {selectedReview.mode !== "严格测试" && selectedReview.status !== "已完成" && (
                  <form className="stack" onSubmit={form((d: D) => reviewRequest("reviews/items/" + selectedReview.id + "/self-assess", d))}>
                    <label>快速自评<select name="assessment" required>{opt(["完全不会", "需要提示", "独立完成但不熟练", "熟练完成"])}</select></label>
                    <small>自评只调整下次复习日期，不会提高或降低正式掌握等级。已请求提示或查看答案的记录会保留。</small>
                    <button className="primary"><Check size={16} />记录快速复习</button>
                  </form>
                )}
                {(selectedReview.status === "待批改" || selectedReview.status === "待人工确认") && <p role="status">答卷已保留，尚未完成逐步骤批改。正式掌握等级未改变。</p>}
                {selectedReview.mode === "严格测试" && <small>严格模式提交前隐藏答案。提示事件会被记录，但本地版尚未接入自动提示生成。</small>}
              </div>
            ) : <Empty>请从左侧选择复习题</Empty>}
          </Panel>
        </div>
      ) : review ? <Empty icon={CircleCheck}>今天没有到期复习题。新到期题目会在队列创建时加入。</Empty> : null}
    </div>
  );
  const filtered = qs.filter((q: D) =>
    Object.entries(filters).every(
      ([k, v]) =>
        !v ||
        (k == "text"
          ? [q.id, q.body, q.topic, q.chapter, ...q.secondary.map(name)]
              .join(" ")
              .toLowerCase()
              .includes(v.toLowerCase())
          : k == "error"
            ? [
                ...q.errors,
                ...history(q.id).flatMap((a: D) => a.detail.errors),
              ].includes(v)
            : k == "due"
              ? q.due <= v
              : k == "when"
                ? v == 1
                  ? q.due < today
                  : q.due == today
                : k == "level"
                  ? lv(q.level) == v
                  : k == "day"
                    ? true
                    : q[k] == v),
    ),
  );
  function task(type: string, ids = sel, instruction = "") {
    post("job", { type, ids, instruction }, 8);
  }
  const bank = (
    <Panel
      title={"题目检索 · " + filtered.length}
      action={
        <button
          className="link"
          onClick={() => {
            filter({});
            choose([]);
          }}
        >
          清除筛选
        </button>
      }
    >
      <div className="filters">
        <label className="search">
          <Search />
          <input
            placeholder="搜索题干、编号或知识点"
            value={filters.text || ""}
            onChange={(e) => filter({ ...filters, text: e.target.value })}
          />
        </label>
        {(
          [
            ["subject", "全部科目", subjectsList],
            ["chapter", "全部章节", opt(unique(qs.map((q: D) => q.chapter)))],
            ["difficulty", "难度", opt([1, 2, 3, 4, 5])],
            [
              "level",
              "掌握等级",
              opt(["待评估", ...Array.from({ length: 6 }, (_, i) => lv(i))]),
            ],
            ["error", "错误类型", opt(db.errors)],
          ] as any[]
        ).map(([k, t, o]) => (
          <select
            key={k}
            aria-label={t}
            value={filters[k] || ""}
            onChange={(e) => filter({ ...filters, [k]: e.target.value })}
          >
            <option value="">{t}</option>
            {o}
          </select>
        ))}
        <label>
          复习截至
          <input
            type="date"
            value={filters.due || ""}
            onChange={(e) => filter({ ...filters, due: e.target.value })}
          />
        </label>
      </div>
      {filters.when && (
        <button onClick={() => filter({})}>
          {filters.when == 1 ? "已逾期" : "今日到期"} <X />
        </button>
      )}
      {!!sel.length && (
        <div className="tools">
          已选 {sel.length} 题
          <button onClick={() => task("analyze_questions")}>关联分析</button>
          <button onClick={() => task("verify_questions")}>申请验算</button>
        </div>
      )}
      {filtered.length ? (
        filtered.map((q: D) => (
          <div key={q.id} className="item">
            <input
              type="checkbox"
              aria-label={q.id}
              checked={sel.includes(q.id)}
              onChange={() =>
                choose(
                  sel.includes(q.id)
                    ? sel.filter((i) => i !== q.id)
                    : [...sel, q.id],
                )
              }
            />
            <button className="grow wide question" onClick={() => read(q.id)}>
              <small>
                {q.id}　{sub(q.subject)} / {q.chapter} / {q.topic}
              </small>
              <Formula text={q.body} />
              <small>
                难度 {q.difficulty}　{lv(q.level)}　复习 {q.due}　{q.source}
              </small>
            </button>
            <ChevronRight />
          </div>
        ))
      ) : (
        <Empty icon={BookOpen}>
          {qs.length
            ? "没有符合条件的题目"
            : "导入资料并完成 Codex 识别后，题目会出现在这里"}
        </Empty>
      )}
    </Panel>
  );
  const q = detail,
    hist = history(q.id);
  const info = (
    <div className="stack">
      <small>
        {q.id}　{q.source}　{q.verification}　{lv(q.level)}
      </small>
      <Formula text={q.body} />
      {q.pictures?.map((p: string) => (
        <img key={p} src={"/api/picture/" + p.split("/").pop()} />
      ))}
      <p>
        首次学习 {q.first}　最近复习 {q.last || "暂无"}　下次复习 {q.due}
      </p>
      <p>
        {q.chapter} / {q.topic}　难度 {q.difficulty}　预计 {q.minutes} 分钟
      </p>
      {["secondary", "prerequisites", "methods"].map(
        (k, i) =>
          q[k]?.length > 0 && (
            <small key={k}>
              {["次要考点", "前置知识", "解题方法"][i]}　
              {q[k].map(name).join("、")}
            </small>
          ),
      )}
      {q.origins?.map((o: D, i: number) => (
        <details key={i}>
          <summary>原始资料 · 第 {o.page} 页</summary>
          <a href={"/api/file/" + o.file + "#page=" + o.page} target="_blank">
            打开原件
          </a>
          <div className="preview">
            <img src={"/api/file/" + o.file + "?page=" + o.page} />
            {[JSON.parse(o.box)].map(([x, y, u, v]) => (
              <div
                key="box"
                style={{
                  left: x * 100 + "%",
                  top: y * 100 + "%",
                  width: (u - x) * 100 + "%",
                  height: (v - y) * 100 + "%",
                }}
              />
            ))}
          </div>
        </details>
      ))}
      {["handwriting", "reference", "solution", "purpose", "rubric"].map(
        (k, i) =>
          q[k] && (
            <details key={k}>
              <summary>
                {
                  [
                    "我的解答",
                    "原资料答案",
                    "补充解析",
                    "设计依据",
                    "评分标准",
                  ][i]
                }
              </summary>
              <Formula text={q[k]} />
            </details>
          ),
      )}
      <div className="tools">
        {q.related?.map((x: string) => (
          <button key={x} onClick={() => read(x)}>
            {x}
          </button>
        ))}
      </div>
      <h3>
        历史作答 · {hist.length} 次　
        {hist.length
          ? "正确率 " +
            Math.round(
              (hist.filter((a: D) => a.detail.correct).length / hist.length) *
                100,
            ) +
            "%"
          : "待评估"}
      </h3>
      {hist.map((a: D) => (
        <details key={a.id}>
          <summary>
            {a.day}　{a.score}/{a.total}　{lv(a.detail.level)}
          </summary>
          <Formula
            text={[
              a.detail.steps,
              a.detail.feedback,
              a.detail.reason,
              a.detail.action,
              a.detail.training,
            ].join("\n")}
          />
          <small>
            {a.detail.seconds} 秒　{a.detail.independent ? "独立" : "非独立"}　
            {a.detail.hint ? "看过提示" : ""}　
            {a.detail.viewed ? "看过答案" : ""}　
            {a.detail.timed ? "限时" : "不限时"}　{a.detail.errors.join("、")}
            　下次复习 {a.detail.due}
          </small>
        </details>
      ))}
      <form
        className="stack"
        onSubmit={form((d: D) => task("update_mastery", [q.id], d.text))}
      >
        <textarea
          name="text"
          required
          placeholder="记录你的解题步骤、耗时、是否限时独立完成、查看提示或答案的情况"
        />
        <button className="primary">提交练习评估任务</button>
      </form>
    </div>
  );
  const ns = nodes.filter((n: D) => n.subject === subject);
  const center = focus || ns[0]?.id,
    selected = nodes.find((x: D) => x.id == center);
  const connections = db.edges.filter((e: D) => e.a == center || e.b == center);
  const tree = (ar: D[], parent: any = null): any =>
    ar
      .filter((n) => n.parent == parent)
      .map((n) => (
        <div className="branch" key={n.id}>
          <button
            className={center == n.id ? "active" : ""}
            onClick={() => point(n.id)}
          >
            {n.name} <small>{n.learned ? lv(n.level) : "Lv.0"}</small>
          </button>
          {tree(ar, n.id)}
        </div>
      ));
  const graph = (
    <div className="columns equal">
      <Panel
        title="知识点树"
        action={
          <button className="link" onClick={() => pop("新增知识点")}>
            <Plus />
            知识点
          </button>
        }
      >
        <select
          value={subject}
          onChange={(e) => {
            select(e.target.value);
            point(0);
          }}
        >
          {subjectsList}
        </select>
        {unique(ns.map((n: D) => n.chapter)).map((ch) => (
          <div key={ch}>
            <h3>{ch}</h3>
            {tree(ns.filter((n: D) => n.chapter == ch))}
          </div>
        ))}
        {!ns.length && <Empty icon={Network}>导入资料或新增已学考点</Empty>}
      </Panel>
      <Panel
        title="知识关联"
        action={
          nodes.length > 1 && (
            <button className="link" onClick={() => pop("建立关联")}>
              建立关联
            </button>
          )
        }
      >
        {selected ? (
          <>
            <div className="graph">
              <b>{selected.name}</b>
              {connections.map(({ a, b, relation }: D, i: number) => (
                <button
                  key={i}
                  onClick={() => {
                    const id = a == center ? b : a;
                    point(id);
                    select(nodes.find((x: D) => x.id == id).subject);
                  }}
                >
                  <i />
                  {a == center ? "→" : "←"} {relation}　
                  {name(a == center ? b : a)}
                </button>
              ))}
            </div>
            {db.notes
              .filter((r: D) => r.node == center)
              .map((r: D) => (
                <details key={r.id}>
                  <summary>
                    {r.kind} · 第 {r.page} 页
                  </summary>
                  <Formula text={r.content} />
                  <a
                    href={"/api/file/" + r.file + "#page=" + r.page}
                    target="_blank"
                  >
                    查看原件
                  </a>
                </details>
              ))}
            <small>
              {selected.chapter} / {selected.kind}　
              {selected.learned ? "已学于 " + selected.learned : "尚未确认学习"}
            </small>
            {!selected.learned && (
              <button
                onClick={() => post("node", { ...selected, learned: today })}
              >
                确认今天已学
              </button>
            )}
            {qs
              .filter(
                (q: D) => q.topic_id == center || q.secondary.includes(center),
              )
              .map((q: D) => (
                <button
                  key={q.id}
                  className="item wide"
                  onClick={() => read(q.id)}
                >
                  {q.id}　{q.kind}　{lv(q.level)}
                </button>
              ))}
          </>
        ) : (
          <Empty>选择一个知识点查看关联</Empty>
        )}
      </Panel>
    </div>
  );
  const update = (k: string, v: any) => config({ ...plan, [k]: v });
  const toggle = (k: string, x: any) =>
    update(
      k,
      plan[k].includes(x)
        ? plan[k].filter((a: any) => a !== x)
        : [...plan[k], x],
    );
  const available = nodes.filter(
    (n: D) =>
      n.learned &&
      (plan.subject == "数学"
        ? ["HM", "LA", "PT"].includes(n.subject)
        : n.subject == plan.subject),
  );
  const weightInputs = (weights: D) =>
    Object.keys(weights).map((k) => (
      <label key={k}>
        {k}
        <input
          name={k}
          type="number"
          min="0"
          max="100"
          required
          defaultValue={weights[k]}
        />
      </label>
    ));
  const compose = (
    <form
      className="columns"
      onSubmit={form((d: D) =>
        post(
          "job",
          {
            type: d.type,
            config: {
              ...plan,
              instruction: d.instruction,
              weights: Object.fromEntries(
                Object.keys(cfg.weights).map((k) => [k, +d[k]]),
              ),
            },
          },
          7,
        ),
      )}
    >
      <div>
        <Panel title="试卷配置">
          <div className="grid">
            <label>
              任务类型
              <select name="type">
                <option value="generate_exam">生成试卷</option>
                <option value="generate_variants">生成变式入库</option>
              </select>
            </label>
            <label>
              考试科目
              <select
                value={plan.subject}
                onChange={(e) =>
                  config({
                    ...plan,
                    subject: e.target.value,
                    topics: [],
                    emphasis: {},
                  })
                }
              >
                <option>数学</option>
                {subjectsList}
              </select>
            </label>
            <label>
              计划日期
              <input
                type="date"
                value={plan.scheduled || ""}
                onChange={(e) => update("scheduled", e.target.value)}
              />
            </label>
            <label>
              考试类型
              <select
                value={plan.category}
                onChange={(e) => start(e.target.value)}
              >
                {opt(["周测", "月测", "专项"])}
              </select>
            </label>
            <label>
              难度
              <select
                value={plan.difficulty}
                onChange={(e) => update("difficulty", e.target.value)}
              >
                {opt(["均衡", "基础", "进阶", "综合", "按表现调整"])}
              </select>
            </label>
            {["count", "minutes", "total", "coverage", "history", "novel"].map(
              (k, i) => (
                <label key={k}>
                  {
                    [
                      "题目数量",
                      "时长（分钟）",
                      "总分",
                      "最少覆盖考点",
                      "历史知识 %",
                      "陌生改编 %",
                    ][i]
                  }
                  <input
                    required
                    type="number"
                    min={i > 3 ? 0 : 1}
                    max={
                      [
                        100,
                        plan.category == "月测" ? 180 : 360,
                        1000,
                        1000,
                        100,
                        100,
                      ][i]
                    }
                    value={plan[k]}
                    onChange={(e) => update(k, +e.target.value)}
                  />
                </label>
              ),
            )}
          </div>
          <p>
            新知识占 {100 - plan.history - plan.novel}
            %，新旧属性与改编方式分别统计。
          </p>
          <h3>出题模式</h3>
          <div className="chips">
            {db.modes.map((m: string) => (
              <button
                type="button"
                key={m}
                className={plan.modes.includes(m) ? "active" : ""}
                onClick={() => toggle("modes", m)}
              >
                {m}
              </button>
            ))}
          </div>
          <textarea name="instruction" placeholder="题型、考试范围和其他要求" />
        </Panel>
        <Panel title="优先级权重">
          <div className="grid">{weightInputs(cfg.weights)}</div>
          <p>
            每项权重乘以对应因素的评分后相加，再乘考点倍率。任务文件保留各项计算结果。
          </p>
        </Panel>
      </div>
      <Panel title="已学知识范围">
        <p>不勾选时覆盖该科全部已学内容。右侧倍率可单独调整考点优先级。</p>
        {available.map((n: D) => (
          <div className="item" key={n.id}>
            <label className="grow">
              <input
                type="checkbox"
                checked={plan.topics.includes(n.id)}
                onChange={() => toggle("topics", n.id)}
              />
              {n.name}　{lv(n.level)}
            </label>
            <input
              aria-label="考点倍率"
              type="number"
              min="0"
              max="10"
              step=".1"
              value={plan.emphasis[n.id] ?? 1}
              onChange={(e) =>
                update("emphasis", {
                  ...plan.emphasis,
                  [n.id]: +e.target.value,
                })
              }
            />
          </div>
        ))}
        {!available.length && (
          <Empty icon={BookOpen}>
            暂无确认已学的知识点{more(4, "去知识图谱确认")}
          </Empty>
        )}
        <button
          className="primary full"
          disabled={!available.length || !plan.modes.length || busy}
        >
          创建 Codex 任务
        </button>
        <p>保存到本地队列，需手动启动 Codex。通过独立验证后才能发布。</p>
      </Panel>
    </form>
  );
  const tests = (
    <div className="columns">
      <Panel title="我的试卷" action={more(5, "配置试卷")}>
        {!exams.length && (
          <Empty icon={ClipboardList}>还没有通过验证的试卷</Empty>
        )}
        {exams.map((e: D) => (
          <div className="exam" key={e.id}>
            <div className="row">
              <b>
                {sub(e.config.subject)} · {e.config.category}
              </b>
              <em>{e.status}</em>
            </div>
            <small>
              {e.config.scheduled || e.created.slice(0, 10)}　{e.config.minutes}{" "}
              分钟　{e.config.count} 题　满分 {e.config.total}
            </small>
            <div className="tools">
              <a
                className="button"
                target="_blank"
                href={"/api/exam/" + e.id + "/paper"}
              >
                打开试卷 <ArrowUpRight />
              </a>
              {e.status == "待作答" && (
                <button
                  className="primary"
                  onClick={() => {
                    show(e);
                    pop("上传答卷");
                  }}
                >
                  上传答卷
                </button>
              )}
              {e.answer && (
                <a href={"/api/file/" + e.answer} target="_blank">
                  答卷
                </a>
              )}
            </div>
            {e.report ? (
              <>
                <h3>
                  成绩 {e.score} / {e.config.total}　用时{" "}
                  {Math.round(e.report.seconds / 60)} 分钟
                </h3>
                <div className="tools">
                  {["solution", "rubric", "coverage", "sources", "cards"].map(
                    (k, i) => (
                      <a
                        key={k}
                        target="_blank"
                        href={"/api/exam/" + e.id + "/" + k}
                      >
                        {
                          [
                            "标准答案",
                            "评分细则",
                            "考点覆盖",
                            "改编来源",
                            "MarginNote 卡片",
                          ][i]
                        }
                      </a>
                    ),
                  )}
                </div>
                {Object.entries(e.report.buckets).map(([k, v]: any) => (
                  <p key={k}>
                    {k}　{v[0]} / {v[1]}　{Math.round((100 * v[0]) / v[1])}%
                  </p>
                ))}
                {e.report.marks.map((m: D, i: number) => (
                  <details key={m.id}>
                    <summary>
                      第 {i + 1} 题　{m.score} 分　{m.seconds} 秒　
                      {m.errors.join("、")}
                    </summary>
                    <Formula
                      text={[m.steps, m.feedback, m.training, m.card].join(
                        "\n",
                      )}
                    />
                  </details>
                ))}
              </>
            ) : (
              <p>闭卷期间仅显示正式试卷，批改后解锁答案和报告。</p>
            )}
          </div>
        ))}
      </Panel>
      <Panel title="考试日历">
        {schedule.map(scheduleRow)}
        <p>
          每月最后一个周日为月测，点击日期配置对应试卷。数学和信号与系统分别建卷。
        </p>
      </Panel>
    </div>
  );
  const analysis = (
    <div className="columns">
      <div>
        {trend}
        <Panel title="历史错误分布">
          {attempts.length ? (
            db.errors.map((x: string) => {
              let count = attempts.filter((a: D) =>
                a.detail.errors.includes(x),
              ).length;
              return (
                <div className="item" key={x}>
                  {x}
                  <progress max={attempts.length} value={count} />
                  {count}
                </div>
              );
            })
          ) : (
            <Empty>尚无可评估的作答</Empty>
          )}
        </Panel>
        <Panel title="间隔与遗忘">
          {[0, 1, 3, 7, 14, 30, 60, 90].map((v, i, ar) => {
            let a = attempts.filter(
              (a: D) =>
                a.detail.gap != null &&
                a.detail.gap >= v &&
                a.detail.gap < (ar[i + 1] || Infinity),
            );
            return (
              <p key={v}>
                间隔 {v}–{ar[i + 1] ? ar[i + 1] - 1 : "∞"} 天　
                {a.length
                  ? "失误 " +
                    a.filter((t: D) => !t.detail.correct).length +
                    " / " +
                    a.length
                  : "待评估"}
              </p>
            );
          })}
        </Panel>
      </div>
      <div>
        <Panel
          title="薄弱考点"
          action={
            <button
              className="link"
              onClick={() =>
                task(
                  "generate_report",
                  qs.map((q: D) => q.id),
                )
              }
            >
              申请分析报告
            </button>
          }
        >
          {weak.length ? (
            weak.map((n: D) => (
              <div className="item" key={n.id}>
                {n.name}　{lv(n.level)}
              </div>
            ))
          ) : (
            <Empty>暂无评定为 Lv.1 或 Lv.2 的考点</Empty>
          )}
        </Panel>
        <Panel title="改进建议">
          {attempts.slice(0, 12).map((a: D) => (
            <div key={a.id} className="exam">
              <b>
                {a.detail.action} · {a.qid}
              </b>
              <p>
                <Formula text={a.detail.training} />
              </p>
            </div>
          ))}
          {!attempts.length && <Empty>批改完成后显示针对性训练建议</Empty>}
        </Panel>
      </div>
    </div>
  );
  const queue = (
    <>
    <Panel title="连接与授权"><Bridge info={db.bridge} post={post}/></Panel>
    <Panel title={"本地任务 · " + pending.length + " 项未完成"}>
      <div className="notice">
        本机任务可复制指令交给 Codex。只有显式启动 Worker 后才会处理 ChatGPT 和定时任务。每 8 秒刷新。
      </div>
      {db.jobs.map((j: D) => (
        <div key={j.id} className="exam">
          <div className="row">
            <b>{jobs[j.type]}</b>
            <em>{j.status}</em>
          </div>
          <small>
            {j.created.replace("T", " ")}　{j.id}
          </small>
          <JobActions j={j} post={post}/>{j.error && <p>{j.error}</p>}
          {j.status == "等待审核" && (
            <p>请向 Codex 说明需要确认的内容并附上任务编号，再继续处理。</p>
          )}
          {j.text && <Formula text={j.text} />}{" "}
          {!["执行完成","已取消","正在执行","等待授权"].includes(j.status) && (
            <button
              onClick={async () => {
                await navigator.clipboard.writeText(
                  "读取 AGENTS.md，处理本地任务 " + j.id + "，验证并记录结果。",
                );
                say("已复制 Codex 指令");
              }}
            >
              <Copy />
              复制任务指令
            </button>
          )}
        </div>
      ))}
      {!db.jobs.length && <Empty>尚未创建任务</Empty>}
    </Panel>
  </>);
  const settings = (
    <div className="columns">
      <form
        onSubmit={form((d: D) => {
          let weights = Object.fromEntries(
            Object.keys(cfg.weights).map((k) => [k, +d[k]]),
          );
          Object.keys(weights).forEach((k) => delete d[k]);
          post("settings", {
            ...d,
            weights,
            tentative: !!d.tentative,
            politics: !!d.politics,
          });
        })}
      >
        <Panel title="备考计划">
          <div className="grid">
            <label>
              备考开始
              <input
                name="start"
                type="date"
                required
                defaultValue={cfg.start}
              />
            </label>
            <label>
              考试日期
              <input
                name="target"
                type="date"
                required
                defaultValue={cfg.target}
              />
            </label>
            <label>
              <input
                name="tentative"
                type="checkbox"
                defaultChecked={cfg.tentative}
              />
              标为暂定日期
            </label>
            <label>
              <input
                name="politics"
                type="checkbox"
                defaultChecked={cfg.politics}
              />
              启用政治
            </label>
            {["school", "outline", "paper", "model"].map((k, i) => (
              <label key={k}>
                {
                  [
                    "目标院校",
                    "考试大纲",
                    "科目、分值与题型",
                    "预留模型名称（未接入）",
                  ][i]
                }
                <input name={k} defaultValue={cfg[k]} />
              </label>
            ))}
          </div>
          <p>只记录模型名称，请勿填写密钥。</p>
          <h3>默认出题权重</h3>
          <div className="grid">{weightInputs(cfg.weights)}</div>
          <button className="primary full">保存设置</button>
        </Panel>
      </form>
      <Panel title="本地数据">
        <p>{db.root}</p>
        <p>
          迁移时请停服复制完整数据目录，用 STUDY_HOME
          指定新位置。恢复数据库请按照 README 停服执行。
        </p>
        <button onClick={() => post("backup", {})}>
          <HardDrive />
          立即备份数据库
        </button>
        {db.backups.map((b: string) => (
          <p key={b}>{b}</p>
        ))}
      </Panel>
    </div>
  );
  const options = nodes.map((n: D) => (
    <option key={n.id} value={n.id}>
      {sub(n.subject)} / {n.name}
    </option>
  ));
  const forms: D = {
    日历详情: (
      <>
        {chosenPlan && scheduleRow(chosenPlan)}
        {dayLogs.length > 0 && (
          <>
            <h3>学习记录　{sum(dayLogs, "minutes")} 分钟</h3>
            {logRows(dayLogs)}
          </>
        )}
        {dayAttempts.length > 0 && <p>当天作答 {dayAttempts.length} 次</p>}
        {!chosenPlan && !dayLogs.length && !dayAttempts.length && (
          <Empty icon={CalendarClock}>
            {chosenDay > schedule.at(-1)?.day
              ? "考试计划只显示接下来六个考试日"
              : chosenDay > today
                ? "当天暂无考试计划"
                : "当天暂无学习记录或作答"}
          </Empty>
        )}
        <div className="tools">
          {chosenDay <= today && (
            <button className="primary" onClick={() => pop("记录学习")}>
              <Plus />
              记录当天学习
            </button>
          )}
          {(dayAttempts.length > 0 || dayLogs.length > 0) && (
            <button
              onClick={() => {
                filter({ day: chosenDay });
                jump(1);
              }}
            >
              查看每日记录
              <ChevronRight size={15} />
            </button>
          )}
        </div>
      </>
    ),
    题目详情: info,
    记录学习: (
      <form
        className="stack"
        onSubmit={form((d: D, f: FormData) =>
          post("log", { ...d, topics: f.getAll("topics").map(Number) }, 1),
        )}
      >
        <div className="grid">
          <label>
            学习日期
            <input
              type="date"
              required
              name="day"
              max={today}
              defaultValue={chosenDay || today}
            />
          </label>
          <label>
            科目<select name="subject">{subjectsList}</select>
          </label>
        </div>
        <label>
          学习时长（分钟）
          <input
            required
            name="minutes"
            type="number"
            min="0"
            max="1440"
            defaultValue="60"
          />
        </label>
        <label>
          学习内容
          <textarea
            required
            name="content"
            placeholder="章节、完成的题目、今天的收获…"
          />
        </label>
        {!!nodes.length && (
          <label>
            关联考点
            <select multiple name="topics">
              {options}
            </select>
          </label>
        )}
        <button className="primary">保存学习记录</button>
      </form>
    ),
    新增知识点: (
      <form
        className="stack"
        onSubmit={form((d: D) =>
          post("node", {
            ...d,
            subject,
            parent: +d.parent || null,
            learned: d.learned || null,
            frequent: !!d.frequent,
          }),
        )}
      >
        <b>{sub(subject)}</b>
        <label>
          章节
          <input required name="chapter" />
        </label>
        <label>
          名称
          <input required name="name" />
        </label>
        <div className="grid">
          <label>
            类型
            <select name="kind">
              {opt(["知识点", "子知识点", "解题方法", "定义", "公式", "定理"])}
            </select>
          </label>
          <label>
            上级
            <select name="parent">
              <option value="">无</option>
              {ns.map((n: D) => (
                <option key={n.id} value={n.id}>
                  {n.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            重要性
            <input
              name="importance"
              type="number"
              min="0"
              max="1"
              step=".1"
              defaultValue=".5"
            />
          </label>
          <label>
            <input name="frequent" type="checkbox" />
            高频考点
          </label>
        </div>
        <label>
          确认已学日期（未学习请留空）
          <input type="date" name="learned" max={today} />
        </label>
        <button className="primary">保存知识点</button>
      </form>
    ),
    建立关联: (
      <form
        className="stack"
        onSubmit={form((d: D) => post("edge", { ...d, a: +d.a, b: +d.b }))}
      >
        <select name="a" defaultValue={center}>
          {options}
        </select>
        <select name="relation">{opt(db.relations)}</select>
        <select name="b">{options}</select>
        <button className="primary">保存关联</button>
      </form>
    ),
  };
  const upload = (
    <form
      className="stack"
      onSubmit={form((d: D, f: FormData) => {
        if (modal == "上传答卷") f.set("exam", q.id);
        if (modal == "上传复习答卷") f.set("review_item", reviewItemId);
        if (modal == "导入资料") {
          f.set("idempotency_key", uploadRequestKey);
          f.set("study_date", String(d.day || ""));
          post("study-uploads", f);
        } else post("upload", f, 8);
      })}
    >
      <label className="drop">
        <Upload size={30} />
        选择 PDF、JPG 或 PNG
        <input type="file" name={modal === "导入资料" ? "files" : "file"} accept=".pdf,.png,.jpg,.jpeg" multiple={modal === "导入资料"} required />
      </label>
      <label>
        {modal == "上传答卷" ? "考试日期" : modal == "上传复习答卷" ? "复习日期" : "学习日期（留空由 Codex 识别）"}
        <input
          type="date"
          max={today}
          name="day"
          defaultValue={modal == "上传答卷" || modal == "上传复习答卷" ? today : ""}
        />
      </label>
      {modal === "导入资料" && <StudyUploadFields />}
      <p>
        {modal == "上传答卷" || modal == "上传复习答卷"
          ? "请上传本次复习的完整答卷原件。原件会保留并绑定到当前复习项目。"
          : "原件保存在本机。相同字节复用原件，但每次上传用途独立留档。可选择单题即时归档或每日批量上传。颜色和语义识别结果在人工确认前不进入正式作答、批改或掌握度。"}
      </p>
      <button disabled={busy} className="primary">
        {busy ? "正在保存…" : modal === "导入资料" ? "保存上传" : modal === "上传答卷" ? "归档并创建批改任务" : "归档答卷"}
      </button>
    </form>
  );
  return (
    <>
      <div
        className={"shade " + (drawer ? "on" : "")}
        onClick={() => open(false)}
      />
      <aside
        className={(drawer ? "on " : "") + (collapsed ? "collapsed" : "")}
        aria-label="主导航"
      >
        <div className="brand">
          <BookOpenText size={28} />
          <span>研习室</span>
          <button
            className="collapse"
            title={collapsed ? "展开侧栏" : "收起侧栏"}
            aria-label={collapsed ? "展开侧栏" : "收起侧栏"}
            onClick={() => {
              localStorage.sidebar = collapsed ? "expanded" : "collapsed";
              collapse(!collapsed);
            }}
          >
            <PanelLeft />
          </button>
          <button
            className="drawerClose"
            aria-label="收起菜单"
            onClick={() => open(false)}
          >
            <X />
          </button>
        </div>
        {nav.map((n, i) => {
          const I = icons[i];
          return (
            <React.Fragment key={n}>
              {i === 0 && <small className="group">学习空间</small>}
              {i === 5 && <small className="group">测试与分析</small>}
              {i === 8 && <div className="grow" />}
              <button
                className={page === i ? "active" : ""}
                aria-label={n}
                aria-current={page === i ? "page" : undefined}
                title={n}
                onClick={() => jump(i)}
              >
                <I />
                <span>{n}</span>
                {i === 8 && pending.length > 0 && <em>{pending.length}</em>}
              </button>
            </React.Fragment>
          );
        })}
        <div className="local">
          <div className="avatar">研</div>
          <div className="profile">
            <b>2028 考研</b>
            <small>
              <i />
              本地运行
            </small>
          </div>
          <button
            aria-label="切换主题"
            onClick={() => mode(theme === "dark" ? "light" : "dark")}
          >
            {theme === "dark" ? <Sun /> : <Moon />}
          </button>
        </div>
      </aside>
      <main>
        {db.demo && (
          <div className="notice">
            隔离测试环境 · 仅供演示，所有记录均为示例
          </div>
        )}
        <header>
          <button
            className="hamb"
            aria-label="打开菜单"
            onClick={() => open(true)}
          >
            <Menu />
          </button>
          <div className="pageTitle">
            <h1>{nav[page]}</h1>
            <span className="today">
              {fmt(today)}　星期
              {"日一二三四五六"[new Date(today + "T00:00").getDay()]}
            </span>
          </div>
          <div className="grow" />
          <button onClick={() => pop("导入资料")}>
            <Upload />
            导入资料
          </button>
          <button
            className="primary"
            onClick={() => {
              pickDay("");
              pop("记录学习");
            }}
          >
            <Plus />
            记录学习
          </button>
        </header>
        {
          [
            home,
            records,
            reviewCenter,
            bank,
            graph,
            compose,
            tests,
            analysis,
            queue,
            settings,
          ][page]
        }
      </main>
      {modal && (
        <Modal
          title={modal === "日历详情" ? fmt(chosenDay) : modal}
          close={() => {
            pop("");
            error("");
          }}
        >
          {forms[modal] || upload}
          {err && (
            <p className="formError" role="alert">
              {err}
            </p>
          )}
        </Modal>
      )}
      {!modal && (err || toast) && (
        <button
          role="alert"
          className={"toast " + (err ? "error" : "")}
          onClick={() => {
            error("");
            say("");
          }}
        >
          {err || toast}
          <X />
        </button>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
