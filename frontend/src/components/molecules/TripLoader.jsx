const ROUTE = "M30 92 Q120 4 210 92"

const PLANE =
  "M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"

/**
 * The app's page loader: a plane flies a route, and the destination pin pops when it lands.
 *
 * It fades in after a short delay so quick loads don't flash it. The base offsets below are what
 * people with reduced motion see: a still plane, halfway there.
 */
const TripLoader = ({ message = "Getting things ready...", fullScreen = false }) => (
  <div
    role="status"
    className={`w-full flex-1 flex flex-col items-center justify-center gap-3 animate-loader-in motion-reduce:animate-none ${
      fullScreen ? "min-h-screen" : "min-h-[60vh]"
    }`}
  >
    <svg viewBox="0 0 240 124" className="w-60 overflow-visible text-slate-900" fill="none" aria-hidden="true">
      <g className="animate-cloud-drift motion-reduce:animate-none" fill="#fff" stroke="#e2e8f0" strokeWidth="1.5">
        <path d="M52 40h26a7 7 0 0 0 0-14 11 11 0 0 0-20-3 9 9 0 0 0-6 17z" />
        <path d="M160 26h19a5 5 0 0 0 0-10 8 8 0 0 0-15-2 6.5 6.5 0 0 0-4 12z" />
      </g>

      <path d={ROUTE} stroke="#cbd5e1" strokeWidth="2.5" strokeLinecap="round" strokeDasharray="1 8" />
      <path
        d={ROUTE}
        pathLength="1"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeDasharray="1 1"
        strokeDashoffset="0.5"
        className="animate-route-draw motion-reduce:animate-none"
      />

      <circle cx="30" cy="92" r="5" fill="#fff" stroke="currentColor" strokeWidth="2.5" />

      <ellipse cx="210" cy="94" rx="9" ry="3" fill="#0f172a" opacity="0.12" />
      <g
        className="animate-pin-pop motion-reduce:animate-none"
        style={{ transformBox: "fill-box", transformOrigin: "50% 100%" }}
      >
        <path
          d="M210 93c-8-9-12-14-12-20a12 12 0 0 1 24 0c0 6-4 11-12 20z"
          fill="var(--primary)"
          stroke="currentColor"
          strokeWidth="2.5"
          strokeLinejoin="round"
        />
        <circle cx="210" cy="73" r="4" fill="currentColor" />
      </g>

      <g
        className="animate-fly-route motion-reduce:animate-none"
        style={{ offsetPath: `path("${ROUTE}")`, offsetRotate: "auto", offsetDistance: "50%" }}
      >
        <path
          d={PLANE}
          transform="scale(1.15) rotate(45) translate(-12 -12)"
          fill="currentColor"
          stroke="#f9f9f6"
          strokeWidth="1.5"
          paintOrder="stroke"
        />
      </g>
    </svg>
    <p className="text-sm font-bold text-slate-600">{message}</p>
  </div>
)

export default TripLoader
