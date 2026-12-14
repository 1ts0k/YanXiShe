// Fine ridges and rock faces share the page's ink colour in both themes.
import { memo } from "react";

export const Scenery = memo(function Scenery() {
  return (
    <svg
      className="scenery"
      viewBox="0 0 430 190"
      preserveAspectRatio="xMaxYMax meet"
      fill="none"
      aria-hidden="true"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <defs>
        <pattern
          id="scree"
          width="5"
          height="9"
          patternUnits="userSpaceOnUse"
          patternTransform="rotate(-34)"
        >
          <path d="M1 0v9m2-6v4" strokeWidth=".65" opacity=".65" />
        </pattern>
        <pattern
          id="stone"
          width="3"
          height="7"
          patternUnits="userSpaceOnUse"
          patternTransform="rotate(-51)"
        >
          <path d="M1 0v7" strokeWidth=".65" opacity=".42" />
        </pattern>
        <path
          id="fir"
          strokeWidth="1.4"
          d="M0 0v-28m-2 8 2-7 2 7m-5 5 3-7 3 7m-7 5 4-8 4 8m-9 6 5-9 5 9m-11 2 6-6 6 6"
        />
      </defs>
      <g opacity=".3" strokeWidth="1">
        <path d="m10 144 16-8 7 1 25-14 9 1 12-8 18-6 25-19 8 4 15-7 11 7 10 1 12 11m-89 16 33-32-6 12 4-1-10 11m12-22 6 10 13 7-6-7 18 9" />
        <path d="m284 107 35-25 7 2 23-17 11 3 14 12 6-1 9 9 6-1 18 14 17 5m-81-41-10 16-3 10-25 18m35-31 2-7 18 20-4-10 17 15" />
        <path d="M55 77h45m-29-5h13q7-8 17-5 17-19 36 2h13m-29 6h49m142-28h34m-22-5h11q14-11 22-5 17-17 32 0h12m-37 6h45" />
      </g>
      <g strokeWidth="1.3">
        <path
          fill="var(--sheet)"
          d="M26 169l38-16 32-20 9-2 31-24 10 2 22-18 12 6 12-8 17-6 16-19 8-2 17-18 8 9 7 2 9 14 9 5 15 21 8-2 12 12 10 4 16-13 8 2 20 23 24 13 34 8v51H26"
        />
        <path d="m250 44-7 23-5 5-3 15-9 7-8 21-8 5-8 16m42-74-14 18-4-1-18 19-8 2-13 14-34 15m72-65-5 11-31 24m-21-8-11 19-14 9-9 14m45-36 4 6m-47 4-18 24-21 8" />
        <path
          fill="url(#scree)"
          d="m250 44 5 28 12 18-4 2 7 15 15 6 12 20 29 7-19-23 21-8-10-4-12-12-8 2-15-21-9-5-9-14-7-2z"
        />
        <path
          fill="url(#stone)"
          d="m250 44-7 23-5 5-3 15-9 7-8 21 23-26-5 15 15-16 14 21-9-30zM168 91l-11 19-14 9-9 14 30-15 11-13 8 3-3-11zM344 96l-6 16-12 8 15 16 39 9-13-11-15-20 13 5z"
          strokeWidth=".8"
        />
        <path d="m265 55 4 13 16 23-2-10 11 17m-17-15 5 14 12 15m-57 5 13-14 10 16 14 13m-66-34-7 14-27 15m-28-18-28 24m69-28-19 10m136-17 3 7 17 13m26-17 12 16" />
        <path d="M250 44V13" strokeWidth="1.8" />
        <path
          d="M250 13c10-8 18 6 31-1l-5 8 5 6c-12 7-21-7-31 0Z"
          fill="var(--green)"
          stroke="var(--green)"
        />
      </g>
      <path
        d="M145 47q6-1 10 4 2-6 10-8m8-9q4-1 7 3 2-5 7-5m-5 24q4-1 8 2 1-4 6-6"
        strokeWidth="1.5"
      />
      <g strokeWidth="1.1">
        <path
          d="M4 179q52-9 89-28l34-6 25-13 17 3 17-7 32-4 6 3 21-8 18 4 15 8 12 3 20 12 37 2 34 17 49 4v25H4"
          fill="var(--sheet)"
        />
        <path
          d="m28 182 60-18 38-8 26-15m-54 23 43-9 24-12 25-7m-35-4 21 5m-13 16 34-13 12 1m-31 9 28-7m45 2 41 7m-30-13 11 3 11 6m-61-18-12 6m-59 32-57 16m79-21-20 4m26 5-31 11m-63-7-20 4"
          opacity=".55"
        />
        <path
          fill="var(--sheet)"
          d="m221 191 62-24 32-17 21-4 22-15 22-4 19-12 31-4v82"
        />
        <path
          fill="url(#stone)"
          d="m249 191 67-33 46-25-13 15 33-15 28-15 20-4v77"
          stroke="none"
        />
        <path d="m292 178 46-22m-37 27 55-26m-98 23 36-14m23 23 43-19m19-27 44-21m-54 37 51-23" />
      </g>
      <g fill="currentColor">
        {[
          [340, 164, 0.65],
          [354, 155, 0.84],
          [366, 149, 0.55],
          [378, 151, 1.25],
          [391, 140, 0.82],
          [407, 137, 1.68],
          [421, 131, 1.22],
          [117, 154, 0.57],
          [106, 157, 0.39],
          [99, 159, 0.66],
        ].map(([x, y, s]) => (
          <use
            key={x}
            href="#fir"
            transform={"translate(" + x + " " + y + ") scale(" + s + ")"}
          />
        ))}
      </g>
      <path
        d="M128 193c10-18 87-21 102-32s-43-7-15-17 60-5 22-16c-14-4 5-13 10-23"
        stroke="var(--green)"
        strokeWidth="2.1"
        strokeDasharray="3 5"
      />
    </svg>
  );
});
