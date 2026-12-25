/**
 * The centred glass card behind every "nothing to show here" page: coming soon, not found and
 * the crash screen. One component so the three can't drift apart in look.
 */
const MessageCard = ({ icon: Icon, eyebrow, title, children, actions }) => (
  <main className="flex-1 flex items-center justify-center px-4 py-10">
    <div className="bg-white/70 backdrop-blur-xl w-full max-w-lg rounded-[2rem] border border-white/85 shadow-xl shadow-primary/10 p-8 md:p-10 text-center">
      {Icon && (
        <div className="size-14 rounded-full bg-primary/20 flex items-center justify-center mx-auto mb-5">
          <Icon size={26} className="text-slate-800" />
        </div>
      )}
      {eyebrow && (
        <p className="text-[10px] font-black uppercase tracking-widest text-slate-400 mb-3">{eyebrow}</p>
      )}
      <h1 className="text-3xl font-black tracking-tight text-slate-900 leading-none mb-3">{title}</h1>
      <div className="text-slate-500 text-sm font-medium">{children}</div>
      {actions && <div className="flex flex-wrap items-center justify-center gap-3 mt-8">{actions}</div>}
    </div>
  </main>
)

export default MessageCard
