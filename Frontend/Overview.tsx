import React, { useState } from "react";
import {
  CalendarDays,
  CalendarCheck,
  ChartBar,
  ChartSpline,
  ChevronLeft,
  ChevronRight,
  Clock3,
  GraduationCap,
  Grid2x2,
  Languages,
  LibraryBig,
  Activity,
  RotateCw,
  SquareFunction,
  Table2,
} from "lucide-react";
import { Scenery } from "./Scenery";

type Log = { day: string; minutes: number; subject: string };
type Node = { subject: string; learned?: string; level?: number };
type Schedule = { day: string; kind: string };
const two = (n: number) => String(n).padStart(2, "0");
const duration = (n: number) =>
  n < 60
    ? n + " 分钟"
    : Math.floor(n / 60) + " 小时" + (n % 60 ? " " + (n % 60) + " 分" : "");
const minutes = (logs: Log[]) =>
  logs.reduce((total, l) => total + l.minutes, 0);

export function OverviewStats({
  logs,
  count,
  due,
  ahead,
  target,
  select,
}: {
  logs: Log[];
  count: number;
  due: number;
  ahead: number;
  target: string;
  select: (destination: "settings" | "logs" | "bank" | "due") => void;
}) {
  const days = new Set(logs.map((l) => l.day)).size;
  const time = minutes(logs);
  const metrics = [
    [CalendarCheck, "累计学习", days, "天", "logs"],
    [
      Clock3,
      "学习时长",
      time > 0 && time < 60 ? time : +(time / 60).toFixed(1),
      time > 0 && time < 60 ? "分钟" : "小时",
      "logs",
    ],
    [LibraryBig, "题库总量", count, "题", "bank"],
    [RotateCw, "到期复习", due, "题", "due"],
  ] as const;
  return (
    <section className="panel overview">
      <div className="horizon">
        <Scenery />
        <div className="countdown">
          <b>距离 2028 考研{ahead < 0 ? "已过" : "还有"}</b>
          <div>
            <strong>{Math.abs(ahead)}</strong> 天
          </div>
          <button
            className="link"
            onClick={() => select("settings")}
            title="修改考试日期"
          >
            <CalendarDays size={15} />
            {target}
            <ChevronRight size={14} />
          </button>
        </div>
      </div>
      <div className="metrics">
        {metrics.map(([Icon, label, value, unit, to]) => (
          <button key={label} onClick={() => select(to)}>
            <small>
              <Icon size={16} />
              {label}
            </small>
            <span>
              <strong>{value}</strong> {unit}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

export function Calendar({
  today,
  logs,
  schedule,
  onPick,
}: {
  today: string;
  logs: Log[];
  schedule: Schedule[];
  onPick: (day: string) => void;
}) {
  const [month, setMonth] = useState("");
  const current = today.slice(0, 7);
  const [y, m] = (month || current).split("-").map(Number);
  const start = new Date(y, m - 1, 1);
  const offset = (start.getDay() + 6) % 7;
  const length = new Date(y, m, 0).getDate();
  const cells = Math.ceil((offset + length) / 7) * 7;
  const logged = new Set(logs.map((l) => l.day));
  const exams = new Map(schedule.map((d) => [d.day, d.kind]));
  function move(delta: number) {
    const d = new Date(y, m - 1 + delta, 1);
    setMonth(d.getFullYear() + "-" + two(d.getMonth() + 1));
  }
  return (
    <section className="panel calendar">
      <div className="row">
        <h2>学习日历</h2>
        <div className="month">
          {month && month !== current && (
            <button onClick={() => setMonth("")}>今天</button>
          )}
          <button aria-label="上个月" onClick={() => move(-1)}>
            <ChevronLeft size={16} />
          </button>
          <b>
            {y}年{m}月
          </b>
          <button aria-label="下个月" onClick={() => move(1)}>
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
      <div className="weekdays">
        {"一二三四五六日".split("").map((w) => (
          <small key={w}>{w}</small>
        ))}
      </div>
      <div
        className="dates"
        style={{ gridTemplateRows: "repeat(" + cells / 7 + ", 1fr)" }}
      >
        {Array.from({ length: cells }, (_, i) => {
          const d = new Date(y, m - 1, i - offset + 1);
          const day =
            d.getFullYear() +
            "-" +
            two(d.getMonth() + 1) +
            "-" +
            two(d.getDate());
          const recorded = logged.has(day),
            exam = exams.get(day);
          const desc = [day, recorded && "有学习记录", exam]
            .filter(Boolean)
            .join(" ");
          return (
            <button
              key={day}
              aria-label={desc}
              title={desc}
              aria-current={day === today ? "date" : undefined}
              className={d.getMonth() === m - 1 ? "" : "outside"}
              onClick={() => onPick(day)}
            >
              <span>{d.getDate()}</span>
              <i>
                {recorded && <u />}
                {exam && <u className="examDot" />}
              </i>
            </button>
          );
        })}
      </div>
      <div className="legend">
        <span>
          <u />
          学习记录
        </span>
        <span>
          <u className="examDot" />
          考试计划
        </span>
      </div>
    </section>
  );
}

const icons = [
  SquareFunction,
  Grid2x2,
  ChartSpline,
  Activity,
  Languages,
  GraduationCap,
];
const colors = [
  "#3474ce",
  "#8561c7",
  "#128369",
  "#c96d28",
  "#367d99",
  "#c05276",
];
export function Subjects({
  subjects,
  names,
  logs,
  nodes,
  onSelect,
}: {
  subjects: string[];
  names: Record<string, string>;
  logs: Log[];
  nodes: Node[];
  onSelect: (s: string) => void;
}) {
  const [bars, setBars] = useState(false);
  const total = minutes(logs.filter((l) => subjects.includes(l.subject)));
  return (
    <section className="panel subjects">
      <div className="row heading">
        <h2>{bars ? "学习时长分布" : "各科学习进度"}</h2>
        <div className="segment">
          {[Table2, ChartBar].map((Icon, i) => {
            const label = i ? "时长分布" : "科目表格";
            return (
              <button
                key={label}
                aria-label={label}
                title={label}
                aria-pressed={bars === !!i}
                onClick={() => setBars(!!i)}
              >
                <Icon size={16} />
              </button>
            );
          })}
        </div>
      </div>
      <div className={"subjectHead subjectRow" + (bars ? " distribution" : "")}>
        <span>科目</span>
        {bars ? (
          <>
            <span>累计时长占比</span>
            <span>学习时长</span>
          </>
        ) : (
          <>
            <span>学习时长</span>
            <span>已学考点</span>
            <span>掌握等级</span>
          </>
        )}
      </div>
      {subjects.map((s, i) => {
        const Icon = icons[i];
        const learned = nodes.filter((n) => n.subject === s && n.learned);
        const levels = learned.filter((n) => n.level != null);
        const avg = levels.length
          ? levels.reduce((a, n) => a + n.level, 0) / levels.length
          : null;
        const mins = minutes(logs.filter((l) => l.subject === s));
        const pct = total ? (mins * 100) / total : 0;
        return (
          <button
            key={s}
            className={"subjectRow" + (bars ? " distribution" : "")}
            onClick={() => onSelect(s)}
            title={"查看" + names[s] + "知识图谱"}
            style={{ "--subject": colors[i] } as React.CSSProperties}
          >
            <span className="subjectName">
              <i>
                <Icon size={19} />
              </i>
              {names[s]}
            </span>
            {bars ? (
              <>
                <span className="share">
                  <i>
                    <i style={{ width: pct + "%" }} />
                  </i>
                  {total ? Math.round(pct) + "%" : "—"}
                </span>
                <span>{duration(mins)}</span>
              </>
            ) : (
              <>
                <span>{duration(mins)}</span>
                <span>{learned.length} 个</span>
                <span className="mastery">
                  <i>
                    {Array.from({ length: 5 }, (_, k) => (
                      <i
                        key={k}
                        className={
                          avg !== null && k < Math.round(avg) ? "filled" : ""
                        }
                      />
                    ))}
                  </i>
                  {avg === null ? "待评估" : "Lv." + avg.toFixed(1)}
                </span>
              </>
            )}
            <ChevronRight size={15} />
          </button>
        );
      })}
    </section>
  );
}
