export function Genie({ size = 72 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 84 84"
      fill="none"
      aria-hidden="true"
    >
      <g stroke="#ea541e" strokeWidth="4" strokeLinecap="round">
        <path d="M33 26c-8-9 7-10 0-19m13 19c-7-9 8-11 2-20" />
      </g>
      <path d="M9 34h66q-1 35-33 35T9 34" fill="#f75d24" />
      <rect x="6" y="31" width="72" height="7" fill="#ff773b" rx="3.5" />
      <rect x="28" y="66" width="28" height="6" rx="3" fill="#e64a15" />
      <path
        d="M29 46v3m25-3v3m-18 4q6 8 12 0"
        fill="none"
        stroke="#fff"
        strokeWidth="3.6"
        strokeLinecap="round"
      />
      <path d="m66 6 3 9 9 3-9 3-3 9-3-9-9-3 9-3Z" fill="#ffa114" />
    </svg>
  );
}
export function Dish({ kind }) {
  const bowls = [
    [49, 55, "#c4491d"],
    [88, 36, "#78a541"],
    [128, 42, "#fff1c4"],
  ];
  return (
    <svg viewBox="0 0 200 136" aria-hidden="true" className="dish">
      <ellipse fill="#45280d22" cx="101" cy="76" rx="87" ry="58" />
      <ellipse
        fill="#fffdf4"
        stroke="#eadbc1"
        strokeWidth="2"
        cx="100"
        cy="70"
        rx="87"
        ry="58"
      />
      <ellipse fill="#396d36" cx="100" cy="71" rx="78" ry="49" />
      <path
        d="M24 71h152M60 31l23 40-30 36m43-84 9 48-17 46m42-91-5 45 3 42"
        fill="none"
        stroke="#609049"
        strokeWidth="3"
      />
      {bowls.map(([x, y, c]) => (
        <g key={x}>
          <ellipse cx={x} cy={y + 4} rx="21" ry="16" fill="#24321f66" />
          <ellipse
            cx={x}
            cy={y}
            rx="21"
            ry="16"
            fill={c}
            stroke="white"
            strokeWidth="4"
          />
          <path
            d={"M" + (x - 12) + " " + y + "q12 -9 23 -2"}
            stroke="#ffffff66"
            fill="none"
            strokeWidth="3"
          />
          <circle cx={x} cy={y + 4} r="2" fill="#452518" />
          <circle cx={x + 7} cy={y} r="1.6" fill="#442519" />
        </g>
      ))}
      {kind === 0 ? (
        <g transform="rotate(-14 105 86)">
          <rect x="32" y="64" width="141" height="39" rx="11" fill="#b96016" />
          <rect x="32" y="60" width="141" height="36" rx="11" fill="#f6ac36" />
          <path
            d="M43 71h114"
            stroke="#ffdb7b"
            strokeWidth="9"
            strokeLinecap="round"
          />
          {Array.from({ length: 12 }, (_, i) => (
            <path
              key={i}
              d={"M" + (50 + i * 9) + " 65l5 24"}
              stroke="#b4501645"
              strokeWidth="2"
            />
          ))}
          <ellipse
            cx="164"
            cy="81"
            rx="11"
            ry="19"
            fill="#904119"
            stroke="#faca66"
            strokeWidth="4"
          />
          <ellipse cx="163" cy="86" rx="8" ry="10" fill="#e18b23" />
        </g>
      ) : (
        [
          [70, 79],
          [130, 72],
          [103, 94],
        ].map(([x, y], i) => (
          <g key={i}>
            <ellipse
              cx={x}
              cy={y + 5}
              rx="32"
              ry="22"
              fill={kind === 1 ? "#cbbea2" : "#974218"}
            />
            <ellipse
              cx={x}
              cy={y}
              rx="32"
              ry="22"
              fill={kind === 1 ? "#fff7e6" : "#e99024"}
            />
            {kind === 2 && (
              <ellipse
                cx={x}
                cy={y}
                rx="10"
                ry="7"
                fill="#67341a"
                stroke="#f9b147"
                strokeWidth="4"
              />
            )}
            <path
              d={"M" + (x - 19) + " " + (y - 7) + "q6 -7 17 -6"}
              stroke={kind === 1 ? "white" : "#ffbd4b"}
              strokeWidth="5"
              fill="none"
              strokeLinecap="round"
            />
            <path
              d={"M" + (x + 11) + " " + (y + 7) + "q5 -11 11 -7q-3 9-11 7"}
              fill="#50853d"
            />
          </g>
        ))
      )}
    </svg>
  );
}
