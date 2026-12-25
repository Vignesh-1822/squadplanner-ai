// Button styles for MessageCard's actions, kept out of the component file so Fast Refresh
// still works on it (a file that exports a component and constants gets fully reloaded).
export const primaryActionClass =
  "inline-flex items-center gap-2 bg-primary text-slate-900 px-6 py-3 rounded-xl text-xs font-black uppercase tracking-widest transition-all hover:-translate-y-0.5 active:scale-95 cursor-pointer"

export const secondaryActionClass =
  "inline-flex items-center gap-2 bg-white/80 border border-slate-200 text-slate-700 px-6 py-3 rounded-xl text-xs font-black uppercase tracking-widest transition-all hover:-translate-y-0.5 active:scale-95 cursor-pointer"
