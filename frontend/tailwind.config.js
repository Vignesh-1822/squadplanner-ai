/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: [
    "./index.html",
    "./src/**/*.{js,jsx,ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        /* Core */
        primary: {
          DEFAULT:   "var(--primary)",
          dim:       "var(--primary-dim)",
          container: "var(--primary-container)",
        },
        secondary: {
          DEFAULT:   "var(--secondary)",
          container: "var(--secondary-container)",
          "on-container": "var(--on-secondary-container)",
        },
        tertiary: {
          DEFAULT:   "var(--tertiary)",
          container: "var(--tertiary-container)",
        },
        /* On-colors — standalone so text-on-primary etc. work */
        "on-primary":   "var(--on-primary)",
        "on-secondary": "var(--on-secondary)",
        "on-tertiary":  "var(--on-tertiary)",
        "on-surface":   "var(--on-surface)",
        "on-secondary-fixed-variant": "var(--on-secondary-fixed-variant)",
        /* Surfaces */
        background:  "var(--background)",
        surface: {
          DEFAULT:  "var(--surface)",
          bright:   "var(--surface-bright)",
          dim:      "var(--surface-dim)",
          low:      "var(--surface-container-low)",
          container:"var(--surface-container)",
          high:     "var(--surface-container-high)",
          highest:  "var(--surface-container-highest)",
          variant:  "var(--surface-variant)",
        },
        /* Text */
        foreground:  "var(--on-surface)",
        "on-surface-variant": "var(--on-surface-variant)",
        /* Functional */
        border:      "var(--border)",
        input:       "var(--input)",
        ring:        "var(--ring)",
        popover: {
          DEFAULT:   "var(--popover)",
          foreground:"var(--popover-foreground)",
        },
        muted: {
          DEFAULT:   "var(--muted)",
          foreground:"var(--muted-foreground)",
        },
        accent: {
          DEFAULT:   "var(--accent)",
          foreground:"var(--accent-foreground)",
        },
        destructive: "var(--destructive)",
        error: {
          DEFAULT:   "var(--error)",
          container: "var(--error-container)",
        },
        /* Outline */
        outline: {
          DEFAULT: "var(--outline)",
          variant: "var(--outline-variant)",
        },
      },
      borderRadius: {
        sm:   "var(--radius-sm)",
        DEFAULT: "var(--radius-md)",
        md:   "var(--radius-md)",
        lg:   "var(--radius-lg)",
        full: "var(--radius-full)",
      },
      boxShadow: {
        volt:  "var(--shadow-volt)",
        slate: "var(--shadow-slate)",
      },
      /* TripLoader: one 3s loop. The plane lands at 70%, the pin pops, then all of it resets. */
      keyframes: {
        "loader-in":   { from: { opacity: "0" }, to: { opacity: "1" } },
        "fly-route": {
          "0%":        { offsetDistance: "0%", opacity: "0" },
          "8%":        { opacity: "1" },
          "62%":       { opacity: "1" },
          "70%, 100%": { offsetDistance: "100%", opacity: "0" },
        },
        "route-draw": {
          "0%":       { strokeDashoffset: "1", opacity: "1" },
          "70%, 88%": { strokeDashoffset: "0", opacity: "1" },
          "100%":     { strokeDashoffset: "0", opacity: "0" },
        },
        "pin-pop": {
          "0%, 66%, 92%, 100%": { transform: "scale(1)" },
          "74%":                { transform: "scale(1.3)" },
          "82%":                { transform: "scale(0.94)" },
        },
        "cloud-drift": { from: { transform: "translateX(-6px)" }, to: { transform: "translateX(8px)" } },
      },
      animation: {
        "loader-in":   "loader-in 0.3s ease-out 0.2s both",
        "fly-route":   "fly-route 3s cubic-bezier(0.45, 0, 0.55, 1) infinite",
        "route-draw":  "route-draw 3s cubic-bezier(0.45, 0, 0.55, 1) infinite",
        "pin-pop":     "pin-pop 3s ease-out infinite",
        "cloud-drift": "cloud-drift 4s ease-in-out infinite alternate",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
}
